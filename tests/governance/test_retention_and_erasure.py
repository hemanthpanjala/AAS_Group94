"""DPDP storage limitation (retention purge) and erasure of plan timelines."""
import json
from datetime import datetime, timedelta, timezone

from common.audit import AuditLog
from governance.privacy import purge_expired_raw
from governance.rbac import AccessController
from storage.oltp import OltpStore

from conftest import audit_events

NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)


def make_run(bronze, name, days_old):
    d = bronze / name
    (d / "employees" / "E1001_new_hire").mkdir(parents=True)
    ts = (NOW - timedelta(days=days_old)).isoformat(timespec="seconds")
    (d / "_manifest.jsonl").write_text(json.dumps({"source_id": "x", "ingested_at": ts}) + "\n", encoding="utf-8")
    return d


def test_raw_runs_older_than_retention_are_purged(tmp_path):
    bronze = tmp_path / "bronze"
    old, new = make_run(bronze, "run-old", 400), make_run(bronze, "run-new", 10)
    audit = AuditLog(tmp_path / "a.jsonl", "t")
    out = purge_expired_raw(bronze, 365, audit, now=NOW)
    assert out["purged_runs"] == ["run-old"] and out["kept_runs"] == 1
    assert not old.exists() and new.exists()
    ev = audit_events(tmp_path / "a.jsonl")[-1]
    assert ev["event"] == "retention_applied" and ev["detail"]["purged_runs"] == ["run-old"]


def test_folder_without_manifest_is_kept_and_reported(tmp_path):
    bronze = tmp_path / "bronze"
    (bronze / "mystery").mkdir(parents=True)
    out = purge_expired_raw(bronze, 365, AuditLog(tmp_path / "a.jsonl", "t"), now=NOW)
    assert out["no_manifest"] == ["mystery"] and (bronze / "mystery").exists()


def test_pipeline_applies_retention_every_run(pipeline):
    ev = [e for e in audit_events(pipeline["log"]) if e["event"] == "retention_applied"]
    assert ev and ev[-1]["detail"]["retention_days"] == 365


def test_erasure_removes_timeline_rows_through_the_plans(tmp_path):
    oltp = OltpStore(tmp_path / "oltp")
    con = oltp.con
    con.execute("INSERT INTO active_plans VALUES ('P1','E1001',1,'active','{}','t')")
    con.execute("INSERT INTO active_plans VALUES ('P2','E1002',1,'active','{}','t')")
    con.execute("INSERT INTO timeline_versions VALUES ('T1','P1',1,'{}','t')")
    con.execute("INSERT INTO timeline_versions VALUES ('T2','P1',2,'{}','t')")
    con.execute("INSERT INTO timeline_versions VALUES ('T3','P2',1,'{}','t')")
    con.commit()
    assert oltp.erase("E1001") == 3                                     # 2 timeline rows + 1 plan
    assert con.execute("SELECT plan_id FROM timeline_versions").fetchall() == [("P2",)]
    oltp.close()


def test_compliance_admin_sees_ids_only(promotion, rbac_policy, tmp_path):
    v = AccessController(rbac_policy, AuditLog(tmp_path / "x.jsonl", "t")).view(promotion, "compliance_admin")
    assert v["allowed"] and list(v["sections"]) == ["profile_basics"]
    assert set(v["sections"]["profile_basics"]) == {"employee_id", "case_type"}
