"""A write that fails half-way must leave the previous good data in place."""
import pytest

from common.jsonl import read_json, write_json
from storage.olap import OlapStore
from storage.silver import SilverStore


def test_failed_json_write_keeps_the_previous_file(tmp_path):
    p = tmp_path / "latest" / "E1001.json"
    write_json(p, {"record_id": "PR-E1001-old"})
    with pytest.raises(TypeError):
        write_json(p, {"record_id": object()})                # cannot be serialised
    assert read_json(p) == {"record_id": "PR-E1001-old"}
    assert [f.name for f in p.parent.iterdir()] == ["E1001.json"]


def test_last_known_good_survives_a_failed_run(tmp_path):
    silver = SilverStore(tmp_path)
    silver.write_run("r1", [{"employee_id": "E1001", "record_id": "PR-E1001-r1"}])
    with pytest.raises(TypeError):
        silver.write_run("r2", [{"employee_id": "E1001", "record_id": "PR-E1001-r2", "bad": {1, 2}}])
    assert silver.latest("E1001")["record_id"] == "PR-E1001-r1"


def test_failed_olap_load_rolls_back_to_the_previous_load(tmp_path):
    olap = OlapStore(tmp_path)
    good = {"fact_quality": [("r1", "PR-E1001-r1", "E1001", "PASS", "", "")]}
    olap.load_run("r1", good)
    broken = {"fact_quality": [("r1", "PR-E1001-r1", "E1001", "PASS")]}       # too few columns
    with pytest.raises(Exception):
        olap.load_run("r1", broken)
    assert olap.query("SELECT employee_id, status FROM fact_quality") == [("E1001", "PASS")]
    olap.close()
