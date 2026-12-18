"""Runs the stages in order. To add a stage, create <folder>/stage.py with NAME and run(ctx) and list it in STAGES.

Each stage gets a RunContext (common/context.py). Stages hand data to each other through ctx.state and
through files in the data lake (see contracts/stage_interface.md).
"""
import importlib
import time
from datetime import date
from pathlib import Path

from common.audit import AuditLog
from common.config import ROOT, load_config
from common.context import RunContext
from ingestion.readers import FailureInjector

STAGES = [
    "ingestion.stage",
    "quality_gates.stage",
    "storage.stage",
    "feature_engineering.stage",
    "learning_plan.stage",
    "scheduling.stage",
    "versioning.stage",
    # later stages go here, in order (see orchestration/README.md)
]


def make_injector(mode):
    if mode == "transient":
        return FailureInjector({"leave_shift_feed": 2})
    if mode == "permanent":
        return FailureInjector({"leave_shift_feed": 99})
    return None


def run_pipeline(run_id, input_path, output_path, cfg=None, inject="none", log_path=None,
                 reports_dir=None, sleep=time.sleep, stages=None):
    cfg = cfg or load_config()
    audit = AuditLog(log_path or ROOT / cfg["paths"]["logs"] / "pipeline_audit.jsonl", run_id)
    ctx = RunContext(run_id=run_id, cfg=cfg, input_path=Path(input_path), output_path=Path(output_path),
                     audit=audit, reports_dir=Path(reports_dir or ROOT / cfg["paths"]["reports"]),
                     as_of=date.fromisoformat(cfg["as_of_date"]), injector=make_injector(inject), sleep=sleep)
    t0 = time.time()
    audit.log("run", "run_started", input=str(input_path), as_of=str(ctx.as_of), inject_failure=inject)

    for name in stages or STAGES:
        mod = importlib.import_module(name)
        audit.log("run", "stage_started", stage_name=mod.NAME)
        try:
            mod.run(ctx)
        except Exception as e:
            audit.log("run", "stage_failed", status="error", stage_name=mod.NAME, error=type(e).__name__)
            raise
        audit.log("run", "stage_finished", stage_name=mod.NAME)

    st = ctx.state
    results = st.get("results", [])
    manifest = st.get("manifest", [])
    summary = {"run_id": run_id, "sources": len(manifest),
               "failed_sources": [m["source_id"] for m in manifest if m["status"] == "failed"],
               "passed": [r.employee_id for r in results if r.status != "QUARANTINE"],
               "quarantined": [r.employee_id for r in results if r.status == "QUARANTINE"],
               "results": {r.employee_id: {"status": r.status, "blocking": r.blocking_codes, "warnings": r.warning_codes}
                           for r in results},
               "plans": st.get("plan_summary", {}),
               "olap_engine": st.get("olap_engine"), "seconds": round(time.time() - t0, 2)}
    audit.log("run", "run_finished", passed=len(summary["passed"]), quarantined=len(summary["quarantined"]),
              seconds=summary["seconds"])
    return summary
