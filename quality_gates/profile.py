"""Data profiling: what came in, how complete it is, and what the gates decided."""
import json
from collections import Counter
from pathlib import Path

CHECKS = {
    "manager_id": lambda r: bool(r.get("manager_id")),
    "jd_ref.version": lambda r: (r.get("jd_ref") or {}).get("version") is not None,
    "rubric_ref.version": lambda r: (r.get("rubric_ref") or {}).get("version") is not None,
    "skills_current": lambda r: bool(r.get("skills_current")),
    "schedule": lambda r: bool((r.get("schedule") or {}).get("entries")),
}


def profile_run(run_id, manifest, candidates, results, adhoc_results=()):
    by_cat = Counter(m["category"] for m in manifest)
    by_fmt = Counter(m["format"] for m in manifest)
    failed = [m["source_id"] for m in manifest if m["status"] == "failed"]
    n = max(len(candidates), 1)
    completeness = {k: round(sum(1 for c in candidates if fn(c)) / n, 2) for k, fn in CHECKS.items()}
    docs = [r.masked_record for r in adhoc_results]
    return {
        "run_id": run_id,
        "sources": {"total": len(manifest), "failed": failed, "by_category": dict(by_cat), "by_format": dict(by_fmt)},
        "records": {"total": len(candidates), "by_case": dict(Counter(c.get("case_type") for c in candidates))},
        "field_completeness": completeness,
        "gate_outcomes": dict(Counter(r.status for r in results)),
        "reason_codes": dict(Counter(c for r in results for c in (r.blocking_codes + r.warning_codes))),
        "adhoc_documents": {
            "total": len(docs),
            "by_type": dict(Counter(d.get("doc_type") for d in docs)),
            "items": sum(len(d.get("items", [])) for d in docs),
            "schedule_signals": sum(len(d.get("schedule_signals", [])) for d in docs),
            "gate_outcomes": dict(Counter(r.status for r in adhoc_results)),
            "reason_codes": dict(Counter(c for r in adhoc_results for c in (r.blocking_codes + r.warning_codes))),
        },
    }


def write_reports(reports_dir, run_id, profile, results, adhoc_results=()):
    d = Path(reports_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"profile_{run_id}.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    lines = [f"# Quality gate report: {run_id}", "",
             "| Employee | Status | Blocking | Warnings |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.employee_id} | {r.status} | {', '.join(r.blocking_codes) or '-'} | "
                     f"{', '.join(r.warning_codes) or '-'} |")
    lines += ["", "## Details", ""]
    for r in results:
        if not r.issues:
            continue
        lines.append(f"### {r.employee_id} ({r.status})")
        for i in r.issues:
            lines.append(f"- {i['code']} {i['severity']}: {i['field']}: {i['message']}")
        if r.fallback:
            lines.append(f"- Action: {r.fallback['action']}, routed to {', '.join(r.fallback['route_to'])}")
        lines.append("")
    if adhoc_results:
        lines += ["## Ad-hoc documents", "", "| Document | Type | Status | Blocking | Warnings |", "|---|---|---|---|---|"]
        for r in adhoc_results:
            doc = r.masked_record
            lines.append(f"| {doc['source_id']} | {doc.get('doc_type')} | {r.status} | "
                         f"{', '.join(r.blocking_codes) or '-'} | {', '.join(r.warning_codes) or '-'} |")
        lines.append("")
    (d / f"gate_report_{run_id}.md").write_text("\n".join(lines), encoding="utf-8")
