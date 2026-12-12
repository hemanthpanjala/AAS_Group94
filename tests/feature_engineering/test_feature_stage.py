"""The pipeline stage: audit trail, report, privacy of the log, erasure hook and the generated documentation."""
import json
import pytest

from conftest import audit_events
from feature_engineering import docgen
from feature_engineering.registry import load_registry
from feature_engineering.store import FeatureStore
from governance.privacy import erase_employee


def events(pipeline, name):
    return [
        e
        for e in audit_events(pipeline["log"])
        if e["stage"] == "feature_engineering"
        and e["event"] == name
    ]


def test_every_passed_employee_gets_features_and_a_clean_skew_check(
    pipeline,
):
    done = {
        e["detail"]["employee_id"]
        for e in events(pipeline, "features_computed")
    }

    assert done == {"E1001", "E1002", "E1003"}

    checks = events(pipeline, "skew_check")

    assert len(checks) == 3

    assert all(
        e["status"] == "ok"
        and e["detail"]["mismatched_features"] == []
        for e in checks
    )


def test_quarantined_employee_is_skipped_not_featurised(pipeline):
    skipped = events(pipeline, "employee_skipped")

    assert [
        e["detail"]["employee_id"]
        for e in skipped
    ] == ["E1004"]

    assert (
        FeatureStore(
            pipeline["lake"] / "features"
        ).get_online("E1004") is None
    )


def test_registry_fingerprint_is_logged_and_stored(pipeline):
    loaded = events(pipeline, "registry_loaded")[-1]["detail"]

    assert (
        loaded["registry_fingerprint"]
        == load_registry().fingerprint
    )

    assert loaded["features"] == len(load_registry().features)


def test_report_lists_vectors_and_leakage_guard(pipeline):
    report = json.loads(
        next(
            pipeline["reports"].glob("feature_vectors*.json")
        ).read_text(encoding="utf-8")
    )

    assert set(report["employees"]) == {
        "E1001",
        "E1002",
        "E1003",
    }

    assert report["skew_check"] == {
        "E1001": [],
        "E1002": [],
        "E1003": [],
    }

    guard = report["employees"]["E1002"]["leakage_guard_dropped"]

    assert "committee_inputs" in guard["forbidden_fields_blocked"]


def test_audit_log_carries_counts_but_no_feature_values_or_committee_text(
    pipeline,
):
    text = pipeline["log"].read_text(encoding="utf-8")

    for e in events(pipeline, "features_computed"):
        assert set(e["detail"]) == {
            "employee_id",
            "leakage_guard_dropped",
            "features",
            "non_null",
        }

    assert "learning_need_skills" not in text


def test_erasure_removes_feature_rows(pipeline, tmp_path):
    import shutil

    from common.audit import AuditLog

    shutil.copytree(
        pipeline["lake"] / "features",
        tmp_path / "features",
    )

    store = FeatureStore(tmp_path / "features")
    audit = AuditLog(tmp_path / "a.jsonl", "test")

    class Nothing:
        def erase(self, *args, **kwargs):
            return 0

        def remove_employee(self, *args, **kwargs):
            return 0

    n = Nothing()

    out = erase_employee(
        "E1001",
        silver=n,
        quarantine=n,
        learning=n,
        outcomes=n,
        vectors=store,
        bronze_dir=tmp_path / "bronze",
        audit=audit,
        requested_by="compliance",
    )

    assert out["feature_rows"] > 0

    assert store.get_online("E1001") is None
    assert store.get_online("E1002") is not None


def test_design_doc_feature_table_matches_the_registry():
    text = docgen.DOC_PATH.read_text(encoding="utf-8")

    assert text == docgen.render(text, load_registry()), (
        "Run: python -m feature_engineering.docgen"
    )
