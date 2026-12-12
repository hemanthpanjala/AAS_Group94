"""Feature values, module ordering and capacity arithmetic."""

import copy
from datetime import date

import pytest
import yaml

from feature_engineering.registry import (
    REGISTRY_PATH,
    RegistryError,
    load_registry,
)
from feature_engineering.transforms import (
    CatalogueView,
    FeatureError,
    build_feature_vector,
    _plan_modules,
)


AS_OF = date(2026, 12, 10)


@pytest.fixture(scope="module")
def registry():
    return load_registry()


@pytest.fixture()
def view(catalogue):
    return CatalogueView.from_catalogue(catalogue)


def vec(record, view, registry, as_of=AS_OF):
    return build_feature_vector(record, view, as_of, registry)[0]


def registry_with(tmp_path, edit):
    raw = yaml.safe_load(
        REGISTRY_PATH.read_text(encoding="utf-8")
    )

    edit(raw)

    p = tmp_path / "registry.yaml"
    p.write_text(
        yaml.safe_dump(raw),
        encoding="utf-8",
    )

    return load_registry(p)


# ---------------------------------------------------------------------
# Registry validation
# ---------------------------------------------------------------------

def test_registry_rejects_forbidden_source(tmp_path):
    with pytest.raises(RegistryError, match="forbidden"):
        registry_with(
            tmp_path,
            lambda r: r["features"][0]["sources"].append(
                "committee_inputs"
            ),
        )


def test_registry_rejects_source_not_on_allow_list(tmp_path):
    with pytest.raises(RegistryError, match="allow-list"):
        registry_with(
            tmp_path,
            lambda r: r["features"][0]["sources"].append(
                "badge_swipes"
            ),
        )


def test_registry_rejects_leave_data_in_a_fitment_feature(tmp_path):
    with pytest.raises(RegistryError, match="leave_blind"):
        registry_with(
            tmp_path,
            lambda r: r["features"][0]["sources"].append(
                "schedule.leave_shift"
            ),
        )


def test_registry_rejects_capacity_flag_on_a_fitment_feature(tmp_path):
    def edit(r):
        r["features"][0]["fairness"] = "capacity_only"
        r["features"][0]["sources"].append("schedule.calendar")

    with pytest.raises(RegistryError, match="fitment"):
        registry_with(tmp_path, edit)


def test_registry_rejects_duplicate_names(tmp_path):
    with pytest.raises(RegistryError, match="duplicate"):
        registry_with(
            tmp_path,
            lambda r: r["features"].append(
                copy.deepcopy(r["features"][0])
            ),
        )


def test_every_feature_documents_formula_sources_and_leakage_safeguard(
    registry,
):
    for f in registry.features:
        assert f["formula"].strip()
        assert f["sources"]
        assert f["leakage"].strip()


def test_new_hire_features(new_hire, view, registry):
    v = vec(new_hire, view, registry)

    assert v["jd_skill_match"] == 0.75
    assert v["skill_gap_count"] == 2

    assert v["interview_strength"] == pytest.approx(
        0.4583, abs=1e-4
    )

    assert v["improvement_severity"] == 0.5

    assert v["week1_unsaid_delta"] == 0.8
    assert v["week1_unsaid_tools"] == ["Jenkins", "Terraform"]

    assert v["learning_need_skills"] == [
        "CI/CD",
        "Jenkins",
        "Kafka",
        "Terraform",
    ]

    assert v["required_learning_hours"] == 18.0

    assert v["module_prereq_order"] == [
        "M-CICD",
        "M-KAFKA-101",
        "M-TERRAFORM-101",
    ]


def test_promotion_features_use_target_jd_and_closed_years_only(
    promotion,
    view,
    registry,
):
    v = vec(promotion, view, registry)

    assert v["appraisal_level"] == 0.75
    assert v["appraisal_trend"] == 0.1

    assert v["delivery_on_time_rate"] == 0.5
    assert v["promotion_readiness_gap"] < 1

    # Prerequisites the person already holds (Spring Boot, Kafka)
    # are not added to the hours.
    assert v["learning_need_skills"] == [
        "Stakeholder communication",
        "System design",
    ]

    assert v["module_prereq_order"] == [
        "M-MENTORING",
        "M-SYSDESIGN",
    ]

    assert v["required_learning_hours"] == 16.0


def test_poc_features(poc, view, registry):
    v = vec(poc, view, registry)

    assert v["stack_delta"] == 0.75
    assert v["poc_days_to_delivery"] == 18

    assert v["learning_need_skills"] == [
        "Azure Functions",
        "Cosmos DB",
        "Terraform",
    ]

    assert v["module_prereq_order"] == [
        "M-AZ-FUNC",
        "M-COSMOS-101",
        "M-TERRAFORM-101",
    ]

    assert v["poc_capacity_hours_to_delivery"] is not None

    assert v["ramp_up_urgency"] == pytest.approx(
        16 / (18 / 7 / 6),
        abs=1e-3,
    )


@pytest.mark.parametrize(
    "fixture",
    ["new_hire", "promotion", "poc"],
)
def test_applicable_features_are_filled_and_others_are_null(
    fixture,
    request,
    view,
    registry,
):
    rec = request.getfixturevalue(fixture)
    v = vec(rec, view, registry)

    assert list(v) == registry.names()

    for f in registry.features:
        applies = rec["case_type"] in f["applies_to"]

        if not applies:
            assert v[f["name"]] is None, f["name"]

        elif f["name"] == "next_high_load_in_days":
            assert v[f["name"]] is not None, f["name"]


def test_missing_jd_version_raises(new_hire, view, registry):
    new_hire["jd_ref"] = {
        "jd_id": "JD-BE-02",
        "version": 99,
    }

    with pytest.raises(FeatureError):
        build_feature_vector(
            new_hire,
            view,
            AS_OF,
            registry,
        )


def test_vector_is_deterministic(new_hire, view, registry):
    assert vec(
        new_hire, view, registry
    ) == vec(
        copy.deepcopy(new_hire), view, registry
    )

MODS = {
    "A": {
        "module_id": "A",
        "skills": ["a"],
        "prerequisites": [],
        "est_hours": 4,
    },
    "B": {
        "module_id": "B",
        "skills": ["b"],
        "prerequisites": ["A"],
        "est_hours": 6,
    },
    "C": {
        "module_id": "C",
        "skills": ["c"],
        "prerequisites": ["A"],
        "est_hours": 2,
    },
    "D": {
        "module_id": "D",
        "skills": ["d"],
        "prerequisites": ["B", "C"],
        "est_hours": 8,
    },
    "B2": {
        "module_id": "B2",
        "skills": ["b"],
        "prerequisites": [],
        "est_hours": 5,
    },
}


def test_prerequisites_come_first_and_hours_are_not_double_counted():
    order, hours, uncovered = _plan_modules(
        ["d"],
        set(),
        MODS,
    )

    assert order == ["A", "B", "C", "D"]
    assert hours == 20
    assert uncovered == 0

    assert all(
        order.index(p) < order.index(m)
        for m in order
        for p in MODS[m]["prerequisites"]
    )


def test_cheapest_entry_module_wins_and_ties_break_on_id():
    order, hours, uncovered = _plan_modules(
        ["b"],
        set(),
        MODS,
    )

    assert order == ["B2"]
    assert hours == 5


def test_held_prerequisite_is_treated_as_satisfied():
    order, hours, uncovered = _plan_modules(
        ["d"],
        {"a", "b", "c"},
        MODS,
    )

    assert order == ["D"]
    assert hours == 8


def test_skill_without_module_is_counted_as_uncovered():
    assert _plan_modules(
        ["zzz"],
        set(),
        MODS,
    ) == ([], 0, 1)


# ---------------------------------------------------------------------
# Capacity
# ---------------------------------------------------------------------

def schedule(entries=(), calendar=()):
    return {
        "feed_as_of": "2026-12-09",
        "entries": [
            {
                "entry_type": "capacity",
                "start": "2026-01-01",
                "end": "2027-12-31",
                "weekly_hours_available": 6,
            },
            *entries,
        ],
        "calendar": list(calendar),
    }


def capacity_vec(record, view, registry, sched):
    return vec(
        {**record, "schedule": sched},
        view,
        registry,
    )


def test_high_load_window_keeps_a_quarter_of_the_hours(
    new_hire,
    view,
    registry,
):
    # Six hours/week becomes 1.5 hours/week while a release
    # covers the whole horizon.
    release = {
        "type": "release",
        "title": "r",
        "start": "2026-12-01",
        "end": "2027-02-01",
    }

    v = capacity_vec(
        new_hire,
        view,
        registry,
        schedule(calendar=[release]),
    )

    assert v["effective_capacity_hours_4w"] == pytest.approx(6.0)
    assert v["high_load_days_4w"] == 20
    assert v["next_high_load_in_days"] == 0


def test_leave_and_shift_rows_override_the_base_rate(
    new_hire,
    view,
    registry,
):
    leave = {
        "entry_type": "leave",
        "start": "2026-12-14",
        "end": "2026-12-19",
        "weekly_hours_available": 0,
    }

    shift = {
        "entry_type": "night_shift",
        "start": "2026-12-21",
        "end": "2026-12-26",
        "weekly_hours_available": 4,
    }

    v = capacity_vec(
        new_hire,
        view,
        registry,
        schedule([leave, shift]),
    )

    assert v["leave_days_4w"] == 5
    assert v["shift_days_4w"] == 5

    assert v["effective_capacity_hours_4w"] == pytest.approx(
        10 * 1.2 + 5 * 0.8
    )


def test_shortfall_only_counts_hours_the_window_cannot_hold(
    new_hire,
    view,
    registry,
):
    v = capacity_vec(
        new_hire,
        view,
        registry,
        schedule(),
    )

    tight = {
        "entry_type": "leave",
        "start": "2026-12-10",
        "end": "2027-01-18",
        "weekly_hours_available": 0,
    }

    v = capacity_vec(
        new_hire,
        view,
        registry,
        schedule([tight]),
    )

    assert (
        v["capacity_shortfall_hours_4w"]
        == v["required_learning_hours"]
    )

    assert v["capacity_shortfall_hours_4w"] > 0


def test_missing_schedule_gives_null_capacity_not_zero(
    new_hire,
    view,
    registry,
):
    new_hire["schedule"] = None

    v = vec(new_hire, view, registry)

    assert v["effective_capacity_hours_4w"] is None
    assert v["weekly_learning_hours"] is None
    assert v["jd_skill_match"] == 0.75
