"""Event-driven schedule recalculation.

A work-schedule change (release crunch, reduced weekly hours, leave, shift, PoC deadline shift) arrives as an event.
handle_event applies it on top of the schedule the latest timeline was built from, refreshes the capacity features
through the shared feature code, re-dates the modules that have not finished, checks that no prerequisite is broken,
and stores a new timeline version with the diff. The set of modules is never changed by a schedule event.

    python -m scheduling.events --employee E1001 --event demo/events/e1001_release_crunch.json
"""
import argparse
import copy
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

from common.audit import AuditLog
from common.config import ROOT, load_config
from common.jsonl import read_json
from feature_engineering.registry import load_registry
from feature_engineering.store import FeatureStore
from feature_engineering.transforms import CatalogueView, build_feature_vector
from learning_plan.store import PlanStore
from scheduling.scheduler import (build_timeline, check_prerequisites, diff_timelines, public_timeline)
from scheduling.stage import plan_items
from storage.silver import SilverStore

EVENT_TYPES = ("calendar_add", "capacity_change", "leave_add", "shift_add", "poc_deadline_shift")
REQUIRED = {
    "calendar_add": ("event_type", "title", "start", "end"),
    "capacity_change": ("start", "end", "weekly_hours_available"),
    "leave_add": ("start", "end"),
    "shift_add": ("start", "end", "weekly_hours_available"),
    "poc_deadline_shift": ("new_delivery_end",),
}


class EventError(ValueError):
    pass


def _date(event, key):
    try:
        return date.fromisoformat(str(event[key]))
    except (KeyError, ValueError):
        raise EventError(f"event field {key!r} must be an ISO date") from None


def validate_event(event, allowed_sources):
    for key in ("event_id", "type", "effective_date", "source"):
        if not event.get(key):
            raise EventError(f"event is missing {key!r}")
    if event["type"] not in EVENT_TYPES:
        raise EventError(f"unknown event type {event['type']!r}")
    if event["source"] not in allowed_sources:
        raise EventError(f"source {event['source']!r} is not an authorised schedule source")
    for key in REQUIRED[event["type"]]:
        if event.get(key) in (None, ""):
            raise EventError(f"{event['type']} event is missing {key!r}")
    _date(event, "effective_date")
    for key in ("start", "end", "new_delivery_end"):
        if key in event:
            _date(event, key)
    if "start" in event and _date(event, "end") < _date(event, "start"):
        raise EventError("event end is before its start")
    hours = event.get("weekly_hours_available")
    if hours is not None and (not isinstance(hours, (int, float)) or hours < 0):
        raise EventError("weekly_hours_available must be a number of hours, zero or more")


def apply_event(record, event):
    """Return a copy of the record with the event applied to its schedule (and PoC brief for a deadline shift)."""
    rec = copy.deepcopy(record)
    sched = rec.get("schedule") or {"entries": [], "calendar": []}
    kind = event["type"]
    if kind == "calendar_add":
        sched["calendar"].append({"type": event["event_type"], "title": event["title"],
                                  "start": event["start"], "end": event["end"]})
    elif kind == "capacity_change":
        sched["entries"].append({"entry_type": "capacity", "start": event["start"], "end": event["end"],
                                 "weekly_hours_available": float(event["weekly_hours_available"])})
    elif kind == "leave_add":
        sched["entries"].append({"entry_type": "leave", "start": event["start"], "end": event["end"],
                                 "weekly_hours_available": 0.0})
    elif kind == "shift_add":
        sched["entries"].append({"entry_type": "shift", "start": event["start"], "end": event["end"],
                                 "weekly_hours_available": float(event["weekly_hours_available"])})
    else:
        brief = rec.get("poc_brief")
        if not brief:
            raise EventError("poc_deadline_shift needs an employee with a PoC brief")
        old_end = brief["delivery_end"]
        brief["delivery_end"] = event["new_delivery_end"]
        for c in sched["calendar"]:
            if c["type"] == "poc_milestone" and c["start"] == old_end:
                c["start"] = c["end"] = event["new_delivery_end"]
    sched["feed_as_of"] = event["effective_date"]
    rec["schedule"] = sched
    return rec


def _changed_features(before, after):
    keys = sorted(set(before or {}) | set(after))
    return {k: {"from": (before or {}).get(k), "to": after.get(k)}
            for k in keys if (before or {}).get(k) != after.get(k)}


def handle_event(lake, employee_id, event, audit, run_id=None, cfg=None):
    """Apply one schedule event. Returns {"duplicate", "timeline_version", "diff", "elapsed_ms"}."""
    t0 = time.perf_counter()
    cfg = cfg or load_config()
    planning = cfg.get("planning", {})
    run_id = run_id or f"evt-{event.get('event_id', 'unknown')}"
    lake = Path(lake)
    store = PlanStore(lake / "oltp")
    try:
        audit.log("scheduling", "schedule_event_received", employee_id=employee_id,
                  event_id=event.get("event_id"), event_type=event.get("type"), source=event.get("source"))
        try:
            validate_event(event, planning.get("authorised_event_sources", []))
            plan = store.get_plan(employee_id)
            if plan is None:
                raise EventError(f"no plan exists for {employee_id}")
        except EventError as e:
            audit.log("scheduling", "schedule_event_rejected", status="error", employee_id=employee_id,
                      event_id=event.get("event_id"), reason=str(e))
            raise

        history = store.timeline_history(plan["plan_id"])
        for h in history:
            if h["trigger"].get("event_id") == event["event_id"]:
                audit.log("scheduling", "schedule_event_duplicate", status="warn", employee_id=employee_id,
                          event_id=event["event_id"], timeline_version=h["version"])
                return {"duplicate": True, "timeline_version": h["version"], "diff": h["diff"], "elapsed_ms": 0}
        latest = history[-1]
        previous = latest["timeline"]

        base = SilverStore(lake / "silver").latest(employee_id)
        base["schedule"] = previous["schedule_basis"]
        if previous.get("deadline") and base.get("poc_brief"):
            base["poc_brief"]["delivery_end"] = previous["deadline"]
        new = apply_event(base, event)
        effective = _date(event, "effective_date")

        registry = load_registry()
        catalogue = CatalogueView.from_snapshot(read_json(lake / "silver" / "catalogue.json"))
        vector, _ = build_feature_vector(new, catalogue, effective, registry)

        items = plan_items(plan)
        deadline = new.get("poc_brief") and date.fromisoformat(new["poc_brief"]["delivery_end"])
        timeline = build_timeline(items, base["schedule"], new["schedule"], date.fromisoformat(previous["start"]),
                                  effective, registry.params, planning.get("max_horizon_days", 365), deadline or None)
        check_prerequisites(items, timeline)

        features = FeatureStore(lake / "features")
        online = features.get_online(employee_id)
        diff = diff_timelines(previous, timeline)
        diff["capacity_features"] = _changed_features((online or {}).get("features"), vector)

        features.write(run_id, effective, employee_id, vector, registry.versions())
        features.record_registry(run_id, registry)
        trigger = {"type": event["type"], "event_id": event["event_id"], "source": event["source"],
                   "effective_date": event["effective_date"],
                   "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "details": {k: v for k, v in event.items()
                               if k not in ("event_id", "type", "source", "effective_date")}}
        version = store.add_timeline(plan["plan_id"], {"timeline": timeline, "diff": diff, "trigger": trigger})
        plan["timeline_version"] = version
        plan["timeline"] = public_timeline(timeline)
        plan["warnings"] = [w for w in plan["warnings"] if "PoC delivery date" not in w]
        if timeline["deadline_status"] == "AT_RISK":
            plan["warnings"].append("plan does not finish before the PoC delivery date")
        store.save_plan(plan)

        elapsed = round((time.perf_counter() - t0) * 1000, 1)
        audit.log("scheduling", "timeline_recalculated", employee_id=employee_id, plan_id=plan["plan_id"],
                  event_id=event["event_id"], timeline_version=version, changed_dates=len(diff["changes"]),
                  finish_shift_days=diff["finish_date"]["shift_days"], deadline_status=timeline["deadline_status"],
                  elapsed_ms=elapsed)
        return {"duplicate": False, "timeline_version": version, "diff": diff, "elapsed_ms": elapsed}
    finally:
        store.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Apply one schedule-change event to an employee's timeline.")
    ap.add_argument("--employee", required=True)
    ap.add_argument("--event", required=True, help="path to the event JSON file")
    ap.add_argument("--lake", default=None, help="data lake folder (default: from config)")
    args = ap.parse_args(argv)

    cfg = load_config()
    lake = Path(args.lake) if args.lake else ROOT / cfg["paths"]["lake"]
    event = json.loads(Path(args.event).read_text(encoding="utf-8"))
    audit = AuditLog(ROOT / cfg["paths"]["logs"] / "pipeline_audit.jsonl", f"evt-{event.get('event_id', 'unknown')}")
    try:
        result = handle_event(lake, args.employee, event, audit, cfg=cfg)
    except EventError as e:
        print(f"Event rejected: {e}")
        return 1
    d = result["diff"]
    print(f"{args.employee}: timeline v{result['timeline_version']} in {result['elapsed_ms']} ms"
          f"{' (duplicate event, nothing changed)' if result['duplicate'] else ''}")
    print(f"Finish date: {d['finish_date']['from']} -> {d['finish_date']['to']} ({d['finish_date']['shift_days']} days)")
    for c in d["changes"]:
        print(f"  {c['module_id']:<18}{c['field']:<16}{c['from']} -> {c['to']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
