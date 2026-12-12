"""Store behaviour: offline and online tables, point-in-time reads, and erasure."""
import pytest

from feature_engineering.store import FeatureStore


VERSIONS = {"a": 1, "b": 2}


@pytest.fixture()
def store(tmp_path):
    return FeatureStore(tmp_path / "features")


def test_write_fills_offline_and_online_from_the_same_vector(store):
    store.write(
        "r1",
        "2026-12-18",
        "E1",
        {"a": 0.5, "b": ["x"]},
        VERSIONS,
    )

    online = store.get_online("E1")
    offline = store.get_offline("E1", "2026-12-18")

    assert online["features"] == offline["features"] == {
        "a": 0.5,
        "b": ["x"],
    }

    assert online["versions"] == VERSIONS


def test_null_and_list_values_round_trip(store):
    store.write(
        "r1",
        "2026-12-18",
        "E1",
        {"a": None, "b": []},
        VERSIONS,
    )

    assert store.get_online("E1")["features"] == {
        "a": None,
        "b": [],
    }


def test_offline_read_is_point_in_time(store):
    store.write(
        "r1",
        "2026-12-01",
        "E1",
        {"a": 1, "b": []},
        VERSIONS,
    )

    store.write(
        "r2",
        "2026-12-18",
        "E1",
        {"a": 2, "b": []},
        VERSIONS,
    )

    assert store.get_offline("E1", "2026-11-30") is None

    assert (
        store.get_offline("E1", "2026-12-05")["features"]["a"]
        == 1
    )

    assert (
        store.get_offline("E1", "2026-12-31")["features"]["a"]
        == 2
    )

    assert store.get_online("E1")["features"]["a"] == 2


def test_latest_run_wins_for_the_same_decision_date(store):
    store.write(
        "r1",
        "2026-12-10",
        "E1",
        {"a": 1, "b": []},
        VERSIONS,
    )

    store.write(
        "r2",
        "2026-12-10",
        "E1",
        {"a": 9, "b": []},
        VERSIONS,
    )

    result = store.get_offline("E1", "2026-12-10")

    assert result["features"]["a"] == 9
    assert result["run_id"] == "r2"


def test_unknown_employee_returns_none(store):
    assert store.get_online("nobody") is None
    assert store.get_offline("nobody", "2026-12-10") is None


def test_erase_removes_both_tables_for_one_employee_only(store):
    for emp in ("E1", "E2"):
        store.write(
            "r1",
            "2026-12-10",
            emp,
            {"a": 1, "b": []},
            VERSIONS,
        )

    assert store.erase("E1") == 4

    assert store.get_online("E1") is None
    assert store.get_offline("E1", "2026-12-10") is None

    assert store.get_online("E2") is not None
