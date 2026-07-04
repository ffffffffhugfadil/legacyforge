"""
LegacyForge CLI Entrypoint
---------------------------
Run:
    python main.py "Migrate this legacy COBOL banking system"

With no arguments, uses a default example command.
"""

import asyncio
import sys

from orchestrator import run_pipeline


def main():
    if len(sys.argv) > 1:
        command = " ".join(sys.argv[1:])
    else:
        command = "Migrate this legacy COBOL banking system"

    memory = asyncio.run(run_pipeline(command))

    print("=== Audit Log (simulated on-chain) ===")
    for entry in memory.audit_log():
        print(f"  {entry['timestamp']}  {entry['action']}")

    print("\n=== Shared Memory Dump ===")
    print(memory.dump())


if __name__ == "__main__":
    main()
