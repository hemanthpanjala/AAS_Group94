"""Stage 1: multi-source ingestion into Bronze.

Finds every source file, reads it with retries, stores the untouched bytes in Bronze and
writes a manifest (what came from where, when, with which hash).
One bad source never stops the run: it is logged as failed and the run carries on.
"""
import csv
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from common.retry import with_retry
from .readers import read_source

CATEGORY_BY_FOLDER = {
    "catalogue": "catalogue",          # modules, rubrics, JDs, PoC guides
    "schedule": "schedule",            # leave, shift, calendar signals
    "employees": "employee_profile",   # resumes, feedback, notes, briefs
    "adhoc": "adhoc",                  # meeting notes, KT documents
}

# What a single source can fail with: unreadable file, bad encoding, bad JSON or CSV.
SOURCE_ERRORS = (OSError, ValueError, csv.Error)


@dataclass
class SourceInfo:
    source_id: str
    path: Path
    category: str
    employee_id: str | None
    fmt: str


def discover(root):
    root = Path(root)
    items = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        parts = p.relative_to(root).parts
        category = CATEGORY_BY_FOLDER.get(parts[0], "unknown")
        emp = parts[1].split("_")[0] if parts[0] == "employees" and len(parts) > 2 else None
        items.append(SourceInfo("/".join(parts), p, category, emp, p.suffix.lower().lstrip(".")))
    return items


def ingest_all(cfg, run_id, root, bronze_dir, audit, injector=None, sleep=time.sleep):
    root = Path(root)
    if not root.is_dir():
        # a wrong input path is a setup error, not a bad source: stop instead of "succeeding" with nothing
        raise FileNotFoundError(f"input folder not found: {root}")
    run_dir = Path(bronze_dir) / run_id
    retry = cfg["ingestion"]
    manifest, contents = [], {}

    for info in discover(root):
        audit.log("ingestion", "source_found", source_id=info.source_id, category=info.category)
        entry = {"run_id": run_id, "source_id": info.source_id, "category": info.category,
                 "employee_id": info.employee_id, "format": info.fmt,
                 "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        manifest.append(entry)
        try:
            raw, obj = with_retry(lambda: read_source(info.path, info.source_id, injector),
                                  audit=audit, stage="ingestion", source_id=info.source_id,
                                  retries=retry["max_retries"], backoff=retry["backoff_seconds"],
                                  factor=retry["backoff_factor"], sleep=sleep)
        except SOURCE_ERRORS as e:
            entry.update(status="failed", error=type(e).__name__)
            audit.log("ingestion", "source_failed", status="error", source_id=info.source_id,
                      category=info.category, error=type(e).__name__, message=str(e)[:200])
            continue

        sha = hashlib.sha256(raw).hexdigest()
        dest = run_dir / info.source_id
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        entry.update(status="ingested", bytes=len(raw), sha256=sha)
        contents[info.source_id] = {"obj": obj, "sha256": sha, "info": info}
        audit.log("ingestion", "source_ingested", source_id=info.source_id,
                  category=info.category, bytes=len(raw), sha256=sha[:12])

    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "_manifest.jsonl").write_text("".join(json.dumps(e) + "\n" for e in manifest), encoding="utf-8")
    ok = sum(1 for e in manifest if e["status"] == "ingested")
    audit.log("ingestion", "stage_done", status="ok" if ok == len(manifest) else "warn",
              sources=len(manifest), ingested=ok, failed=len(manifest) - ok)
    return manifest, contents
