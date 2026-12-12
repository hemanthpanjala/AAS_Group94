"""Quality gate stage: check records and ad-hoc documents, quarantine failures, write reports."""
from quality_gates import gates
from quality_gates.profile import profile_run, write_reports
from storage.quarantine import QuarantineStore
from storage.silver import SilverStore

NAME = "quality_gates"


def run(ctx):
    st = ctx.state
    silver = SilverStore(ctx.output_path / "silver")
    quarantine = QuarantineStore(ctx.output_path / "quarantine")

    results = []
    for cand in st["candidates"]:
        emp = cand["employee_id"]
        res = gates.evaluate(cand, st["catalogue"], ctx.as_of, ctx.cfg, silver.latest(emp))
        ctx.audit.log("quality_gate", "record_evaluated",
                      status="warn" if res.status == "QUARANTINE" else "ok",
                      employee_id=emp, gate_status=res.status, blocking=res.blocking_codes,
                      warnings=res.warning_codes, pii_types=sorted({f["type"] for f in res.pii_findings}),
                      fallback=(res.fallback or {}).get("action"))
        if res.status == "QUARANTINE":
            quarantine.write(ctx.run_id, res, [p["source_id"] for p in cand["provenance"]])
        results.append(res)

    adhoc_results = []
    for doc in st.get("adhoc_docs", []):
        res = gates.evaluate_adhoc(doc, ctx.run_id)
        ctx.audit.log("quality_gate", "document_evaluated",
                      status="warn" if res.status == "QUARANTINE" else "ok",
                      source_id=doc["source_id"], gate_status=res.status, blocking=res.blocking_codes,
                      warnings=res.warning_codes)
        if res.status == "QUARANTINE":
            quarantine.write(ctx.run_id, res, [doc["source_id"]])
        adhoc_results.append(res)

    prof = profile_run(ctx.run_id, st["manifest"], st["candidates"], results, adhoc_results)
    write_reports(ctx.reports_dir, ctx.run_id, prof, results, adhoc_results)
    st.update(results=results, adhoc_results=adhoc_results, profile=prof)
