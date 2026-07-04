"""
Scout Agent
-----------
Job: crawl the legacy system (files, DB, code, logs) -> build a system map.

STATUS: REAL (remote). Calls the Scout Azure Function (HTTP Trigger) to get
the system map. If the function call fails (network issue, bad URL, etc.),
falls back to a local dummy result so the pipeline keeps running.

Requires this environment variable (see .env.example):
  SCOUT_FUNCTION_URL   (full URL including ?code=... auth key)

TODO later: have the Azure Function itself read a real legacy codebase
(e.g. from connected Blob Storage or a git repo) instead of returning
a hardcoded sample.
"""

import os
import requests
from dotenv import load_dotenv

load_dotenv()  # load .env file if present

# Local fallback sample, used only if the Azure Function call fails.
FALLBACK_COBOL_CODE = """
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BANK-CORE.

       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 WS-ACCOUNT-BALANCE   PIC 9(9)V99.
       01 WS-INTEREST-RATE     PIC 9(2)V99 VALUE 0.05.
       01 WS-MIN-BALANCE       PIC 9(9)V99 VALUE 50000.

       PROCEDURE DIVISION.
       CALCULATE-INTEREST.
           IF WS-ACCOUNT-BALANCE >= WS-MIN-BALANCE
               COMPUTE WS-ACCOUNT-BALANCE =
                   WS-ACCOUNT-BALANCE +
                   (WS-ACCOUNT-BALANCE * WS-INTEREST-RATE / 12)
           END-IF.

       VALIDATE-WITHDRAWAL.
           IF WS-ACCOUNT-BALANCE - WS-WITHDRAW-AMOUNT < WS-MIN-BALANCE
               DISPLAY "WITHDRAWAL REJECTED: MINIMUM BALANCE"
           ELSE
               SUBTRACT WS-WITHDRAW-AMOUNT FROM WS-ACCOUNT-BALANCE
           END-IF.
"""


def _local_fallback(target: str) -> dict:
    return {
        "target": target,
        "files_found": ["main.cbl", "utils.cbl", "schema.sql"],
        "modules": ["BANK-CORE", "BANK-REPORT"],
        "code_sample": FALLBACK_COBOL_CODE,
        "notes": "FALLBACK: Azure Function call failed, using local dummy data",
    }


def _call_scout_function(target: str) -> dict:
    url = os.environ.get("SCOUT_FUNCTION_URL")

    if not url:
        raise RuntimeError(
            "SCOUT_FUNCTION_URL is not set. Copy .env.example to .env "
            "and fill in your Azure Function URL (including ?code=...)."
        )

    response = requests.get(url, params={"target": target}, timeout=15)
    response.raise_for_status()
    return response.json()


async def run(input_data: dict, memory) -> dict:
    target = input_data.get("target", "unknown system")

    try:
        system_map = _call_scout_function(target)
        system_map.setdefault("notes", "REAL: result from Azure Function (Scout)")
    except Exception as e:
        print(f"[Scout] ERROR calling Azure Function: {e}")
        print("[Scout] Using local fallback result so the pipeline keeps going.")
        system_map = _local_fallback(target)

    memory.set("system_map", system_map)
    return system_map
