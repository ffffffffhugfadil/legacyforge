"""
Validator & Tester Agent
-------------------------
Job: auto-generate unit tests, run them for real with pytest, and run a
lightweight security scan on the code produced by the Code Weaver Agent.

STATUS: REAL.
  1. Writes generated_code files to a temporary directory on disk.
  2. Calls Gemini to generate a pytest test file covering the business rules.
  3. Runs pytest as a real subprocess and parses pass/fail counts.
  4. Runs a simple regex-based scan for dangerous patterns
     (eval, exec, os.system, shell=True, pickle.loads, etc.)

Requires the same environment variables as Reverse Engineer / Code Weaver:
  GEMINI_API_KEY
  GEMINI_MODEL   (default: gemini-flash-latest)
"""

import json
import os
import re
import subprocess
import tempfile
import time
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """You are the Validator & Tester Agent in a legacy code
migration system. You receive Python source files generated from legacy
COBOL business rules. Your job is to write a single pytest test file that
tests the actual behavior of this code (not trivial smoke tests).

Rules:
- Write real, meaningful test cases covering the business rules
  (e.g. boundary conditions like "exactly at minimum balance",
  "just below minimum balance", successful and rejected operations).
- Import the modules using their filename without ".py"
  (e.g. "from account import Account").
- Use plain pytest functions (def test_xxx():), no unittest.TestCase needed.
- Code must be syntactically valid Python and must not require any
  external services, network access, or files.

Respond with JSON in EXACTLY this format (JSON ONLY, no markdown, no explanation):

{
  "test_filename": "test_generated.py",
  "test_code": "full pytest source code as a single string with \\n for newlines"
}
"""

DANGEROUS_PATTERNS = [
    (r"\beval\s*\(", "use of eval()"),
    (r"\bexec\s*\(", "use of exec()"),
    (r"os\.system\s*\(", "use of os.system()"),
    (r"subprocess\.[A-Za-z_]+\([^)]*shell\s*=\s*True", "subprocess call with shell=True"),
    (r"pickle\.loads?\s*\(", "use of pickle load (deserialization risk)"),
    (r"__import__\s*\(", "dynamic __import__ usage"),
]

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 2


def _get_client() -> OpenAI:
    api_key = os.environ.get("VENICE_API_KEY")

    if not api_key:
        raise RuntimeError(
            "VENICE_API_KEY is not set. Add it to your .env file. "
            "Get a key at https://venice.ai"
        )

    return OpenAI(api_key=api_key, base_url="https://api.venice.ai/api/v1")


def _generate_tests(files: dict) -> dict:
    client = _get_client()
    model = os.environ.get("VENICE_MODEL", "llama-3.3-70b")

    source_blob = "\n\n".join(
        f"# === {filename} ===\n{content}" for filename, content in files.items()
    )

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Write pytest tests for this code:\n\n{source_blob}"},
                ],
                temperature=0,
            )
            return json.loads(response.choices[0].message.content, strict=False)
        except Exception as e:
            last_error = e
            print(f"[Validator] Attempt {attempt}/{MAX_RETRIES} failed: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY_SECONDS)

    raise last_error


def _security_scan(files: dict) -> list:
    issues = []
    for filename, content in files.items():
        for pattern, description in DANGEROUS_PATTERNS:
            if re.search(pattern, content):
                issues.append(f"{filename}: {description}")
    return issues


def _run_pytest(workdir: str) -> dict:
    result = subprocess.run(
        ["python3", "-m", "pytest", workdir, "-v", "--tb=short"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = result.stdout + result.stderr

    passed_match = re.search(r"(\d+) passed", output)
    failed_match = re.search(r"(\d+) failed", output)
    error_match = re.search(r"(\d+) error", output)

    return {
        "passed": int(passed_match.group(1)) if passed_match else 0,
        "failed": int(failed_match.group(1)) if failed_match else 0,
        "errors": int(error_match.group(1)) if error_match else 0,
        "raw_output": output[-2000:],
    }


async def run(input_data: dict, memory) -> dict:
    code = memory.get("generated_code", {})
    files = code.get("files", {})

    if not files:
        raise RuntimeError(
            "No files in generated_code. Make sure Code Weaver ran first."
        )

    security_issues = _security_scan(files)

    try:
        with tempfile.TemporaryDirectory(prefix="legacyforge_") as workdir:
            for filename, content in files.items():
                with open(os.path.join(workdir, filename), "w") as f:
                    f.write(content)

            test_result = _generate_tests(files)
            test_filename = test_result.get("test_filename", "test_generated.py")
            test_code = test_result.get("test_code", "")
            with open(os.path.join(workdir, test_filename), "w") as f:
                f.write(test_code)

            pytest_result = _run_pytest(workdir)

        test_results = {
            "files_tested": list(files.keys()),
            "tests_passed": pytest_result["passed"],
            "tests_failed": pytest_result["failed"] + pytest_result["errors"],
            "security_issues": security_issues,
            "pytest_output_tail": pytest_result["raw_output"],
            "notes": "REAL: pytest actually executed against generated code",
        }

    except Exception as e:
        print(f"[Validator] ERROR running real tests: {e}")
        print("[Validator] Using fallback (dummy) result so the pipeline keeps going.")
        test_results = {
            "files_tested": list(files.keys()),
            "tests_passed": 0,
            "tests_failed": 0,
            "security_issues": security_issues,
            "notes": f"FALLBACK: test execution failed ({e})",
        }

    memory.set("test_results", test_results)
    return test_results
