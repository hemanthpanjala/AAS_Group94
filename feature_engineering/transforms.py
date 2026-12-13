
"""Feature logic shared by the batch run, the on-demand path and the schedule-event path.

Every feature value comes out of build_feature_vector. There is no second implementation, which is 
what keeps training (offline) and serving (online) values identical.

Order of work inside build_feature_vector:
1. Keep only the source fields the registry allows (blocks outcomes and
   decision inputs).
2. Drop everything dated after the decision date (point-in-time filter).
3. Compute the features from what is left.
"""

import copy
import heapq
from datetime import date, timedelta

from storage.loaders import rating_means

IDENTITY_KEYS = ("employee_id", "case_type")


class FeatureError(ValueError):
    pass

def _norm(s):
    return str(s).strip().casefold()

def _day(s):
    return date.fromisoformat(s)

def _r(x):
    return None if x is None else round(float(x), 4)

def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None

class CatalogueView:
    """The slice of the catalogue the features need: every JD version and the module graph."""

    def __init__(self, jds, modules):
        self.jds = {(j["jd_id"], j["version"]): j for j in jds}
        self.modules = {m["module_id"]: m  for m in modules}

    @classmethod
    def from_catalogue(cls, catalogue):
        return cls(catalogue.jds.values(), catalogue.modules.values())

    @classmethod
    def from_snapshot(cls, snapshot):
        return cls(snapshot["jds"], snapshot["modules"])

    def jd(self, ref):
        if not ref:
            return None
        return self.jds.get((ref["jd_id"], ref["version"]))

def restrict_to_sources(record, registry):
    """Keep identity plus the allow-listed source fields.  Returns (record, blocked forbidden field names)."""
    allowed = registry.allowed_roots()
    kept = {k: v for k, v in record.items() if k in allowed or k in IDENTITY_KEYS}
    blocked = sorted(k for k in record if k in registry.forbidden_sources)
    return kept, blocked


def point_in_time(record, as_of):
    """Drop anything dated after the decision date. Undated evidence that needs a date is dropped."""
    rec = copy.deepcopy(record)
    dropped = {}

    def count(key, n=1):
        if n:
            dropped[key] = dropped.get(key, 0) + n

    iv = rec.get("interview_feedback")
    if iv is not None:
        try:
            ok = _day(iv["interview_date"]) <= as_of
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            rec["interview_feedback"] = None
            count("interview_feedback")

    def year_ok(item, last_year):
        y = item.get("year")
        return isinstance(y, int) and y <= last_year

    if rec.get("appraisals") is not None:
        kept = [a for a in rec["appraisals"] if year_ok(a, as_of.year - 1)]
        count("appraisals", len(rec["appraisals"]) - len(kept))
        rec["appraisals"] = kept

    if rec.get("delivery_history") is not None:
        kept = [ d for d in rec["delivery_history"] if year_ok(d, as_of.year)]
        count("delivery_history",len(rec["delivery_history"]) - len(kept))
        rec["delivery_history"] = kept

    if rec.get("week1_notes") is not None:
        kept = []
        for n in rec["week1_notes"]:
            try:
                if _day(n["note_date"]) <= as_of:
                    kept.append(n)
            except (KeyError, TypeError, ValueError):
                pass

        count("week1_notes", len(rec["week1_notes"]) - len(kept))
        rec["week1_notes"] = kept

    sched = rec.get("schedule")

    if sched is not None:
        try:
            ok = _day(sched["feed_as_of"]) <= as_of
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            rec["schedule"] = None
            count("schedule")
    return rec, dropped

def _required_skills(rec, cat):
    ref = ( rec.get("target_jd_ref") if rec["case_type"] == "promotion" and rec.get("target_jd_ref") else rec.get("jd_ref"))
    jd = cat.jd(ref)
    if ref and jd is None:
        raise FeatureError( f"JD (ref {ref['jd_id']} v{ref['version']}) is not in the catalogue")
    return list(jd["required_skills"]) if jd else None


def _learning_need(rec, req, have, rm, p):
    if rec["case_type"] == "poc":
        need = list((rec.get("poc_brief") or {}).get("not_in_current_skills") or [])
    else:
        need = []
        for s in req or []:
            k = _norm(s)
            r = rm.get(k)
            if k in have:
                if r is not None and r <= p["weak_rating_max"]:
                    need.append(s)
            elif r is None or r < p["demonstrated_rating_min"]:
                need.append(s)
        if rec["case_type"] == "new_hire":
            for n in rec.get("week1_notes") or []:
                need.extend(
                    t for t in n.get("tools_not_in_jd") or ()
                    if _norm(t) not in have
                )
    unique = {}
    for s in need:
        unique.setdefault(_norm(s), s)
    return [unique[k] for k in sorted(unique)]


def plan_modules(need, have, modules):
    """Pick one entry-level module per needed skill, add unmet prerequisites, and order them. Returns (module IDs in order, hours, uncovered count)."""
    need_keys = {_norm(s) for s in need}
    by_skill = {}

    for m in modules.values():
        for s in m["skills"]:
            by_skill.setdefault(_norm(s), []).append(m)

    def satisfied(m):
        return all( _norm(s) in have and _norm(s) not in need_keys  for s in m["skills"])

    def closure(mid, acc):
        if mid in acc:
            return
        acc.add(mid)
        for pre in modules[mid]["prerequisites"]:
            if pre in modules and not satisfied(modules[pre]):
                closure(pre, acc)

    def cost(m):
        acc = set()
        closure(m["module_id"], acc)

        return sum(modules[x]["est_hours"] for x in acc), m["module_id"]
        

    chosen = set()
    uncovered = 0

    for s in need:
        cands = by_skill.get(_norm(s))
        if not cands:
            uncovered += 1
            continue
        chosen.add(min(cands, key=cost)["module_id"])
    full = set()
    for mid in chosen:
        closure(mid, full)

    indegree = {m: sum(1 for pre in modules[m]["prerequisites"]
            if pre in full) for m in full}

    ready = [m for m, degree in indegree.items() if degree == 0]
    heapq.heapify(ready)

    order = []

    while ready:
        m = heapq.heappop(ready)
        order.append(m)

        for other in full:
            if m in modules[other]["prerequisites"]:
                indegree[other] -= 1
                if indegree[other] == 0:
                    heapq.heappush(ready, other)

    hours = sum(modules[m]["est_hours"] for m in order)
    return order, hours, uncovered


def _weekdays(start, end):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def _covers(item, day):
    return _day(item["start"]) <= day <= _day(item["end"])


def _base_weekly_hours(sched, day):
    rows = [e["weekly_hours_available"] for e in sched["entries"] if e["entry_type"] == "capacity" and _covers(e, day)]
    return rows[-1] if rows else None


def _is_high_load(sched, day, p):
    return any(c["type"] in p["high_load_event_types"] and _covers(c, day) for c in sched.get("calendar") or ())


def _daily_hours(sched, day, p):
    overrides = [e["weekly_hours_available"] for e in sched["entries"] if e["entry_type"] != "capacity" and _covers(e, day)]
    rate = min(overrides) if overrides else (_base_weekly_hours(sched, day) or 0 ) 
    hours = rate/5

    return  hours * p["high_load_retained_fraction"] if _is_high_load(sched, day, p) else hours


def _schedule_features(sched, as_of, p, required_hours, poc_end):
    keys = (
        "weekly_learning_hours",
        "effective_capacity_hours_4w",
        "capacity_shortfall_hours_4w",
        "high_load_window_count",
        "high_load_days_4w",
        "next_high_load_in_days",
        "leave_days_4w",
        "shift_days_4w",
        "poc_capacity_hours_to_delivery",
    )

    if sched is None:
        return {k: None for k in keys}
    last = as_of + timedelta(days=p["horizon_days"] - 1)
    days = list(_weekdays(as_of, last))
    calendar = sched.get("calendar") or []
    high = [c for c in calendar if c["type"] in p["high_load_event_types"]]
    capacity = sum(_daily_hours(sched, d, p) for d in days)
    upcoming = [max(0, (_day(c["start"]) - as_of).days) for c in high if _day(c["end"]) >= as_of]

    out = {
        "weekly_learning_hours": _base_weekly_hours(sched, as_of),
        "effective_capacity_hours_4w": _r(capacity),
        "capacity_shortfall_hours_4w": _r( max(0.0, required_hours - capacity)),
        "high_load_window_count": sum(1 for c in high if _day(c["start"]) <= last and _day(c["end"]) >= as_of),
        "high_load_days_4w": sum(1 for d in days if _is_high_load(sched, d, p)),
        "next_high_load_in_days": min(upcoming) if upcoming else None,
        "leave_days_4w": sum(1 for d in days if any( e["entry_type"] == "leave" and _covers(e, d) for e in sched["entries"])),
        "shift_days_4w": sum(1 for d in days if any("shift" in e["entry_type"] and _covers(e, d) for e in sched["entries"])),
        "poc_capacity_hours_to_delivery": None,}

    if poc_end:
        out["poc_capacity_hours_to_delivery"] = _r(sum(_daily_hours(sched, d, p) for d in _weekdays(as_of, poc_end)))
    return out

def _new_hire_features(rec, req, rm, p):
    out = {}
    iv = rec.get("interview_feedback")

    if iv:
        ratings = [
            v
            for i in iv.get("interviewers", [])
            for v in (i.get("skill_ratings") or {}).values()
        ]

        mean = _mean(ratings)

        out["interview_strength"] = (
            _r((mean - 1) / 4) if mean is not None else None
        )

        notes = [
            _norm(n)
            for i in iv.get("interviewers", [])
            for n in i.get("improvements") or []
        ]

        rated = [
            s for s in req or []
            if _norm(s) in rm
        ]

        weak = [
            s for s in rated
            if rm[_norm(s)] <= p["weak_rating_max"]
        ]

        weak_ratio = len(weak) / len(rated) if rated else 0.0
        note_score = min(
            1.0,
            len(notes) / p["improvement_notes_cap"]
        )

        out["improvement_severity"] = _r(
            p["severity_weight_weak_skills"] * weak_ratio
            + p["severity_weight_notes"] * note_score
        )

    notes = rec.get("week1_notes") or []

    if notes:
        unsaid = [
            n for n in notes
            if n.get("delta_type") in p["unsaid_note_types"]
        ]

        out["week1_unsaid_delta"] = _r(
            len(unsaid) / len(notes)
        )

        out["week1_unsaid_tools"] = sorted({
            t
            for n in notes
            for t in n.get("tools_not_in_jd") or []
        })

    return out


def _slope(points):
    n = len(points)

    if n < 2:
        return None

    x_bar = sum(x for x, _ in points) / n
    y_bar = sum(y for _, y in points) / n

    var = sum((x - x_bar) ** 2 for x, _ in points)

    if var == 0:
        return None

    return (
        sum(
            (x - x_bar) * (y - y_bar)
            for x, y in points
        ) / var
    )


def _promotion_features(rec, req, have, rm, p):
    out = {}

    appr = rec.get("appraisals") or []

    level = (
        (_mean(a["rating"] for a in appr) - 1) / 4
        if appr else None
    )

    out["appraisal_level"] = _r(level)

    if len(appr) >= 2:
        s = _slope([
            (a["year"], a["rating"])
            for a in appr
        ])

        out["appraisal_trend"] = _r(s / 4) if s is not None else None

    ratings360 = [
        v
        for r in rec.get("feedback_360") or []
        for v in (r.get("ratings") or {}).values()
    ]

    fb = (
        (_mean(ratings360) - 1) / 4
        if ratings360 else None
    )

    out["feedback360_strength"] = _r(fb)

    history = rec.get("delivery_history") or []

    if history:
        late = [
            h for h in history
            if any(
                w in str(h.get("outcome", "")).casefold()
                for w in p["late_outcome_words"]
            )
        ]

        out["delivery_on_time_rate"] = _r(
            1 - len(late) / len(history)
        )

    parts = []

    if req:
        evidence = []

        for s in req:
            k = _norm(s)
            r = rm.get(k)

            if k in have and not (
                r is not None and r <= p["weak_rating_max"]
            ):
                evidence.append(1.0)
            else:
                evidence.append(
                    (r - 1) / 4 if r is not None else 0.0
                )

        parts.append((
            p["readiness_weight_skills"],
            _mean(evidence),
        ))

    if level is not None:
        parts.append((
            p["readiness_weight_appraisal"],
            level,
        ))

    if fb is not None:
        parts.append((
            p["readiness_weight_feedback360"],
            fb,
        ))

    if parts:
        out["promotion_readiness_gap"] = _r(
             1 - sum(w * v for w, v in parts)
            / sum(w for w, _ in parts)
        )

    return out


def _poc_features(rec, as_of, hours, weekly, p):
    brief = rec.get("poc_brief")

    if not brief:
        return {}, None

    end = _day(brief["delivery_end"])
    days = max(0, (end - as_of).days)

    required = brief.get("required_skills") or ()

    out = {
        "stack_delta": (
            len(brief.get("not_in_current_skills") or []) / len(required)
            if required else None
        ),
        "poc_days_to_delivery": days,
    }

    if hours == 0:
        out["ramp_up_urgency"] = 0.0
    elif weekly is None or weekly == 0 or days == 0:
        out["ramp_up_urgency"] = p["ramp_up_cap"]
    else:
        out["ramp_up_urgency"] = _r(
            min(
                p["ramp_up_cap"],
                hours / (days / 7 * weekly),
            )
        )

    return out, end

def _compute(rec, cat, as_of, p):
    case = rec["case_type"]

    have = {
        _norm(s)
        for s in rec.get("skills_current") or ()
    }

    rm = {
        _norm(s): v
        for s, v in rating_means(rec).items()
    }

    req = _required_skills(rec, cat)

    values = {}

    if req is not None:
        values["jd_skill_match"] = (
            _r(len([s for s in req if _norm(s) in have]) / len(req))
            if req else None
        )

        values["skill_gap_count"] = len([
            s for s in req
            if _norm(s) not in have
        ])

    need = _learning_need(rec, req, have, rm, p)

    order, hours, uncovered = plan_modules(
        need,
        have,
        cat.modules,
    )

    values.update({
        "learning_need_skills": need,
        "uncovered_need_skills_count": uncovered,
        "required_learning_hours": _r(hours),
        "module_prereq_order": order,
    })

    sched = rec.get("schedule")
    weekly = (
        _base_weekly_hours(sched, as_of)
        if sched else None
    )

    poc_end = None

    if case == "new_hire":
        values.update(_new_hire_features(rec, req, rm, p))

    elif case == "promotion":
        values.update(
            _promotion_features(rec, req, have, rm, p)
        )

    else:
        poc_values, poc_end = _poc_features(
            rec, as_of, hours, weekly, p
        )
        values.update(poc_values)

    values.update(
        _schedule_features(
            sched,
            as_of,
            p,
            hours,
            poc_end,
        )
    )

    return values


def build_feature_vector(record, catalogue, as_of, registry):
    """Return (vector, dropped).

    The vector has every registry feature, null where it does not apply.
    """
    safe, blocked = restrict_to_sources(record, registry)
    safe, dropped = point_in_time(safe, as_of)

    if blocked:
        dropped["forbidden_fields_blocked"] = blocked

    if safe.get("case_type") not in ("new_hire", "promotion", "poc"):
        raise FeatureError(
            f"unknown case_type {safe.get('case_type')!r}"
        )

    values = _compute(
        safe,
        catalogue,
        as_of,
        registry.params,
    )

    unknown = set(values) - set(registry.names())

    if unknown:
        raise FeatureError(
            "transforms produced features missing from the registry: "
            f"{sorted(unknown)}"
        )

    vector = {}

    for f in registry.features:
        applies = safe["case_type"] in f["applies_to"]
        vector[f["name"]] = (
            values.get(f["name"]) if applies else None
        )

    return vector, dropped
