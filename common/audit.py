"""Structured audit log: one JSON object per line.

Never put raw personal data in `detail`. Log IDs, counts and reason codes only.
"""
import json
from datetime import datetime, timezone
from pathlib import Path


class AuditLog:
    def __init__(self, path, run_id):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id

    def log(self, stage, event, status="ok", **detail):
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "run_id": self.run_id,
            "stage": stage,
            "event": event,
            "status": status,
            "detail": detail,
        }
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
