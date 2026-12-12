"""Silver layer: validated, masked records (JSON lines, one file per run).

latest/<employee_id>.json is the last good record (used as the fallback by the gates).
adhoc_<run_id>.jsonl holds parsed ad-hoc documents with their employee links.
"""
from pathlib import Path

from common.jsonl import read_json, read_jsonl, remove_rows, write_json, write_jsonl


class SilverStore:
    def __init__(self, base):
        self.base = Path(base)
        (self.base / "latest").mkdir(parents=True, exist_ok=True)

    def write_run(self, run_id, records):
        path = self.base / f"profiles_{run_id}.jsonl"
        write_jsonl(path, records)
        for r in records:
            write_json(self.base / "latest" / f"{r['employee_id']}.json", r)
        return path

    def write_adhoc(self, run_id, docs):
        path = self.base / f"adhoc_{run_id}.jsonl"
        write_jsonl(path, docs)
        return path

    def adhoc(self, run_id):
        return read_jsonl(self.base / f"adhoc_{run_id}.jsonl")

    def write_catalogue(self, catalogue):
        write_json(self.base / "catalogue.json",
                   {"jds": list(catalogue.jds.values()), "rubrics": list(catalogue.rubrics.values()),
                    "modules": list(catalogue.modules.values()), "issues": catalogue.issues})

    def latest(self, employee_id):
        p = self.base / "latest" / f"{employee_id}.json"
        return read_json(p) if p.exists() else None

    def erase(self, employee_id):
        removed = 0
        p = self.base / "latest" / f"{employee_id}.json"
        if p.exists():
            p.unlink()
            removed += 1
        for f in self.base.glob("profiles_*.jsonl"):
            removed += remove_rows(f, lambda r: r.get("employee_id") == employee_id)
        # team documents stay; only this person's links go
        for f in self.base.glob("adhoc_*.jsonl"):
            docs = read_jsonl(f)
            before = sum(len(d.get("links", [])) for d in docs)
            for d in docs:
                d["links"] = [lk for lk in d.get("links", []) if lk.get("employee_id") != employee_id]
            gone = before - sum(len(d["links"]) for d in docs)
            if gone:
                write_jsonl(f, docs)
                removed += gone
        return removed
