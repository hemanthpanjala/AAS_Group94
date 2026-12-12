"""Helpers that turn gate-approved records into rows / documents for the OLAP and vector layers."""
from governance.pii import mask_text


def rating_means(rec):
    sums = {}
    for i in (rec.get("interview_feedback") or {}).get("interviewers", []):
        for s, v in (i.get("skill_ratings") or {}).items():
            sums.setdefault(s, []).append(v)
    for r in rec.get("feedback_360") or []:
        for s, v in (r.get("ratings") or {}).items():
            sums.setdefault(s, []).append(v)
    return {s: sum(v) / len(v) for s, v in sums.items()}


def build_vector_docs(catalogue, contents, passed, audit, adhoc_docs=()):
    """Ad-hoc documents are indexed line by line, keeping line number and tags."""
    docs = []
    for (jid, ver), jd in catalogue.jds.items():
        if jd["status"] == "current":
            text = f"{jd['role']}. Skills: {', '.join(jd['required_skills'])}. " + ". ".join(jd["responsibilities"])
            docs.append({"doc_id": f"jd:{jid}:v{ver}", "text": text,
                         "meta": {"category": "jd", "source_id": "catalogue/jds.json", "jd_id": jid, "version": ver}})
    for (rid, ver), rb in catalogue.rubrics.items():
        if rb["status"] == "current":
            text = f"{rb['task_type']} rubric. Criteria: {', '.join(c['name'] for c in rb['criteria'])}. Reviewer: {rb['reviewer_role']}."
            docs.append({"doc_id": f"rubric:{rid}:v{ver}", "text": text,
                         "meta": {"category": "rubric", "source_id": "catalogue/rubrics.json", "rubric_id": rid, "version": ver}})
    for mid, m in catalogue.modules.items():
        docs.append({"doc_id": f"module:{mid}", "text": f"{m['title']}. Skills: {', '.join(m['skills'])}.",
                     "meta": {"category": "module", "source_id": "catalogue/modules.json", "module_id": mid}})
    for sid, entry in contents.items():
        if sid.startswith("catalogue/poc_guides/"):
            masked, found = mask_text(entry["obj"])
            if found:
                audit.log("privacy", "guide_masked", source_id=sid, pii_types=sorted({f.type for f in found}), count=len(found))
            chunks = [c.strip() for c in masked.replace("\r", "").split("\n") if len(c.strip()) > 25]
            for i, c in enumerate(chunks):
                docs.append({"doc_id": f"{sid}#{i}", "text": c, "meta": {"category": "poc_guide", "source_id": sid}})
    for d in adhoc_docs:
        for it in d["items"]:
            docs.append({"doc_id": f"{d['source_id']}#L{it['line_no']}", "text": f"{d['title']}: {it['text']}",
                         "meta": {"category": "adhoc", "source_id": d["source_id"], "line_no": it["line_no"],
                                  "doc_type": d["doc_type"], "doc_date": d["doc_date"], "tags": it["tags"]}})
    for rec in passed:
        for n in rec.get("week1_notes") or []:
            docs.append({"doc_id": f"week1:{rec['employee_id']}:{n['line_no']}", "text": n["text"],
                         "meta": {"category": "week1_note", "source_id": n["source_id"], "employee_id": rec["employee_id"],
                                  "line_no": n["line_no"], "delta_type": n["delta_type"]}})
    return docs
