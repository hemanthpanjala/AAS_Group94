"""Quarantine: records that failed a gate. Only the MASKED copy is kept here."""
import json
from datetime import datetime, timezone
from pathlib import Path

from common.jsonl import read_json, remove_rows, write_json
from common.reasons import REASONS


class QuarantineStore:
    def __init__(self, base):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)

    def write(self, run_id, result, source_ids):
        issues = [dict(i, reason=REASONS[i["code"]]["name"], route_to=REASONS[i["code"]]["route_to"])
                  for i in result.issues]
        entry = {
            "record_id": result.record_id, "employee_id": result.employee_id, "run_id": run_id,
            "status": result.status,
            "quarantined_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "blocking_codes": result.blocking_codes, "warning_codes": result.warning_codes,
            "issues": issues, "fallback": result.fallback,
            "source_ids": source_ids, "masked_record": result.masked_record,
        }
        path = self.base / run_id / f"{result.record_id}.json"
        write_json(path, entry)
        index = {k: entry[k] for k in ("record_id", "employee_id", "run_id", "blocking_codes", "quarantined_at")}
        with open(self.base / "index.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(index) + "\n")
        return path

    def erase(self, employee_id):
        removed = 0
        for p in self.base.glob("*/*.json"):
            if read_json(p).get("employee_id") == employee_id:
                p.unlink()
                removed += 1
        remove_rows(self.base / "index.jsonl", lambda r: r.get("employee_id") == employee_id)
        return removed
