import json
from pathlib import Path

import pytest

from common.audit import AuditLog
from ingestion.ingest import discover, ingest_all
from ingestion.readers import FailureInjector, read_source
from common.retry import TransientSourceError, with_retry

SYN = Path(__file__).resolve().parents[2] / "data" / "synthetic"


def events(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines()]


def test_discover_finds_all_categories():
    cats = {s.category for s in discover(SYN)}
    assert cats == {"catalogue", "schedule", "employee_profile", "adhoc"}


def test_employee_id_comes_from_the_folder_name():
    ids = {s.employee_id for s in discover(SYN) if s.category == "employee_profile"}
    assert ids == {"E1001", "E1002", "E1003", "E1004"}


def test_transient_failure_recovers_and_is_logged(tmp_path, cfg):
    audit = AuditLog(tmp_path / "a.jsonl", "r1")
    inj = FailureInjector({"leave_shift_feed": 2})
    manifest, contents = ingest_all(cfg, "r1", SYN, tmp_path / "bronze", audit, inj, sleep=lambda s: None)
    assert "schedule/leave_shift_feed.csv" in contents
    ev = events(tmp_path / "a.jsonl")
    assert [e["event"] for e in ev if e["event"].startswith("read_re")] == ["read_retry", "read_retry", "read_recovered"]
    assert all(m["status"] == "ingested" for m in manifest)


def test_permanent_failure_is_isolated_and_the_run_continues(tmp_path, cfg):
    audit = AuditLog(tmp_path / "a.jsonl", "r2")
    inj = FailureInjector({"leave_shift_feed": 99})
    manifest, contents = ingest_all(cfg, "r2", SYN, tmp_path / "bronze", audit, inj, sleep=lambda s: None)
    failed = [m for m in manifest if m["status"] == "failed"]
    assert [m["source_id"] for m in failed] == ["schedule/leave_shift_feed.csv"]
    assert len(contents) == len(manifest) - 1                 # everything else still loaded
    names = [e["event"] for e in events(tmp_path / "a.jsonl")]
    assert names.count("read_retry") == cfg["ingestion"]["max_retries"]
    assert "read_failed" in names and "source_failed" in names


def test_non_transient_errors_are_not_retried(tmp_path):
    audit = AuditLog(tmp_path / "a.jsonl", "r3")
    calls = []

    def bad():
        calls.append(1)
        raise ValueError("cannot parse")

    with pytest.raises(ValueError):
        with_retry(bad, audit=audit, stage="ingestion", source_id="x", retries=3, sleep=lambda s: None)
    assert len(calls) == 1


def test_backoff_delays_grow(tmp_path):
    audit = AuditLog(tmp_path / "a.jsonl", "r4")
    waits = []

    def always_fail():
        raise TransientSourceError("busy")

    with pytest.raises(TransientSourceError):
        with_retry(always_fail, audit=audit, stage="s", source_id="x", retries=3, backoff=0.5, factor=2,
                   sleep=waits.append)
    assert waits == [0.5, 1.0, 2.0]


def test_unknown_file_type_fails_cleanly(tmp_path):
    p = tmp_path / "x.xyz"
    p.write_text("hi")
    with pytest.raises(ValueError):
        read_source(p, "x.xyz")


def test_bronze_keeps_untouched_originals_and_a_manifest(tmp_path, cfg):
    audit = AuditLog(tmp_path / "a.jsonl", "r5")
    manifest, _ = ingest_all(cfg, "r5", SYN, tmp_path / "bronze", audit)
    copied = tmp_path / "bronze" / "r5" / "employees" / "E1001_new_hire" / "resume.txt"
    original = SYN / "employees" / "E1001_new_hire" / "resume.txt"
    assert copied.read_bytes() == original.read_bytes()          # raw PII stays only in Bronze
    lines = (tmp_path / "bronze" / "r5" / "_manifest.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(manifest) and all("sha256" in json.loads(x) for x in lines)


def test_permanent_os_errors_are_not_retried(tmp_path):
    audit = AuditLog(tmp_path / "a.jsonl", "r6")
    calls = []

    def missing():
        calls.append(1)
        raise FileNotFoundError("gone")

    with pytest.raises(FileNotFoundError):
        with_retry(missing, audit=audit, stage="ingestion", source_id="x", retries=3, sleep=lambda s: None)
    assert len(calls) == 1


def test_missing_input_folder_stops_the_run(tmp_path, cfg):
    audit = AuditLog(tmp_path / "a.jsonl", "r7")
    with pytest.raises(FileNotFoundError):
        ingest_all(cfg, "r7", tmp_path / "no_such_folder", tmp_path / "bronze", audit)


def test_unparseable_source_is_logged_with_the_reason(tmp_path, cfg):
    src = tmp_path / "in"
    (src / "catalogue").mkdir(parents=True)
    (src / "catalogue" / "jds.json").write_text("{not json", encoding="utf-8")
    audit = AuditLog(tmp_path / "a.jsonl", "r8")
    manifest, contents = ingest_all(cfg, "r8", src, tmp_path / "bronze", audit)
    assert manifest[0]["status"] == "failed" and manifest[0]["error"] == "JSONDecodeError" and not contents
    failed = [e for e in events(tmp_path / "a.jsonl") if e["event"] == "source_failed"]
    assert "line 1" in failed[0]["detail"]["message"]


def test_bronze_bytes_are_the_bytes_that_were_hashed_and_parsed(tmp_path, cfg):
    import hashlib
    src = tmp_path / "in"
    (src / "schedule").mkdir(parents=True)
    raw = "\ufeffemployee_id,entry_type\r\nE1001,capacity\r\n".encode("utf-8")   # Excel-style CSV with a BOM
    (src / "schedule" / "feed.csv").write_bytes(raw)
    audit = AuditLog(tmp_path / "a.jsonl", "r9")
    manifest, contents = ingest_all(cfg, "r9", src, tmp_path / "bronze", audit)
    assert contents["schedule/feed.csv"]["obj"] == [{"employee_id": "E1001", "entry_type": "capacity"}]
    assert (tmp_path / "bronze" / "r9" / "schedule" / "feed.csv").read_bytes() == raw
    assert manifest[0]["sha256"] == hashlib.sha256(raw).hexdigest()
