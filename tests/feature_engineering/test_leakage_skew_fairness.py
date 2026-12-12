"""The three safeguards the assignment asks for: no leakage, no training-serving skew, no leave or shift penalty."""

import copy
import shutil
import sqlite3
from datetime import date

import pytest
import yaml

from feature_engineering.registry import REGISTRY_PATH, RegistryError, load_registry
from feature_engineering.service import FeatureService
from feature_engineering.transforms import CatalogueView, build_feature_vector
from storage.silver import SilverStore

AS_OF = date(2026, 12, 10)

@pytest.fixture(scope="module")
def registry():
    return load_registry()


@pytest.fixture
def view(catalogue):
    return CatalogueView.from_catalogue(catalogue)


@pytest.fixture
def lake(pipeline, tmp_path):
    dest = tmp_path / "lake"
    for part in ("silver", "features"):
        shutil.copytree(pipeline["lake"] / part, dest / part)
    return dest


def _schedule_dependent(registry):
    return {
        f["name"]
        for f in registry.features
        if f["fairness"] == "capacity_only"
    } | {"weekly_learning_hours"}


def test_outcomes_and_future_evidence_do_not_change_any_feature(
    promotion, view, registry
):
    clean, _ = build_feature_vector(promotion, view, AS_OF, registry)

    poisoned = copy.deepcopy(promotion)
    poisoned.update(
        promotion_outcome="PROMOTED",
        post_training_scores={"M-SYSDESIGN": 5},
        poc_outcome="SUCCESS",
        assessment_results=[
            {"module": "M-SYSDESIGN", "score": 5}
        ],
    )
    poisoned["committee_inputs"] = {
        "date": "2026-11-28",
        "recommendation": "Promote",
        "notes": "ready",
    }
    poisoned["appraisals"].append({
        "year": 2026,
        "rating": 1.0,
        "summary": "future",
        "comments": "",
    })
    poisoned["delivery_history"].append({
        "project": "Next",
        "year": 2027,
        "role": "Lead",
        "outcome": "Delivered with delay",
    })
    poisoned["schedule"]["feed_as_of"] = "2027-02-01"

    got, dropped = build_feature_vector(
        poisoned, view, AS_OF, registry
    )

    skip = _schedule_dependent(registry)

    assert {
        k: v for k, v in got.items() if k not in skip
    } == {
        k: v for k, v in clean.items() if k not in skip
    }

    assert dropped["appraisals"] == 1
    assert dropped["delivery_history"] == 1
    assert dropped["schedule"] == 1

    assert {
        "committee_inputs",
        "promotion_outcome",
        "post_training_scores",
        "poc_outcome",
        "assessment_results",
    } <= set(dropped["forbidden_fields_blocked"])


def test_future_interview_and_week1_notes_are_dropped(
    new_hire, view, registry
):
    new_hire["interview_feedback"]["interview_date"] = "2027-03-01"

    for note in new_hire["week1_notes"]:
        note["note_date"] = "2027-03-01"

    vector, dropped = build_feature_vector(
        new_hire, view, AS_OF, registry
    )

    assert vector["interview_strength"] is None
    assert vector["improvement_severity"] is None
    assert vector["week1_unsaid_delta"] is None

    assert dropped["interview_feedback"] == 1
    assert dropped["week1_notes"] == len(new_hire["week1_notes"])


def test_undated_evidence_is_dropped_rather_than_trusted(
    new_hire, view, registry
):
    for note in new_hire["week1_notes"]:
        note.pop("note_date", None)

    vector, dropped = build_feature_vector(
        new_hire, view, AS_OF, registry
    )

    assert vector["week1_unsaid_delta"] is None
    assert dropped["week1_notes"] == len(new_hire["week1_notes"])


def test_earlier_decision_date_sees_only_what_was_known_then(
    promotion, view, registry
):
    vector, dropped = build_feature_vector(
        promotion, view, date(2025, 6, 1), registry
    )

    assert vector["appraisal_level"] == pytest.approx((3.5 - 1) / 4)
    assert vector["appraisal_trend"] is None
    assert dropped["appraisals"] == 1
    assert dropped["schedule"] == 1


def test_a_feature_cannot_be_registered_on_a_forbidden_source(tmp_path):
    raw = yaml.safe_load(
        REGISTRY_PATH.read_text(encoding="utf-8")
    )

    raw["features"][0]["sources"].append("post_training_scores")

    path = tmp_path / "r.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")

    with pytest.raises(RegistryError, match="forbidden"):
        load_registry(path)


def test_batch_and_online_values_match_for_every_employee(pipeline):
    service = FeatureService(pipeline["lake"])

    for emp in ("E1001", "E1002", "E1003"):
        assert service.skew_report(emp) == []

        online = service.get_online(emp)
        offline = service.get_offline(emp, online["as_of"])

        assert online["features"] == offline["features"]


def test_skew_check_catches_a_tampered_stored_value(lake):
    with sqlite3.connect(
        lake / "features" / "feature_store.sqlite"
    ) as conn:
        conn.execute(
            """UPDATE feat_online
               SET value = '0.01'
               WHERE employee_id = 'E1001'
                 AND feature = 'jd_skill_match'"""
        )

    assert FeatureService(lake).skew_report("E1001") == [
        "jd_skill_match"
    ]


def test_changed_feature_definition_marks_stored_values_stale(
    lake, tmp_path
):
    raw = yaml.safe_load(
        REGISTRY_PATH.read_text(encoding="utf-8")
    )

    raw["features"][0]["version"] += 2

    path = tmp_path / "r.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")

    stored = FeatureService(
        lake, load_registry(path)
    ).get_online("E1001")

    assert stored["stale_features"] == [
        raw["features"][0]["name"]
    ]


def test_on_demand_values_come_from_same_code_path_as_the_stage(
    lake, view, registry
):
    record = SilverStore(lake / "silver").latest("E1002")

    expected, _ = build_feature_vector(
        record, view, AS_OF, registry
    )
    got, _ = FeatureService(lake).compute("E1002", AS_OF)

    assert got == expected


def test_schedule_event_recomputes_only_capacity_features(lake):
    service = FeatureService(lake)

    before, _ = service.compute("E1001", AS_OF)

    schedule = copy.deepcopy(
        SilverStore(lake / "silver").latest("E1001")["schedule"]
    )

    for entry in schedule["entries"]:
        if entry["entry_type"] == "capacity":
            entry["weekly_hours_available"] = 1.5

    after, _ = service.compute(
        "E1001", AS_OF, schedule_override=schedule
    )

    changed = {
        k for k in before if before[k] != after[k]
    }

    assert changed
    assert changed <= _schedule_dependent(service.registry)
    assert (
        after["capacity_shortfall_hours_4w"]
        >= before["capacity_shortfall_hours_4w"]
    )


def strip_availability_signals(record):
    record = copy.deepcopy(record)

    record["schedule"]["entries"] = [
        entry
        for entry in record["schedule"]["entries"]
        if entry["entry_type"] == "capacity"
    ]
    record["schedule"]["calendar"] = []

    return record


def add_heavy_leave_and_night_shifts(record):
    record = strip_availability_signals(record)

    record["schedule"]["entries"] = [
        {
            "entry_type": "leave",
            "start": "2026-12-10",
            "end": "2027-01-06",
            "weekly_hours_available": 6,
        },
        {
            "entry_type": "night_shift",
            "start": "2026-12-10",
            "end": "2027-01-06",
            "weekly_hours_available": 4,
        },
    ]

    return record


@pytest.mark.parametrize(
    "fixture",
    ["new_hire", "promotion", "poc"],
)
def test_leave_and_shifts_never_change_fitment_or_gap_features(
    fixture, request, view, registry
):
    base = request.getfixturevalue(fixture)

    plain, _ = build_feature_vector(
        strip_availability_signals(base), view, AS_OF, registry
    )
    busy, _ = build_feature_vector(
        add_heavy_leave_and_night_shifts(base), view, AS_OF, registry
    )

    blind = [
        f["name"]
        for f in registry.features
        if f["fairness"] == "leave_blind"
    ]

    assert blind
    assert {n: plain[n] for n in blind} == {
        n: busy[n] for n in blind
    }


def test_leave_only_moves_capacity_features_and_never_the_need(
    new_hire, view, registry
):
    plain, _ = build_feature_vector(
        strip_availability_signals(new_hire), view, AS_OF, registry
    )
    busy, _ = build_feature_vector(
        add_heavy_leave_and_night_shifts(new_hire), view, AS_OF, registry
    )

    assert (
        busy["effective_capacity_hours_4w"]
        < plain["effective_capacity_hours_4w"]
    )
    assert busy["leave_days_4w"] > 0

    assert (
        busy["required_learning_hours"]
        == plain["required_learning_hours"]
    )
    assert (
        busy["learning_need_skills"]
        == plain["learning_need_skills"]
    )


def test_ramp_up_urgency_ignores_leave(poc, view, registry):
    plain, _ = build_feature_vector(
        strip_availability_signals(poc), view, AS_OF, registry
    )
    busy, _ = build_feature_vector(
        add_heavy_leave_and_night_shifts(poc), view, AS_OF, registry
    )

    assert plain["ramp_up_urgency"] == busy["ramp_up_urgency"]


def test_every_fitment_feature_is_declared_leave_blind(registry):
    for feature in registry.features:
        if feature["group"] == "fitment_gap":
            assert feature["fairness"] == "leave_blind"

            assert not (
                {"schedule.leave_shift", "schedule.calendar"}
                & set(feature["sources"])
            )
