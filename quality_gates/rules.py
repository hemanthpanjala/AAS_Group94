"""The quality-gate rules. Each rule takes (record, ctx) and returns a list of Issue.

severity "block" sends the record to quarantine. "warn" lets it through with a note.
Messages never contain feedback text or personal data.
"""
from dataclasses import dataclass
from datetime import date

from common.catalogue import Catalogue


@dataclass
class Issue:
    code: str
    severity: str      # "block" or "warn"
    field: str
    message: str


@dataclass
class RuleContext:
    catalogue: Catalogue
    as_of: date
    cfg: dict
    pii_findings: list     # [{"path", "type"}] from masking the record


def _jd_refs(rec):
    return [("jd_ref", rec.get("jd_ref")), ("target_jd_ref", rec.get("target_jd_ref"))]


def rule_jd_version_missing(rec, ctx):
    out = []
    for name, ref in _jd_refs(rec):
        if ref and ref.get("jd_id") and ref.get("version") is None:
            out.append(Issue("Q002", "block", f"{name}.version",
                             f"{ref['jd_id']} has no version, so the plan cannot be tied to a JD"))
    return out


def rule_jd_version_outdated(rec, ctx):
    out = []
    for name, ref in _jd_refs(rec):
        if not ref or ref.get("version") is None:
            continue
        jd_id, ver = ref["jd_id"], ref["version"]
        cur = ctx.catalogue.jd_current_version(jd_id)
        if cur is None:
            out.append(Issue("Q010", "block", f"{name}.jd_id", f"{jd_id} is not in the catalogue"))
        elif ver < cur:
            out.append(Issue("Q003", "block", f"{name}.version", f"{jd_id} v{ver} is outdated, current is v{cur}"))
        elif ctx.catalogue.jd(jd_id, ver) is None:
            out.append(Issue("Q010", "block", f"{name}.version", f"{jd_id} v{ver} is not in the catalogue"))
    return out


def rule_rubric_version(rec, ctx):
    ref = rec.get("rubric_ref")
    if not ref or not ref.get("rubric_id"):
        return []
    rid, ver = ref["rubric_id"], ref.get("version")
    cur = ctx.catalogue.rubric_current_version(rid)
    if cur is None:
        return [Issue("Q010", "block", "rubric_ref.rubric_id", f"{rid} is not in the catalogue")]
    if ver is None:
        return [Issue("Q004", "block", "rubric_ref.version", f"{rid} has no version, current is v{cur}")]
    if ver < cur:
        return [Issue("Q004", "block", "rubric_ref.version", f"{rid} v{ver} is outdated, current is v{cur}")]
    return []


def rule_feedback_conflict(rec, ctx):
    thr = ctx.cfg["quality"]["feedback_conflict_threshold"]
    groups = {}
    for i in (rec.get("interview_feedback") or {}).get("interviewers", []):
        for skill, r in (i.get("skill_ratings") or {}).items():
            groups.setdefault(("interview_feedback", skill), []).append(r)
    for rv in rec.get("feedback_360") or []:
        for skill, r in (rv.get("ratings") or {}).items():
            groups.setdefault(("feedback_360", skill), []).append(r)
    out = []
    for (src, skill), ratings in groups.items():
        if len(ratings) >= 2 and max(ratings) - min(ratings) >= thr:
            out.append(Issue("Q005", "block", f"{src}.{skill}",
                             f"ratings for {skill} range from {min(ratings)} to {max(ratings)}"))
    return out


def rule_schedule_feed(rec, ctx):
    sch = rec.get("schedule")
    if not sch or not sch.get("entries"):
        return [Issue("Q006", "block", "schedule", "no leave, shift or capacity rows for this employee")]
    age = (ctx.as_of - date.fromisoformat(sch["feed_as_of"])).days
    limit = ctx.cfg["quality"]["schedule_feed_max_age_days"]
    if age > limit:
        return [Issue("Q006", "block", "schedule.feed_as_of", f"schedule feed is {age} days old, limit is {limit}")]
    return []


def rule_contradictions(rec, ctx):
    out = []
    cur, tgt = rec.get("jd_ref") or {}, rec.get("target_jd_ref") or {}
    if rec.get("case_type") == "promotion" and tgt.get("jd_id") and tgt.get("jd_id") == cur.get("jd_id"):
        out.append(Issue("Q008", "block", "target_jd_ref",
                         f"promotion target {tgt['jd_id']} is the same role as the current one"))
    poc = rec.get("poc_brief") or {}
    if poc.get("delivery_start") and poc.get("delivery_end") and poc["delivery_end"] < poc["delivery_start"]:
        out.append(Issue("Q008", "block", "poc_brief.delivery_end", "delivery ends before it starts"))
    yrs = rec.get("experience_years")
    if yrs is not None and not (0 <= yrs <= 45):
        out.append(Issue("Q008", "block", "experience_years", f"experience of {yrs} years is not possible"))
    return out


def rule_pii(rec, ctx):
    if not ctx.pii_findings:
        return []
    by_type = {}
    for f in ctx.pii_findings:
        by_type.setdefault(f["type"], []).append(f["path"])
    return [Issue("Q007", "warn", ", ".join(sorted(set(paths)))[:120],
                  f"{len(paths)} {t} value(s) found in free text and masked")
            for t, paths in sorted(by_type.items())]


ALL_RULES = [rule_jd_version_missing, rule_jd_version_outdated, rule_rubric_version,
             rule_feedback_conflict, rule_schedule_feed, rule_contradictions, rule_pii]
