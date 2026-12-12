"""Ingestion stage: sources to Bronze, catalogue check, one candidate per employee, ad-hoc docs."""
from pathlib import Path

from common.catalogue import Catalogue
from governance.pii import mask_text
from ingestion import parse
from ingestion.adhoc import parse_adhoc_doc
from ingestion.ingest import ingest_all

NAME = "ingestion"
FEED_ID = "schedule/leave_shift_feed.csv"
CALENDAR_ID = "schedule/calendar_events.json"


def run(ctx):
    audit, vocab = ctx.audit, ctx.cfg["tool_vocab"]
    manifest, contents = ingest_all(ctx.cfg, ctx.run_id, ctx.input_path, ctx.output_path / "bronze",
                                    audit, ctx.injector, ctx.sleep)

    catalogue = Catalogue.from_contents(contents)
    for issue in catalogue.issues:
        audit.log("catalogue", "catalogue_item_rejected", status="warn", **issue)
    audit.log("catalogue", "catalogue_loaded", jds=len(catalogue.jds), rubrics=len(catalogue.rubrics),
              modules=len(catalogue.modules), rejected=len(catalogue.issues))

    if FEED_ID not in contents:
        audit.log("ingestion", "schedule_feed_unavailable", status="error",
                  note="employees will fail gate Q006 until the feed loads")
    feed_rows, calendar, rejected = parse.clean_schedule_sources(
        contents.get(FEED_ID, {}).get("obj", []), contents.get(CALENDAR_ID, {}).get("obj", []))
    for source, rows in rejected.items():
        if rows:
            audit.log("ingestion", "schedule_rows_rejected", status="warn", source=source, rows=rows)

    by_employee = {}
    for sid, entry in contents.items():
        emp = entry["info"].employee_id
        if emp:
            by_employee.setdefault(emp, {})[Path(sid).name] = dict(entry, source_id=sid)

    candidates = []
    for emp in sorted(by_employee):
        cand, dropped = parse.build_candidate(emp, by_employee[emp], catalogue, feed_rows, calendar,
                                              vocab, ctx.run_id)
        audit.log("parse", "candidate_built", employee_id=emp, case_type=cand.get("case_type"),
                  dropped_fields=dropped, sources=len(by_employee[emp]))
        candidates.append(cand)

    adhoc_docs = []
    for sid, entry in sorted(contents.items()):
        if entry["info"].category != "adhoc":
            continue
        if not isinstance(entry["obj"], str):
            audit.log("parse", "adhoc_skipped", status="warn", source_id=sid,
                      note="ad-hoc documents must be text (.md or .txt)")
            continue
        masked, found = mask_text(entry["obj"])
        pii_types = sorted({f.type for f in found})
        if found:
            audit.log("privacy", "adhoc_masked", source_id=sid, pii_types=pii_types, count=len(found))
        doc = parse_adhoc_doc(masked, sid, entry["sha256"], vocab, ctx.as_of)
        doc["pii_types"] = pii_types
        audit.log("parse", "adhoc_parsed", source_id=sid, doc_type=doc["doc_type"], items=len(doc["items"]),
                  tools=len(doc["tools_mentioned"]), schedule_signals=len(doc["schedule_signals"]))
        adhoc_docs.append(doc)

    ctx.state.update(manifest=manifest, contents=contents, catalogue=catalogue, candidates=candidates,
                     adhoc_docs=adhoc_docs)
