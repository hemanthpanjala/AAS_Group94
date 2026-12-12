"""Role based access (config/rbac.yaml). "summary" sections drop comments, names and
calendar titles. Every request is audited without the data."""
SECTION_FIELDS = {
    "profile_basics": ["record_id", "employee_id", "case_type", "manager_id", "display_name",
                       "experience_years", "jd_ref", "target_jd_ref", "rubric_ref"],
    "skills_current": ["skills_current"],
    "interview_feedback": ["interview_feedback"],
    "feedback_360": ["feedback_360"],
    "committee_inputs": ["committee_inputs"],
    "appraisals": ["appraisals"],
    "delivery_history": ["delivery_history"],
    "week1_notes": ["week1_notes"],
    "poc_brief": ["poc_brief"],
    "schedule": ["schedule"],
}


def _sum_interview(d):
    return {"interviewers": [{"interviewer": f"interviewer_{i}", "skill_ratings": x.get("skill_ratings")}
                             for i, x in enumerate(d.get("interviewers", []), 1)]}


def _sum_360(rows):
    sums = {}
    for r in rows:
        for skill, v in (r.get("ratings") or {}).items():
            sums.setdefault(skill, []).append(v)
    return {"reviewers": len(rows), "average_ratings": {s: round(sum(v) / len(v), 1) for s, v in sums.items()}}


def _sum_committee(d):
    return {"recommendation": d.get("recommendation")}


def _sum_appraisals(rows):
    return [{"year": r.get("year"), "rating": r.get("rating")} for r in rows]


def _sum_schedule(d):
    return {"feed_as_of": d.get("feed_as_of"),
            "available_windows": [{"start": e["start"], "end": e["end"],
                                   "weekly_hours_available": e["weekly_hours_available"]} for e in d.get("entries", [])],
            "busy_windows": [{"start": c["start"], "end": c["end"]} for c in d.get("calendar", [])]}


SUMMARISERS = {
    "interview_feedback": _sum_interview,
    "feedback_360": _sum_360,
    "committee_inputs": _sum_committee,
    "appraisals": _sum_appraisals,
    "schedule": _sum_schedule,
}


def _summarise(section, data):
    if section == "profile_basics":        # ids only, no name or manager
        return {k: data[k] for k in ("employee_id", "case_type") if k in data}
    fn = SUMMARISERS.get(section)
    return fn(data[section]) if fn else data     # other sections hold one field named after them


class AccessController:
    def __init__(self, policy, audit=None):
        self.policy = policy
        self.audit = audit

    def _in_scope(self, role, requester_id, record):
        scope = (self.policy["roles"].get(role) or {}).get("scope")
        if scope == "all":
            return True
        if scope == "own":
            return requester_id is not None and requester_id == record.get("employee_id")
        if scope == "direct_reports":
            return requester_id is not None and requester_id == record.get("manager_id")
        return False                       # unknown role: no access

    def view(self, record, role, requester_id=None, purpose="plan_review"):
        sections = list(SECTION_FIELDS)
        if not self._in_scope(role, requester_id, record):
            self._log(record, role, requester_id, purpose, [], sections)
            return {"record_id": record.get("record_id"), "role": role, "allowed": False,
                    "sections": {}, "denied": sections, "summarised": []}

        out, denied, summarised = {}, [], []
        for sec, fields in SECTION_FIELDS.items():
            level = self.policy["sections"][sec].get(role, "none")
            if level == "none":
                denied.append(sec)
                continue
            data = {f: record[f] for f in fields if record.get(f) is not None}
            if not data:
                continue
            if level == "summary":
                summarised.append(sec)
                out[sec] = _summarise(sec, data)
            else:
                out[sec] = data
        self._log(record, role, requester_id, purpose, list(out), denied)
        return {"record_id": record.get("record_id"), "role": role, "allowed": True,
                "sections": out, "denied": denied, "summarised": summarised}

    def _log(self, record, role, requester_id, purpose, granted, denied):
        if self.audit:
            self.audit.log("access", "record_viewed", status="ok" if granted else "denied",
                           role=role, requester_id=requester_id, record_id=record.get("record_id"),
                           purpose=purpose, granted=granted, denied=denied)
