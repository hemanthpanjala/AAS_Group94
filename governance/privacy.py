"""DPDP helpers: right to erasure and raw-data retention. The audit log gets counts only."""
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.jsonl import read_jsonl, remove_rows


def purge_expired_raw(bronze_dir, retention_days, audit, now=None):
    """Delete Bronze runs older than retention_days (age from the manifest).
    Folders without a manifest are kept and reported."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=retention_days)
    purged, kept, unknown = [], 0, []
    for run_dir in sorted(Path(bronze_dir).glob("*")):
        if not run_dir.is_dir():
            continue
        try:
            times = [datetime.fromisoformat(e["ingested_at"]) for e in read_jsonl(run_dir / "_manifest.jsonl")]
        except (OSError, ValueError, KeyError, TypeError):    # unreadable manifest: age unknown
            times = []
        if not times:
            unknown.append(run_dir.name)
            continue
        if min(times) < cutoff:
            shutil.rmtree(run_dir)
            purged.append(run_dir.name)
        else:
            kept += 1
    audit.log("privacy", "retention_applied", status="warn" if unknown else "ok",
              retention_days=retention_days, purged_runs=purged, kept_runs=kept, no_manifest=unknown)
    return {"purged_runs": purged, "kept_runs": kept, "no_manifest": unknown}


def erase_employee(employee_id, *, silver, quarantine, olap, oltp, vector, bronze_dir, audit, requested_by, features=None):
    counts = {
        "silver_records": silver.erase(employee_id),
        "quarantine_files": quarantine.erase(employee_id),
        "olap_rows": olap.erase(employee_id),
        "oltp_rows": oltp.erase(employee_id),
        "vector_docs": vector.remove_employee(employee_id),
        "bronze_folders": 0,
    }
    if features is not None:
        counts["feature_rows"]=features.erase(employee_id)
    bronze = Path(bronze_dir)
    for run_dir in bronze.glob("*"):
        if not run_dir.is_dir():
            continue
        for d in run_dir.glob(f"employees/{employee_id}_*"):
            shutil.rmtree(d)
            counts["bronze_folders"] += 1
        remove_rows(run_dir / "_manifest.jsonl", lambda e: e.get("employee_id") == employee_id)
    audit.log("privacy", "erasure_done", employee_id=employee_id, requested_by=requested_by, **counts)
    return counts
