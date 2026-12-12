"""Rule-based parsing of one employee folder into a candidate record.
Kept rule based so results are repeatable and need no network."""
import re
from datetime import date

KV = re.compile(r"^([A-Za-z][A-Za-z0-9 /_-]*):\s*(.*)$")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
HANDOFF_WORDS = ("has the access", "handled it", "handover", "hand over", "handoff", "owned by", "request to")
STAKEHOLDER_WORDS = ("stakeholder", "sync", "sign off", "sign-off", "status update", "review", "client", "team")

# record section -> JSON file in the employee folder, copied into the record as is
JSON_SECTIONS = {
    "interview_feedback": "interview_feedback.json",
    "appraisals": "appraisals.json",
    "feedback_360": "feedback_360.json",
    "delivery_history": "delivery_history.json",
    "committee_inputs": "committee_input.json",
}


def parse_kv(text):
    kv, bullets, other = {}, [], []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("- "):
            bullets.append(s[2:].strip())
            continue
        m = KV.match(s)
        if m:
            kv[m.group(1).strip().lower()] = m.group(2).strip()
        else:
            other.append(s)
    return kv, bullets, other


def _split(value):
    return [s.strip() for s in value.split(",") if s.strip()]


def has_term(term, text):
    """Whole-word, case-insensitive match ("Git" does not match "GitHub")."""
    return re.search(r"(?<![\w])" + re.escape(term.lower()) + r"(?![\w])", text.lower()) is not None


def jd_text(catalogue, ref):
    """Required skills and responsibilities of the referenced JD as one string, '' if unknown."""
    if not isinstance(ref, dict) or not ref.get("jd_id"):
        return ""
    jd = catalogue.jd(ref["jd_id"], ref.get("version"))
    return " ".join(jd["required_skills"] + jd["responsibilities"]) if jd else ""


def initials(name):
    return ".".join(p[0].upper() for p in name.split()) + "."


def parse_resume(text):
    """Keeps skills, experience and the free-text summary. Name, email and phone are
    dropped on purpose (data minimisation): only initials are kept."""
    kv, _, other = parse_kv(text)
    m = re.search(r"\d+", kv.get("experience", ""))
    return {
        "display_name": initials(kv["name"]) if kv.get("name") else None,
        "skills": _split(kv.get("skills", "")),
        "experience_years": int(m.group()) if m else None,
        "summary": kv.get("summary", ""),
        "extra_lines": other,
        "dropped_fields": [k for k in ("name", "email", "phone") if k in kv],
    }


def parse_week1_notes(text, jd_words, vocab, source_id):
    """One entry per bullet, tagged against the JD: tool_gap, handoff, stakeholder or covered_by_jd.
    With no JD to compare against, every tool counts as a gap."""
    lines = text.splitlines()
    head = DATE.search(lines[0]) if lines else None
    notes = []
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if not s.startswith("- "):
            continue
        body = s[2:].strip()
        low = body.lower()
        found = [t for t in vocab if has_term(t, body)]
        missing = [t for t in found if not has_term(t, jd_words)] if jd_words else found
        tags = []
        if missing:
            tags.append("tool_gap")
        if any(k in low for k in HANDOFF_WORDS):
            tags.append("handoff")
        if any(k in low for k in STAKEHOLDER_WORDS):
            tags.append("stakeholder")
        if not tags:
            tags.append("covered_by_jd" if found else "other")
        notes.append({"line_no": no, "text": body, "tags": tags, "delta_type": tags[0],
                      "tools_mentioned": found, "tools_not_in_jd": missing,
                      "note_date": head.group() if head else None, "source_id": source_id})
    return notes


def parse_poc_brief(text, current_skills):
    kv, bullets, _ = parse_kv(text)
    window = DATE.findall(kv.get("delivery window", ""))
    required = _split(kv.get("required skills", ""))
    known = {s.lower() for s in _split(kv.get("current stack", "")) + current_skills}
    return {
        "project": kv.get("project"),
        "target_platform": kv.get("target platform"),
        "current_stack": _split(kv.get("current stack", "")),
        "required_skills": required,
        "not_in_current_skills": [s for s in required if s.lower() not in known],
        "delivery_start": window[0] if len(window) > 0 else None,
        "delivery_end": window[1] if len(window) > 1 else None,
        "scope": bullets,
    }


def _usable(row, required, date_fields, number_fields=()):
    try:
        for f in date_fields:
            date.fromisoformat(row[f])
        for f in number_fields:
            float(row[f])
        return all(row[f] for f in required)
    except (KeyError, TypeError, ValueError):
        return False


def clean_schedule_sources(feed_rows, calendar):
    """Drop leave/shift rows and calendar events that cannot be used, so one bad row cannot
    crash the run. Returns (feed_rows, calendar, rejected) where rejected lists the bad
    feed row numbers (the header is row 1) and calendar positions (from 0)."""
    feed_ok, cal_ok = [], []
    rejected = {"leave_shift_feed": [], "calendar_events": []}
    for n, r in enumerate(feed_rows, 2):
        if _usable(r, ("employee_id", "entry_type"), ("start_date", "end_date", "feed_date"),
                   ("weekly_hours_available",)):
            feed_ok.append(r)
        else:
            rejected["leave_shift_feed"].append(n)
    for n, e in enumerate(calendar if isinstance(calendar, list) else []):
        if _usable(e, ("employee_id", "type", "title"), ("start", "end")):
            cal_ok.append(e)
        else:
            rejected["calendar_events"].append(n)
    return feed_ok, cal_ok, rejected


def build_schedule(employee_id, feed_rows, calendar):
    """Expects rows that went through clean_schedule_sources."""
    rows = [r for r in feed_rows if r["employee_id"] == employee_id]
    if not rows:
        return None
    entries = [{"entry_type": r["entry_type"], "start": r["start_date"], "end": r["end_date"],
                "weekly_hours_available": float(r["weekly_hours_available"])} for r in rows]
    events = [{"type": e["type"], "title": e["title"], "start": e["start"], "end": e["end"]}
              for e in calendar if e["employee_id"] == employee_id]
    return {"feed_as_of": max(r["feed_date"] for r in rows), "entries": entries, "calendar": events}


def build_candidate(employee_id, files, catalogue, feed_rows, calendar, vocab, run_id):
    """files = {filename: {"obj", "source_id", "sha256"}} for one employee folder.
    Never raises on missing or odd input: missing pieces stay empty and the quality gates report them.
    Returns (record, names of contact fields dropped from the resume)."""
    provenance = []

    def take(section, name):
        if name not in files or not files[name]["obj"]:
            return None
        provenance.append({"section": section, "source_id": files[name]["source_id"],
                           "sha256": files[name]["sha256"][:12]})
        return files[name]["obj"]

    case = take("profile", "case.json")
    case = case if isinstance(case, dict) else {}
    resume_text = take("resume", "resume.txt")
    resume = parse_resume(resume_text) if resume_text else None
    skills = resume["skills"] if resume else []

    rec = {
        "record_id": f"PR-{employee_id}-{run_id}",
        "run_id": run_id,
        "employee_id": employee_id,
        "case_type": case.get("case_type"),
        "manager_id": case.get("manager_id"),
        "display_name": resume["display_name"] if resume else None,
        "experience_years": resume["experience_years"] if resume else None,
        "jd_ref": case.get("jd_ref"),
        "target_jd_ref": case.get("target_jd_ref"),
        "rubric_ref": case.get("rubric_ref"),
        "skills_current": skills,
        "free_text": {"resume_summary": resume["summary"], "resume_extra": resume["extra_lines"]} if resume else None,
    }
    for section, name in JSON_SECTIONS.items():
        data = take(section, name)
        if data:
            rec[section] = data
    notes = take("week1_notes", "week1_notes.txt")
    if notes:
        rec["week1_notes"] = parse_week1_notes(notes, jd_text(catalogue, case.get("jd_ref")), vocab,
                                               files["week1_notes.txt"]["source_id"])
    brief = take("poc_brief", "poc_brief.txt")
    if brief:
        rec["poc_brief"] = parse_poc_brief(brief, skills)

    rec["schedule"] = build_schedule(employee_id, feed_rows, calendar)
    rec["provenance"] = provenance
    return rec, (resume or {}).get("dropped_fields", [])
