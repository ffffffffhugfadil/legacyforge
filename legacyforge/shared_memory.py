"""
Shared Memory / Blackboard
--------------------------
MVP version: in-memory dict. Can later be swapped for Chroma/Pinecone + Redis
without changing the interface (get/set/append/log).
"""

from datetime import datetime
import json


class SharedMemory:
    def __init__(self):
        self._store: dict = {}
        self._audit_log: list = []

    def set(self, key: str, value):
        self._store[key] = value
        self._log(f"SET {key}")

    def get(self, key: str, default=None):
        return self._store.get(key, default)

    def append(self, key: str, value):
        self._store.setdefault(key, [])
        self._store[key].append(value)
        self._log(f"APPEND {key}")

    def _log(self, action: str):
        entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "action": action,
        }
        self._audit_log.append(entry)

    def audit_log(self) -> list:
        """Simulated on-chain audit log (placeholder for Kaspa/CoralOS later)."""
        return self._audit_log

    def dump(self) -> str:
        return json.dumps(self._store, indent=2, default=str, ensure_ascii=False)
