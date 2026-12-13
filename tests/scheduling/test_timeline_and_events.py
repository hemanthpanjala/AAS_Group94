"""Timeline building and event-driven recalculation."""
import json
import shutil
from datetime import date

import pytest

from common.audit import AuditLog
from conftest import ROOT, audit_events
from feature_engineering.registry import load_registry
from learning_plan.store import PlanStore
from scheduling.events import EventError, handle_event
from scheduling.scheduler import build_timeline, check_prerequisites, ScheduleError

PARAMS = load_registry().params
ITEMS = [{"module_id": "A", "est_hours": 6, "prerequisites": []},
         {"module_id": "B", "est_hours": 6, "prerequisites": ["A"]}]


def sched(hours=6.0, leave=None):
    entries = [{"entry_type": "capacity", "start": "2026-12-01", "end": "2027-06-30", "weekly_hours_available": hours}]
    if leave:
        entries.append({"entry_type": "leave", "start": leave[0], "end": leave[1], "weekly_hours_available": 0.0})
    return {"feed_as_of": "2026-12-01", "entries": entries, "calendar": []}


def timeline(s, **kw):
    start = date(2026, 12, 7)
    return build_timeline(ITEMS, s, s, start, start, PARAMS, **kw)


def event(**kw):
    base = {"event_id": "EVT-T1", "type": "capacity_change", "source": "HRMS", "effective_date": "2026-12-14",
            "start": "2026-12-14", "end": "2027-01-31", "weekly_hours_available": 1.5}
    return {**base, **kw}


@pytest.fixture()
def lake(pipeline, tmp_path):
    dest = tmp_path / "lake"
    shutil.copytree(pipeline["lake"], dest)
    return dest


@pytest.fixture()
def audit(tmp_path):
    return AuditLog(tmp_path / "audit.jsonl", "t")


def history(lake, emp):
    store = PlanStore(lake / "oltp")
    try:
        return store.timeline_history(f"PLAN-{emp}")
    finally:
        store.close()


def test_modules_follow_each_other_and_checkpoint_comes_after_the_module_ends():
    t = timeline(sched())
    a, b = t["items"]
    assert a["start"] == "2026-12-07" and a["end"] == "2026-12-11"
    assert b["start"] >= a["end"] and a["checkpoint_date"] > a["end"]
    check_prerequisites(ITEMS, t)


def test_lower_capacity_pushes_dates_out_and_leave_days_hold_no_learning():
    assert timeline(sched(1.5))["finish_date"] > timeline(sched())["finish_date"]
    t = timeline(sched(leave=("2026-12-08", "2026-12-09")))
    assert t["items"][0]["end"] > "2026-12-09"


def test_a_plan_that_does_not_fit_is_flagged_not_dropped():
    t = timeline(sched(0.1), horizon_days=30)
    assert t["unscheduled_modules"] == ["A", "B"] and t["finish_date"] is None


def test_broken_prerequisite_order_is_detected():
    t = timeline(sched())
    t["items"][1]["start"] = "2026-12-01"
    with pytest.raises(ScheduleError):
        check_prerequisites(ITEMS, t)


def test_pipeline_leaves_version_1_timeline_for_each_case_and_flags_poc_risk(lake):
    for emp in ("E1001", "E1002", "E1003"):
        h = history(lake, emp)
        assert [x["version"] for x in h] == [1] and h[0]["trigger"]["type"] == "initial_plan"
    assert history(lake, "E1003")[0]["timeline"]["deadline_status"] == "AT_RISK"


def test_capacity_drop_creates_a_new_version_with_a_diff_and_keeps_prerequisites(lake, audit):
    before = history(lake, "E1002")[0]["timeline"]
    res = handle_event(lake, "E1002", event(), audit)
    h = history(lake, "E1002")
    assert res["timeline_version"] == 2 and len(h) == 2
    assert res["diff"]["finish_date"]["shift_days"] > 0 and res["diff"]["changes"]
    assert res["diff"]["prerequisites_respected"] is True
    assert h[0]["timeline"] == before           # the earlier version is kept for rollback
    assert res["elapsed_ms"] < 5000             # CONOPS target: timeline updated within 5 seconds
    assert res["diff"]["capacity_features"]["effective_capacity_hours_4w"]["to"] < \
        res["diff"]["capacity_features"]["effective_capacity_hours_4w"]["from"]


def test_schedule_events_never_change_which_modules_are_planned(lake, audit):
    store = PlanStore(lake / "oltp")
    before = [m["module_id"] for m in store.get_plan("E1001")["modules"]]
    handle_event(lake, "E1001", event(event_id="EVT-L", type="leave_add", start="2026-12-14", end="2027-01-08"), audit)
    plan = store.get_plan("E1001")
    store.close()
    assert [m["module_id"] for m in plan["modules"]] == before
    assert plan["status"] == "DRAFT" and plan["timeline_version"] == 2


def test_leave_changes_dates_but_not_fitment_features(lake, audit):
    res = handle_event(lake, "E1001", event(event_id="EVT-L2", type="leave_add", start="2026-12-14", end="2027-01-08"), audit)
    changed = set(res["diff"]["capacity_features"])
    fit = {n for n in changed if n in {"jd_skill_match", "skill_gap_count", "interview_strength",
                                       "improvement_severity", "week1_unsaid_delta", "module_prereq_order",
                                       "learning_need_skills"}}
    assert not fit and changed


def test_days_before_the_event_are_not_rewritten(lake, audit):
    before = history(lake, "E1001")[0]["timeline"]["items"][0]
    handle_event(lake, "E1001", event(event_id="EVT-LATE", effective_date="2026-12-30", start="2026-12-30",
                                      end="2027-01-29"), audit)
    after = history(lake, "E1001")[1]["timeline"]["items"][0]
    assert after["phase"] == "elapsed" and (after["start"], after["end"]) == (before["start"], before["end"])


def test_events_stack_on_each_other(lake, audit):
    handle_event(lake, "E1002", event(event_id="EVT-A"), audit)
    one = history(lake, "E1002")[1]["timeline"]["finish_date"]
    handle_event(lake, "E1002", event(event_id="EVT-B", type="leave_add", start="2026-12-21", end="2026-12-31"), audit)
    two = history(lake, "E1002")[2]["timeline"]["finish_date"]
    assert two > one


def test_poc_deadline_shift_updates_deadline_status(lake, audit):
    res = handle_event(lake, "E1003", {"event_id": "EVT-P", "type": "poc_deadline_shift", "source": "poc_manager",
                                       "effective_date": "2026-12-15", "new_delivery_end": "2027-02-26"}, audit)
    assert res["diff"]["deadline_status"] == {"from": "AT_RISK", "to": "OK"}


def test_same_event_twice_is_applied_once(lake, audit):
    handle_event(lake, "E1002", event(), audit)
    again = handle_event(lake, "E1002", event(), audit)
    assert again["duplicate"] is True and len(history(lake, "E1002")) == 2


@pytest.mark.parametrize("emp, bad, why", [
    ("E1002", {"source": "unknown_system"}, "authorised"),
    ("E1002", {"type": "teleport"}, "unknown event type"),
    ("E1002", {"end": "2026-01-01"}, "before its start"),
    ("E1002", {"weekly_hours_available": -2}, "zero or more"),
    ("E1004", {}, "no plan"),
])
def test_bad_events_are_rejected_audited_and_change_nothing(lake, audit, emp, bad, why):
    with pytest.raises(EventError, match=why):
        handle_event(lake, emp, event(**bad), audit)
    rejected = [e for e in audit_events(audit.path) if e["event"] == "schedule_event_rejected"]
    assert len(rejected) == 1 and rejected[0]["status"] == "error"
    if emp != "E1004":
        assert len(history(lake, emp)) == 1


def test_recalculation_is_fully_audited_without_personal_data(lake, audit):
    handle_event(lake, "E1002", event(), audit)
    names = [e["event"] for e in audit_events(audit.path)]
    assert names == ["schedule_event_received", "timeline_recalculated"]
    assert "display_name" not in json.dumps(audit_events(audit.path))


def test_demo_event_files_apply_cleanly(lake, audit):
    for emp, name in (("E1001", "e1001_release_crunch"), ("E1002", "e1002_capacity_drop"),
                      ("E1003", "e1003_capacity_drop"), ("E1003", "e1003_deadline_shift")):
        ev = json.loads((ROOT / "demo" / "events" / f"{name}.json").read_text(encoding="utf-8"))
        assert handle_event(lake, emp, ev, audit)["duplicate"] is False
