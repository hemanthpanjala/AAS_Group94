"""Ad-hoc documents (meeting notes, KT documents, transcripts): parse them line by line and
link them to the employees they concern."""
import re
from datetime import date, timedelta
from pathlib import PurePosixPath

from ingestion.parse import DATE, HANDOFF_WORDS, STAKEHOLDER_WORDS, has_term, jd_text

ADHOC_HANDOFF_WORDS = HANDOFF_WORDS + ("ask ", "access", "service account", "only the")
KNOWN_ISSUE_WORDS = ("quirk", "times out", "workaround", "known issue", "instead", "breaks", "fails")
SCHEDULE_WORDS = ("freeze", "release", "deadline", "go-live", "go live", "cutover", "leave", "travel",
                  "moves to", "starts", "ends", "milestone", "demo", "due")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun",
                                      "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DAY_MON = re.compile(r"\b(\d{1,2})\s+" + _MON + r"\b", re.I)
MON_DAY = re.compile(r"\b" + _MON + r"\s+(\d{1,2})\b", re.I)
MONTH_ONLY = re.compile(r"\b(?:in|from|by|until)\s+(january|february|march|april|may|june|july|august|"
                        r"september|october|november|december)\b", re.I)


def _resolve_year(month, day, as_of):
    """"16 Dec" has no year: use the as-of year, or next year if that is over 6 months back."""
    try:
        d = date(as_of.year, month, day)
    except ValueError:
        return None
    if d < as_of - timedelta(days=183):
        d = date(as_of.year + 1, month, day)
    return d


def find_dates(text, as_of):
    """Finds 2026-12-16, 16 Dec, Dec 16, or a bare month ("in January")."""
    out = [{"date_text": m.group(), "date": m.group(), "month": m.group()[:7]} for m in DATE.finditer(text)]
    for rx, day_first in ((DAY_MON, True), (MON_DAY, False)):
        for m in rx.finditer(text):
            day, mon = (m.group(1), m.group(2)) if day_first else (m.group(2), m.group(1))
            d = _resolve_year(MONTHS[mon[:3].lower()], int(day), as_of)
            if d:
                out.append({"date_text": m.group(), "date": d.isoformat(), "month": d.isoformat()[:7]})
    if not out:
        for m in MONTH_ONLY.finditer(text):
            d = _resolve_year(MONTHS[m.group(1)[:3].lower()], 1, as_of)
            out.append({"date_text": m.group(1), "date": None, "month": d.isoformat()[:7]})
    return out


def _doc_type(source_id, title):
    s = (PurePosixPath(source_id).stem + " " + title).lower()
    if "transcript" in s:
        return "transcript"
    if re.search(r"\bkt\b|handover|hand over|knowledge transfer", s.replace("_", " ")):
        return "kt_document"
    if "meeting" in s or "sync" in s or "minutes" in s:
        return "meeting_notes"
    return "other"


def _tags(text, tools, dates):
    low = text.lower()
    tags = []
    if tools:
        tags.append("tool")
    if any(k in low for k in ADHOC_HANDOFF_WORDS):
        tags.append("handoff")
    if any(k in low for k in STAKEHOLDER_WORDS):
        tags.append("stakeholder")
    if any(k in low for k in KNOWN_ISSUE_WORDS):
        tags.append("known_issue")
    if dates and any(k in low for k in SCHEDULE_WORDS):
        tags.append("schedule")
    return tags or ["other"]


def parse_adhoc_doc(masked_text, source_id, sha256, vocab, as_of):
    """First non-empty line is the title; every other line is a tagged item with its line number.
    Expects text that is already masked."""
    title, items = None, []
    for no, line in enumerate(masked_text.replace("\r", "").split("\n"), 1):
        s = line.strip().lstrip("#").strip()
        if not s:
            continue
        if title is None:
            title = s
            continue
        body = s[2:].strip() if s.startswith("- ") else s
        tools = [t for t in vocab if has_term(t, body)]
        dates = find_dates(body, as_of)
        items.append({"line_no": no, "text": body, "tags": _tags(body, tools, dates),
                      "tools_mentioned": tools, "dates": dates})
    title = title or ""
    head_dates = (DATE.findall(PurePosixPath(source_id).stem)
                  or [d["date"] for d in find_dates(title, as_of) if d["date"]])
    signals = [{"line_no": i["line_no"], "text": i["text"], "date": d["date"], "month": d["month"],
                "date_text": d["date_text"]}
               for i in items if "schedule" in i["tags"] for d in i["dates"]]
    return {
        "doc_id": f"adhoc:{source_id}",
        "source_id": source_id,
        "sha256": sha256[:12],
        "doc_type": _doc_type(source_id, title),
        "title": title,
        "doc_date": head_dates[0] if head_dates else None,
        "tools_mentioned": sorted({t for i in items for t in i["tools_mentioned"]}),
        "items": items,
        "schedule_signals": signals,
    }


def reconcile_adhoc(doc, rec, catalogue):
    """Link a document to one employee, or return None if it does not concern them.

    Linked by tools: a tool in the document is in the employee's JD or working context.
    Every dated line is then checked, and lines with tools outside the JD, handoffs or
    known issues are listed as deltas.
    Linked by date only: a dated line falls on their calendar or inside their PoC window.
    Only those dated lines are reported, with no deltas.
    """
    jd = jd_text(catalogue, rec.get("jd_ref")) + " " + jd_text(catalogue, rec.get("target_jd_ref"))
    poc = rec.get("poc_brief") or {}
    context = set(rec.get("skills_current") or []) | set(poc.get("required_skills") or []) \
        | set(poc.get("current_stack") or [])
    for n in rec.get("week1_notes") or []:
        context |= set(n.get("tools_mentioned") or [])
    context = {c.lower() for c in context}
    matched = sorted(t for t in doc["tools_mentioned"] if has_term(t, jd) or t.lower() in context)

    calendar = (rec.get("schedule") or {}).get("calendar") or []
    start, end = poc.get("delivery_start"), poc.get("delivery_end")
    checks = []
    for s in doc["schedule_signals"]:
        if not s["date"]:
            continue
        hits = [c for c in calendar if c["start"] <= s["date"] <= c["end"]]
        inside = bool(start and end and start <= s["date"] <= end)
        if hits:
            result = "confirmed_by_calendar_feed"
        elif inside:
            result = "missing_from_calendar_feed_inside_assignment_window"
        else:
            result = "missing_from_calendar_feed"
        checks.append({"line_no": s["line_no"], "date": s["date"], "in_calendar_feed": bool(hits),
                       "calendar_event_types": sorted({c["type"] for c in hits}),
                       "inside_assignment_window": inside, "result": result})

    deltas = []
    if matched:
        for i in doc["items"]:
            missing = [t for t in i["tools_mentioned"] if not has_term(t, jd)]
            flags = [t for t in i["tags"] if t in ("handoff", "known_issue")]
            if missing or flags:
                deltas.append({"line_no": i["line_no"], "delta_type": "tool_gap" if missing else flags[0],
                               "tools_not_in_jd": missing, "tags": i["tags"]})
    else:
        checks = [c for c in checks if c["in_calendar_feed"] or c["inside_assignment_window"]]
        if not checks:
            return None
    return {"employee_id": rec["employee_id"], "source_id": doc["source_id"], "matched_on": matched,
            "deltas": deltas, "schedule_checks": checks}
