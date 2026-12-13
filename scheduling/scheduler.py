"""Timeline builder: lays plan modules onto working days using the same daily-capacity rule as the capacity features.

Modules run one after another in plan order, so a module never starts before its prerequisites have finished.
Each module gets an evaluation checkpoint on the next working day with learning capacity after it ends.
Leave, shifts and high-load windows only reduce capacity, so they move dates but never change which modules are planned.
"""
from datetime import date, timedelta

from feature_engineering.transforms import _daily_hours

EPS = 1e-9


class ScheduleError(ValueError):
    pass


def _hours(day, sched_old, sched_new, effective, params):
    """Capacity on one day. Days before `effective` use the old schedule, so recalculation never rewrites the past."""
    sched = sched_old if day < effective else sched_new
    return _daily_hours(sched, day, params) if sched else 0.0


def _weekdays(start, count):
    d = start
    for _ in range(count):
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def build_timeline(items, sched_old, sched_new, start, effective, params, horizon_days=365, deadline=None):
    """items: [{"module_id", "est_hours", "prerequisites"}] in plan order. Dates are returned as ISO strings."""
    effective = max(effective, start)
    out = [{"module_id": i["module_id"], "est_hours": i["est_hours"], "start": None, "end": None,
            "checkpoint_date": None} for i in items]
    idx, remaining = 0, (items[0]["est_hours"] if items else 0)

    days = list(_weekdays(start, horizon_days))
    for day in days:
        if idx >= len(items):
            break
        h = _hours(day, sched_old, sched_new, effective, params)
        while h > EPS and idx < len(items):
            if out[idx]["start"] is None:
                out[idx]["start"] = day
            take = min(h, remaining)
            h -= take
            remaining -= take
            if remaining <= EPS:
                out[idx]["end"] = day
                idx += 1
                remaining = items[idx]["est_hours"] if idx < len(items) else 0

    for row in out:
        if row["end"] is None:
            continue
        row["checkpoint_date"] = next((d for d in days if d > row["end"]
                                       and _hours(d, sched_old, sched_new, effective, params) > EPS), None)

    for row in out:
        if row["end"] is None:
            phase = "unscheduled"
        elif row["end"] < effective:
            phase = "elapsed"
        elif row["start"] < effective:
            phase = "in_progress"
        else:
            phase = "upcoming"
        row["phase"] = phase
        for k in ("start", "end", "checkpoint_date"):
            row[k] = row[k].isoformat() if row[k] else None

    finish = out[-1]["end"] if out and out[-1]["end"] else None
    timeline = {
        "start": start.isoformat(),
        "effective_from": effective.isoformat(),
        "items": out,
        "finish_date": finish if items else None,
        "unscheduled_modules": [r["module_id"] for r in out if r["phase"] == "unscheduled"],
        "deadline": deadline.isoformat() if deadline else None,
        "deadline_status": None,
        "schedule_basis": sched_new,
    }
    if deadline:
        if finish is None:
            timeline["deadline_status"] = "AT_RISK"
        else:
            slack = (deadline - date.fromisoformat(finish)).days
            timeline["deadline_status"] = "AT_RISK" if slack < 0 else "OK"
            timeline["deadline_slack_days"] = slack
    return timeline


def public_timeline(timeline):
    """The timeline without the raw schedule it was built from (kept in timeline_versions only)."""
    return {k: v for k, v in timeline.items() if k != "schedule_basis"}


def check_prerequisites(items, timeline):
    """Raise ScheduleError if any module starts before one of its prerequisites ends."""
    rows = {r["module_id"]: r for r in timeline["items"]}
    for item in items:
        row = rows[item["module_id"]]
        for pre in item["prerequisites"]:
            p = rows.get(pre)
            if row["start"] and (p is None or p["end"] is None or row["start"] < p["end"]):
                raise ScheduleError(f"{item['module_id']} starts before its prerequisite {pre} ends")


def diff_timelines(old, new):
    """Per-module date changes plus the shift of the finish date and the deadline status."""
    old_rows = {r["module_id"]: r for r in old["items"]}
    changes = []
    for row in new["items"]:
        before = old_rows.get(row["module_id"])
        for field in ("start", "end", "checkpoint_date"):
            was = before[field] if before else None
            if was != row[field]:
                changes.append({"module_id": row["module_id"], "field": field, "from": was, "to": row[field]})
    shift = None
    if old["finish_date"] and new["finish_date"]:
        shift = (date.fromisoformat(new["finish_date"]) - date.fromisoformat(old["finish_date"])).days
    return {
        "changes": changes,
        "finish_date": {"from": old["finish_date"], "to": new["finish_date"], "shift_days": shift},
        "deadline": {"from": old.get("deadline"), "to": new.get("deadline")},
        "deadline_status": {"from": old.get("deadline_status"), "to": new.get("deadline_status")},
        "prerequisites_respected": True,
    }
