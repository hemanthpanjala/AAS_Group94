"""Runs the pipeline from the command line.

    python run_pipeline.py --clean                          normal run
    python run_pipeline.py --inject-failure transient       schedule feed fails twice, then loads (shows retries)
    python run_pipeline.py --inject-failure permanent       schedule feed never loads (shows fallback routing)
"""
import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from common.config import load_config            # noqa: E402
from orchestration.pipeline import run_pipeline  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--input", default=None)
    ap.add_argument("--output", default=None)
    ap.add_argument("--inject-failure", choices=["none", "transient", "permanent"], default="none")
    ap.add_argument("--clean", action="store_true", help="delete the data lake and log before running")
    args = ap.parse_args()

    cfg = load_config()
    run_id = args.run_id or datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")
    inp = Path(args.input) if args.input else ROOT / cfg["paths"]["synthetic"]
    out = Path(args.output) if args.output else ROOT / cfg["paths"]["lake"]
    if not inp.is_dir():
        ap.error(f"input folder not found: {inp}")
    if args.clean:
        shutil.rmtree(out, ignore_errors=True)
        (ROOT / cfg["paths"]["logs"] / "pipeline_audit.jsonl").unlink(missing_ok=True)

    s = run_pipeline(run_id, inp, out, cfg, inject=args.inject_failure)
    print(f"\nRun {s['run_id']}: {s['sources']} sources, {len(s['failed_sources'])} failed, OLAP engine: {s['olap_engine']}")
    print(f"{'Employee':<10}{'Status':<20}{'Blocking':<38}Warnings")
    for emp, r in s["results"].items():
        print(f"{emp:<10}{r['status']:<20}{', '.join(r['blocking']) or '-':<38}{', '.join(r['warnings']) or '-'}")
    print(f"\nPassed: {s['passed']}  Quarantined: {s['quarantined']}")
    if s["plans"]:
        print(f"\n{'Employee':<10}{'Modules':<9}{'Finish date':<14}{'Deadline':<10}Timeline")
        for emp, p in s["plans"].items():
            print(f"{emp:<10}{p['modules']:<9}{str(p['finish_date']):<14}{str(p['deadline_status'] or '-'):<10}v{p['timeline_version']}")


if __name__ == "__main__":
    main()
