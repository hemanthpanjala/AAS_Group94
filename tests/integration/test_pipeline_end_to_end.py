import json
import shutil

from orchestration import pipeline as orchestrator
from common.audit import AuditLog
from governance.privacy import erase_employee
from storage.olap import OlapStore
from storage.oltp import OltpStore
from storage.quarantine import QuarantineStore
from storage.silver import SilverStore
from storage.vector import VectorStore

from conftest import ROOT, audit_events

RAW_PII = ["98765 43210", "arjun.mehta@example.com", "priya.nair@example.com", "98765 11223",
           "ABCDE1234F", "2345 6789 0123", "ravi.k@example.com", "90123 45678", "rohan.das@example.com"]


def test_all_layers_are_created(pipeline):
    lake = pipeline["lake"]
    for p in ("bronze/test-run/_manifest.jsonl", "silver/profiles_test-run.jsonl", "silver/catalogue.json",
              "quarantine/index.jsonl", "oltp/operational.sqlite", "vector/store.joblib"):
        assert (lake / p).exists(), p
    assert list((lake / "olap").glob("analytics.*"))


def test_silver_has_only_records_that_passed(pipeline):
    lines = (pipeline["lake"] / "silver" / "profiles_test-run.jsonl").read_text(encoding="utf-8").splitlines()
    assert sorted(json.loads(x)["employee_id"] for x in lines) == ["E1001", "E1002", "E1003"]


def test_quarantine_file_explains_why_and_where_it_goes(pipeline):
    q = json.loads((pipeline["lake"] / "quarantine" / "test-run" / "PR-E1004-test-run.json").read_text(encoding="utf-8"))
    assert q["status"] == "QUARANTINE" and q["fallback"]["action"] == "HOLD_AND_REQUEST_FIX"
    assert {i["code"] for i in q["issues"] if i["severity"] == "block"} >= {"Q002", "Q004", "Q005", "Q006"}
    assert all("route_to" in i for i in q["issues"])


def test_no_raw_pii_outside_bronze(pipeline):
    for p in pipeline["lake"].rglob("*"):
        if not p.is_file() or "bronze" in p.relative_to(pipeline["lake"]).parts:
            continue
        if p.suffix in (".sqlite", ".joblib"):
            data = p.read_bytes().decode("latin-1")
        else:
            data = p.read_text(encoding="utf-8", errors="ignore")
        for v in RAW_PII:
            assert v not in data, f"{v!r} found in {p.name}"
    for v in RAW_PII:
        assert v not in pipeline["log"].read_text(encoding="utf-8")


def test_contact_fields_are_dropped_not_just_masked(pipeline):
    rec = json.loads((pipeline["lake"] / "silver" / "latest" / "E1001.json").read_text(encoding="utf-8"))
    flat = json.dumps(rec)
    assert "arjun" not in flat.lower() and "Mehta" not in flat
    assert rec["display_name"] == "A.M."


def test_week1_notes_are_reconciled_with_the_jd(pipeline):
    rec = json.loads((pipeline["lake"] / "silver" / "latest" / "E1001.json").read_text(encoding="utf-8"))
    notes = rec["week1_notes"]
    by_tool = {t for n in notes for t in n["tools_not_in_jd"]}
    assert by_tool == {"Jenkins", "Terraform"}
    assert notes[0]["delta_type"] == "tool_gap" and "handoff" in notes[0]["tags"]
    assert any(n["delta_type"] == "covered_by_jd" for n in notes)
    assert all(n["source_id"] == "employees/E1001_new_hire/week1_notes.txt" and n["line_no"] > 0 for n in notes)


def test_poc_stack_delta_is_found(pipeline):
    rec = json.loads((pipeline["lake"] / "silver" / "latest" / "E1003.json").read_text(encoding="utf-8"))
    assert set(rec["poc_brief"]["not_in_current_skills"]) == {"Azure Functions", "Cosmos DB", "Terraform"}


def test_olap_tables_are_filled(pipeline):
    o = OlapStore(pipeline["lake"] / "olap")
    assert o.query("SELECT COUNT(*) FROM dim_employee")[0][0] == 3
    status = dict(o.query("SELECT employee_id, status FROM fact_quality"))
    assert status["E1004"] == "QUARANTINE" and status["E1001"] == "PASS"
    assert o.query("SELECT COUNT(*) FROM fact_week1_delta WHERE delta_type='tool_gap'")[0][0] == 2
    assert o.query("SELECT COUNT(*) FROM fact_skill WHERE kind='target_required' AND employee_id='E1002'")[0][0] == 7
    o.close()


def test_oltp_state_for_every_employee(pipeline):
    s = OltpStore(pipeline["lake"] / "oltp")
    assert {r[0]: r[2] for r in s.states()} == {"E1001": "PASS", "E1002": "PASS_WITH_WARNINGS",
                                                "E1003": "PASS", "E1004": "QUARANTINE"}
    cols = [c[1] for c in s.con.execute("PRAGMA table_info(active_plans)")]
    assert "plan_json" in cols                      # ready for the plan and schedule engine
    s.close()


def test_vector_search_finds_the_right_things(pipeline):
    v = VectorStore.load(pipeline["lake"] / "vector" / "store.joblib")
    top = v.search("terraform modules owned by platform team", k=1)[0]
    assert top["meta"]["category"] == "week1_note" and top["meta"]["employee_id"] == "E1001"
    top = v.search("Azure Functions PoC for Java developers", k=1)[0]
    assert top["meta"]["category"] in ("poc_guide", "module")
    assert v.search("Jenkins access", k=3, category="adhoc")
    assert not any(d["meta"].get("employee_id") == "E1004" for d in v.docs)       # quarantined: never indexed


def test_adhoc_documents_are_masked_before_indexing(pipeline):
    v = VectorStore.load(pipeline["lake"] / "vector" / "store.joblib")
    text = " ".join(d["text"] for d in v.docs if d["meta"].get("category") == "adhoc")
    assert "ravi.k@example.com" not in text and "r***@example.com" in text


def test_audit_log_covers_every_stage(pipeline):
    stages = {e["stage"] for e in audit_events(pipeline["log"])}
    assert {"run", "ingestion", "catalogue", "parse", "quality_gate", "storage", "privacy"} <= stages
    ev = audit_events(pipeline["log"])
    assert ev[0]["event"] == "run_started" and ev[-1]["event"] == "run_finished"
    assert all(e["run_id"] == "test-run" for e in ev)


def test_reports_are_written(pipeline):
    assert (pipeline["reports"] / "gate_report_test-run.md").exists()
    prof = json.loads((pipeline["reports"] / "profile_test-run.json").read_text(encoding="utf-8"))
    assert prof["gate_outcomes"] == {"PASS": 2, "PASS_WITH_WARNINGS": 1, "QUARANTINE": 1}
    assert prof["field_completeness"]["manager_id"] == 0.75


def test_permanent_feed_failure_quarantines_everyone_and_falls_back(tmp_path, cfg):
    out, log = tmp_path / "lake", tmp_path / "a.jsonl"
    orchestrator.run_pipeline("good", ROOT / "data" / "synthetic", out, cfg, log_path=log, reports_dir=tmp_path / "r")
    s = orchestrator.run_pipeline("bad-feed", ROOT / "data" / "synthetic", out, cfg, inject="permanent",
                      log_path=log, reports_dir=tmp_path / "r", sleep=lambda x: None)
    assert s["passed"] == [] and set(s["quarantined"]) == {"E1001", "E1002", "E1003", "E1004"}
    q = json.loads((out / "quarantine" / "bad-feed" / "PR-E1001-bad-feed.json").read_text(encoding="utf-8"))
    assert q["blocking_codes"] == ["Q006"]
    assert q["fallback"]["action"] == "USE_LAST_KNOWN_GOOD"                   # E1001 passed in the earlier run
    q4 = json.loads((out / "quarantine" / "bad-feed" / "PR-E1004-bad-feed.json").read_text(encoding="utf-8"))
    assert q4["fallback"]["action"] == "HOLD_AND_REQUEST_FIX"                 # E1004 never had a good record


def test_rerunning_the_same_run_id_does_not_duplicate_rows(tmp_path, cfg):
    out = tmp_path / "lake"
    for _ in range(2):
        orchestrator.run_pipeline("same", ROOT / "data" / "synthetic", out, cfg, log_path=tmp_path / "a.jsonl",
                      reports_dir=tmp_path / "r")
    o = OlapStore(out / "olap")
    assert o.query("SELECT COUNT(*) FROM dim_employee")[0][0] == 3
    assert o.query("SELECT COUNT(*) FROM fact_quality")[0][0] == 4
    o.close()


def test_a_bad_catalogue_item_does_not_stop_the_run(tmp_path, cfg):
    src = tmp_path / "syn"
    shutil.copytree(ROOT / "data" / "synthetic", src)
    mods = json.loads((src / "catalogue" / "modules.json").read_text(encoding="utf-8"))
    mods[0]["prerequisites"] = ["M-SPRING-DEEP"]                              # creates a loop
    (src / "catalogue" / "modules.json").write_text(json.dumps(mods), encoding="utf-8")
    s = orchestrator.run_pipeline("cat", src, tmp_path / "lake", cfg, log_path=tmp_path / "a.jsonl", reports_dir=tmp_path / "r")
    assert s["passed"] == ["E1001", "E1002", "E1003"]
    cat = json.loads((tmp_path / "lake" / "silver" / "catalogue.json").read_text(encoding="utf-8"))
    assert {i["item"] for i in cat["issues"]} >= {"M-JAVA-ADV", "M-SPRING-DEEP", "M-SYSDESIGN"}
    assert len(cat["modules"]) == 7        # the loop (2) plus System design, which needs Spring


def test_erasure_removes_a_person_from_every_layer(tmp_path, cfg):
    out = tmp_path / "lake"
    log = tmp_path / "a.jsonl"
    orchestrator.run_pipeline("era", ROOT / "data" / "synthetic", out, cfg, log_path=log, reports_dir=tmp_path / "r")
    audit = AuditLog(log, "era")
    silver, quar = SilverStore(out / "silver"), QuarantineStore(out / "quarantine")
    olap, oltp = OlapStore(out / "olap"), OltpStore(out / "oltp")
    vec = VectorStore.load(out / "vector" / "store.joblib")

    counts = erase_employee("E1001", silver=silver, quarantine=quar, olap=olap, oltp=oltp, vector=vec,
                            bronze_dir=out / "bronze", audit=audit, requested_by="hr_admin")
    assert counts["silver_records"] >= 2 and counts["olap_rows"] > 0 and counts["vector_docs"] == 5
    assert counts["bronze_folders"] == 1 and counts["oltp_rows"] == 3      # state, plan and its timeline version

    assert silver.latest("E1001") is None
    assert olap.query("SELECT COUNT(*) FROM dim_employee WHERE employee_id='E1001'")[0][0] == 0
    assert oltp.con.execute("SELECT COUNT(*) FROM employee_state WHERE employee_id='E1001'").fetchone()[0] == 0
    assert oltp.con.execute("SELECT COUNT(*) FROM active_plans WHERE employee_id='E1001'").fetchone()[0] == 0
    assert oltp.con.execute("SELECT COUNT(*) FROM timeline_versions WHERE plan_id='PLAN-E1001'").fetchone()[0] == 0
    assert not any(d["meta"].get("employee_id") == "E1001" for d in vec.docs)
    assert not list((out / "bronze" / "era" / "employees").glob("E1001_*"))
    assert "E1001" not in (out / "bronze" / "era" / "_manifest.jsonl").read_text(encoding="utf-8")
    assert silver.latest("E1002") is not None                                  # others untouched

    last = audit_events(log)[-1]
    assert last["event"] == "erasure_done" and last["detail"]["requested_by"] == "hr_admin"
    olap.close()
    oltp.close()


def test_a_bad_schedule_row_is_rejected_not_fatal(tmp_path, cfg):
    src = tmp_path / "syn"
    shutil.copytree(ROOT / "data" / "synthetic", src)
    feed = src / "schedule" / "leave_shift_feed.csv"
    rows = feed.read_text(encoding="utf-8").splitlines()
    rows.append("E1003,capacity,2026-12-08,2027-01-01,six,HRMS,2026-12-09")    # hours is not a number
    feed.write_text("\n".join(rows) + "\n", encoding="utf-8")
    log = tmp_path / "a.jsonl"
    s = orchestrator.run_pipeline("row", src, tmp_path / "lake", cfg, log_path=log, reports_dir=tmp_path / "r")
    assert s["passed"] == ["E1001", "E1002", "E1003"]             # E1003 still has its good rows
    rejected = [e for e in audit_events(log) if e["event"] == "schedule_rows_rejected"]
    assert rejected[0]["detail"] == {"source": "leave_shift_feed", "rows": [len(rows)]}


def test_a_wrongly_shaped_file_quarantines_only_that_employee(tmp_path, cfg):
    src = tmp_path / "syn"
    shutil.copytree(ROOT / "data" / "synthetic", src)
    (src / "employees" / "E1001_new_hire" / "interview_feedback.json").write_text("[1, 2]", encoding="utf-8")
    s = orchestrator.run_pipeline("shape", src, tmp_path / "lake", cfg, log_path=tmp_path / "a.jsonl",
                                  reports_dir=tmp_path / "r")
    assert s["results"]["E1001"]["status"] == "QUARANTINE" and "Q001" in s["results"]["E1001"]["blocking"]
    assert s["passed"] == ["E1002", "E1003"]
