"""
Reverse Engineer Agent
-----------------------
Job: analyze legacy code (COBOL/RPG/VB) -> documentation & modern model.

STATUS: REAL. Calls the Google Gemini API (free tier, no billing required)
to analyze the real COBOL code from the Scout Agent, then extracts:
  - entities (business objects)
  - business_rules (business logic in plain language)
  - then stores the result in shared memory as knowledge_graph

Requires these environment variables (see .env.example):
  GEMINI_API_KEY
  GEMINI_MODEL   (default: gemini-flash-latest)

Get a free API key (no credit card needed) at:
  https://aistudio.google.com/apikey

Includes simple retry logic: the free tier occasionally returns
503 UNAVAILABLE when Google's servers are momentarily overloaded.
"""

import json
import os
import time
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()  # load .env file if present

SYSTEM_PROMPT = """You are the Reverse Engineer Agent in a legacy code
migration system. Your job: read the given COBOL/legacy code, then extract
its structure into JSON with EXACTLY this format (no markdown,
no extra explanation, JSON ONLY):

{
  "entities": ["Entity1", "Entity2"],
  "business_rules": ["Business rule 1 in plain language", "Business rule 2"],
  "data_fields": [{"name": "field_name", "type": "data_type", "description": "short description"}]
}

Entities are the main business objects (e.g. Account, Transaction, Customer).
Business rules are the business logic found in the code (IF/COMPUTE/etc.),
rewritten in clear plain language, not raw code.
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


def _call_llm(code_sample: str) -> dict:
    client = _get_client()
    model = os.environ.get("VENICE_MODEL", "llama-3.3-70b")

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Analyze the following code:\n\n{code_sample}"},
                ],
                temperature=0,
            )
            return json.loads(response.choices[0].message.content, strict=False)
        except Exception as e:
            last_error = e
            print(f"[Reverse Engineer] Attempt {attempt}/{MAX_RETRIES} failed: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY_SECONDS)

    raise last_error


async def run(input_data: dict, memory) -> dict:
    system_map = memory.get("system_map", {})
    code_sample = system_map.get("code_sample", "")

    if not code_sample:
        raise RuntimeError(
            "No code_sample from Scout Agent. Make sure Scout ran first."
        )

    try:
        llm_result = _call_llm(code_sample)
    except Exception as e:
        print(f"[Reverse Engineer] ERROR calling Gemini after {MAX_RETRIES} attempts: {e}")
        print("[Reverse Engineer] Using fallback (dummy) result so the pipeline keeps going.")
        llm_result = {
            "entities": ["Account"],
            "business_rules": ["FALLBACK: LLM call failed, this is dummy data"],
            "data_fields": [],
        }

    knowledge_graph = {
        "entities": llm_result.get("entities", []),
        "business_rules": llm_result.get("business_rules", []),
        "data_fields": llm_result.get("data_fields", []),
        "source_modules": system_map.get("modules", []),
        "notes": "REAL: result of Gemini analysis",
    }

    memory.set("knowledge_graph", knowledge_graph)
    return knowledge_graph
