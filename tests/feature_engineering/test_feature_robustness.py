"""Training sets, skew from stale inputs, and sensitivity of the tunable constants."""
import copy
import dataclasses
import itertools
import shutil
from datetime import date
import pytest
import yaml

from common.jsonl import write_json
from feature_engineering.registry import load_registry
from feature_engineering.service import FeatureService
from feature_engineering.transforms import (
    CatalogueView,
    build_feature_vector,
)
from storage.silver import SilverStore


AS_OF = date(2026, 12, 10)


@pytest.fixture(scope="module")
def registry():
    return load_registry()


@pytest.fixture()
def lake(pipeline, tmp_path):
    dest = tmp_path / "lake"

    for part in ("silver", "features"):
        shutil.copytree(pipeline["lake"] / part, dest / part)

    return dest


def test_training_set_is_point_in_time_across_employees_and_dates(lake):
    service = FeatureService(lake)

    # Schedule feed (2026-12-09) did not exist yet.
    service.refresh(
        "E1001",
        date(2026, 11, 20),
        "run-earlier",
    )

    rows = service.training_set([
        ("E1001", "2026-11-20"),
        ("E1001", "2026-12-10"),
        ("E1002", "2026-12-10"),
        ("E1001", "2026-11-01"),
        ("E9999", "2026-12-10"),
    ])

    early, latest, other, too_early, unknown = rows

    assert (
        early["as_of_used"] == "2026-11-20"
        and early["features"]["effective_capacity_hours_4w"] is None
    )

    assert (
        early["features"]["jd_skill_match"]
        == latest["features"]["jd_skill_match"]
    )

    assert (
        latest["as_of_used"] == "2026-12-10"
        and latest["features"]["effective_capacity_hours_4w"] > 0
    )

    assert other["features"]["appraisal_level"] is not None

    assert too_early["features"] is None
    assert unknown["features"] is None


def test_training_row_never_uses_a_later_vector(lake):
    service = FeatureService(lake)

    row = service.training_set([
        ("E1001", "2026-12-09")
    ])[0]

    # The only stored vector is dated 2026-12-10.
    assert row["as_of_used"] is None


def test_a_second_implementation_that_skips_the_time_filter_is_caught(
    promotion,
    catalogue,
    registry,
):
    view = CatalogueView.from_catalogue(catalogue)

    promotion["appraisals"].append({
        "year": 2026,
        "rating": 1.0,
        "summary": "future",
        "comments": "",
    })

    batch, _ = build_feature_vector(
        promotion,
        view,
        AS_OF,
        registry,
    )

    # Naive implementation with no decision-date filtering.
    naive, _ = build_feature_vector(
        promotion,
        view,
        date(2099, 1, 1),
        registry,
    )

    again, _ = build_feature_vector(
        promotion,
        view,
        AS_OF,
        registry,
    )

    assert [
        k for k in batch if batch[k] != naive[k]
    ], "A path without the point-in-time filter must diverge."

    assert [
        k for k in batch if batch[k] != again[k]
    ] == []


def test_skew_check_flags_stored_values_when_the_input_changed_after_storing(
    lake,
):
    service = FeatureService(lake)

    assert service.skew_report("E1001") == []

    silver = SilverStore(lake / "silver")
    record = copy.deepcopy(silver.latest("E1001"))

    for e in record["schedule"]["entries"]:
        if e["entry_type"] == "capacity":
            e["weekly_hours_available"] = 1.5

    write_json(
        lake / "silver" / "latest" / "E1001.json",
        record,
    )

    flagged = service.skew_report("E1001")

    assert (
        "effective_capacity_hours_4w" in flagged
        and "jd_skill_match" not in flagged
    )


def test_changing_a_constant_changes_the_registry_fingerprint(
    tmp_path,
    registry,
):
    from feature_engineering.registry import REGISTRY_PATH

    raw = yaml.safe_load(
        REGISTRY_PATH.read_text(encoding="utf-8")
    )

    raw["params"]["weak_rating_max"] = 1.5

    p = tmp_path / "r.yaml"

    p.write_text(
        yaml.safe_dump(raw),
        encoding="utf-8",
    )

    assert load_registry(p).fingerprint != registry.fingerprint


def test_readiness_gap_stays_in_the_sane_band_for_reasonable_weights(
    lake,
    registry,
):
    service = FeatureService(lake)

    record = service.silver.latest("E1002")
    view = service._catalogue()

    values = []

    for a, b, c in itertools.product(
        (0.3, 0.5, 0.7),
        (0.1, 0.25, 0.4),
        (0.1, 0.25, 0.4),
    ):
        p = dict(
            registry.params,
            readiness_weight_skills=a,
            readiness_weight_appraisal=b,
            readiness_weight_feedback360=c,
        )

        values.append(
            build_feature_vector(
                record,
                view,
                AS_OF,
                dataclasses.replace(registry, params=p),
            )[0]["promotion_readiness_gap"]
        )

    assert max(values) - min(values) < 0.15
    assert max(values) < 0.35
