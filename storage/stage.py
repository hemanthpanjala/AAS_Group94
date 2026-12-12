"""Storage stage: load Silver, OLAP, OLTP and the vector index from what passed the gates."""
from governance.privacy import purge_expired_raw
from ingestion.adhoc import reconcile_adhoc
from storage.loaders import build_vector_docs, rating_means
from storage.olap import OlapStore
from storage.oltp import OltpStore
from storage.silver import SilverStore
from storage.vector import VectorStore

NAME = "storage"


def link_documents(docs, records, catalogue, audit):
    """Attach to each ad-hoc document its links to the employees it concerns."""
    linked = []
    for doc in docs:
        links = [lk for lk in (reconcile_adhoc(doc, rec, catalogue) for rec in records) if lk]
        audit.log("storage", "adhoc_reconciled", source_id=doc["source_id"],
                  linked_employees=[lk["employee_id"] for lk in links],
                  deltas=sum(len(lk["deltas"]) for lk in links),
                  schedule_checks=sum(len(lk["schedule_checks"]) for lk in links))
        linked.append(dict(doc, links=links))
    return linked


def olap_rows(run_id, records, results, catalogue, linked_docs):
    """Rows for every OLAP table, as tuples in column order (see storage/olap.py)."""
    rows = {t: [] for t in ("dim_employee", "fact_skill", "fact_week1_delta", "fact_adhoc_link",
                            "fact_quality", "dim_jd")}
    for rec in records:
        emp = rec["employee_id"]
        means = rating_means(rec)
        rows["dim_employee"].append((run_id, emp, rec["case_type"], rec["manager_id"], rec.get("experience_years"),
                                     rec["jd_ref"]["jd_id"], rec["jd_ref"].get("version")))
        for s in rec["skills_current"]:
            rows["fact_skill"].append((run_id, emp, s, "have", means.get(s)))
        for ref_name, kind in (("jd_ref", "required"), ("target_jd_ref", "target_required")):
            ref = rec.get(ref_name)
            jd = catalogue.jd(ref["jd_id"], ref.get("version")) if ref else None
            for s in (jd or {}).get("required_skills", []):
                rows["fact_skill"].append((run_id, emp, s, kind, means.get(s)))
        for n in rec.get("week1_notes") or []:
            rows["fact_week1_delta"].append((run_id, emp, n["line_no"], n["delta_type"],
                                             ", ".join(n["tools_not_in_jd"]), n["source_id"]))
    for doc in linked_docs:
        for lk in doc["links"]:
            for d in lk["deltas"]:
                rows["fact_adhoc_link"].append((run_id, lk["employee_id"], doc["source_id"], d["line_no"], "delta",
                                                d["delta_type"], ", ".join(d["tools_not_in_jd"]), None, None))
            for c in lk["schedule_checks"]:
                rows["fact_adhoc_link"].append((run_id, lk["employee_id"], doc["source_id"], c["line_no"],
                                                "schedule", None, None, c["date"], c["result"]))
    for r in results:
        rows["fact_quality"].append((run_id, r.record_id, r.employee_id, r.status,
                                     ",".join(r.blocking_codes), ",".join(r.warning_codes)))
    rows["dim_jd"] = [(j["jd_id"], j["version"], j["role"], j["level"], j["status"])
                      for j in catalogue.jds.values()]
    return rows


def run(ctx):
    st, run_id, out, audit = ctx.state, ctx.run_id, ctx.output_path, ctx.audit
    catalogue, results = st["catalogue"], st["results"]
    records = [r.masked_record for r in results if r.status != "QUARANTINE"]
    docs = [r.masked_record for r in st.get("adhoc_results", []) if r.status != "QUARANTINE"]
    linked_docs = link_documents(docs, records, catalogue, audit)

    silver = SilverStore(out / "silver")
    silver.write_run(run_id, records)
    silver.write_catalogue(catalogue)
    silver.write_adhoc(run_id, linked_docs)

    olap = OlapStore(out / "olap")
    rows = olap_rows(run_id, records, results, catalogue, linked_docs)
    olap.load_run(run_id, rows)
    olap.close()
    st["olap_engine"] = olap.kind
    audit.log("storage", "olap_loaded", engine=olap.kind, employees=len(rows["dim_employee"]),
              skills=len(rows["fact_skill"]), week1_deltas=len(rows["fact_week1_delta"]))

    oltp = OltpStore(out / "oltp")
    oltp.set_states(run_id, [(r.employee_id, r.masked_record.get("case_type"), r.status, r.record_id)
                             for r in results])
    oltp.close()
    audit.log("storage", "oltp_loaded", employees=len(results))

    vector_docs = build_vector_docs(catalogue, st["contents"], records, audit, docs)
    VectorStore(out / "vector" / "store.joblib").build(vector_docs)
    audit.log("storage", "vector_loaded", documents=len(vector_docs), index="tfidf")

    # DPDP storage limitation
    purge_expired_raw(out / "bronze", ctx.cfg["privacy"]["retention_days_raw"], audit)
