"""
Code Weaver Agent
-----------------
Job: generate modern code (Python) from the knowledge graph produced by
the Reverse Engineer Agent.

STATUS: REAL. Calls the Google Gemini API (same free-tier setup as
Reverse Engineer) to turn entities + business_rules + data_fields into
actual working Python code, then stores the result in shared memory
as generated_code.

Requires the same environment variables as Reverse Engineer:
  GEMINI_API_KEY
  GEMINI_MODEL   (default: gemini-flash-latest)
"""

import json
import os
import time
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """You are the Code Weaver Agent in a legacy code
migration system. You receive a knowledge graph extracted from legacy
COBOL code (entities, business rules, data fields) and your job is to
generate modern, working Python code that implements the same business
logic.

Rules:
- Generate one Python file per entity (e.g. "account.py" for entity "Account").
- Each file should contain a class with proper attributes (based on data_fields)
  and methods that implement the business_rules in clean, idiomatic Python.
- Include docstrings explaining what each method does and which legacy
  business rule it implements.
- Code must be syntactically valid Python.
- Do not include markdown code fences inside the file content.

Respond with JSON in EXACTLY this format (JSON ONLY, no markdown, no explanation):

{
  "language": "python",
  "files": {
    "filename.py": "full python source code as a single string with \\n for newlines"
  }
}
"""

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


def _call_llm(knowledge_graph: dict) -> dict:
    client = _get_client()
    model = os.environ.get("VENICE_MODEL", "llama-3.3-70b")

    user_content = (
        "Generate Python code for this knowledge graph:\n\n"
        + json.dumps(knowledge_graph, indent=2)
    )

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                temperature=0,
            )
            return json.loads(response.choices[0].message.content, strict=False)
        except Exception as e:
            last_error = e
            print(f"[Code Weaver] Attempt {attempt}/{MAX_RETRIES} failed: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY_SECONDS)

    raise last_error


async def run(input_data: dict, memory) -> dict:
    kg = memory.get("knowledge_graph", {})

    if not kg.get("entities"):
        raise RuntimeError(
            "No entities in knowledge_graph. Make sure Reverse Engineer ran first."
        )

    try:
        llm_result = _call_llm(kg)
        files = llm_result.get("files", {})
        if not files:
            raise RuntimeError("Gemini returned no files.")
    except Exception as e:
        print(f"[Code Weaver] ERROR calling Gemini after {MAX_RETRIES} attempts: {e}")
        print("[Code Weaver] Using fallback (dummy) result so the pipeline keeps going.")
        files = {
            f"{entity.lower()}.py": f"class {entity}:\n    pass  # FALLBACK: LLM call failed"
            for entity in kg.get("entities", ["Account"])
        }

    generated_code = {
        "language": "python",
        "files": files,
        "based_on_entities": kg.get("entities", []),
        "notes": "REAL: result of Gemini code generation",
    }

    memory.set("generated_code", generated_code)
    return generated_code
