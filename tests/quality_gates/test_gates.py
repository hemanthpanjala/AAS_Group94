"""Each quality rule is tested on its own by breaking one thing in a good record."""
import json

from quality_gates import gates
from governance.pii import mask_structure


def check(rec, catalogue, as_of, cfg, lkg=None):
    return gates.evaluate(rec, catalogue, as_of, cfg, lkg)


def codes(res):
    return res.blocking_codes


# ---- good records pass
def test_the_three_valid_cases_pass(new_hire, promotion, poc, catalogue, as_of, cfg):
    for rec in (new_hire, promotion, poc):
        res = check(rec, catalogue, as_of, cfg)
        assert res.status in ("PASS", "PASS_WITH_WARNINGS"), (rec["employee_id"], res.issues)
        assert res.blocking_codes == []


# ---- Q001 schema and mandatory fields
def test_missing_manager_is_a_schema_failure(new_hire, catalogue, as_of, cfg):
    del new_hire["manager_id"]
    res = check(new_hire, catalogue, as_of, cfg)
    assert res.status == "QUARANTINE" and "Q001" in codes(res)
    assert any(i["field"] == "manager_id" for i in res.issues)


def test_empty_skills_fail(new_hire, catalogue, as_of, cfg):
    new_hire["skills_current"] = []
    assert "Q001" in codes(check(new_hire, catalogue, as_of, cfg))


def test_new_hire_without_week1_notes_fails(new_hire, catalogue, as_of, cfg):
    new_hire["week1_notes"] = None
    res = check(new_hire, catalogue, as_of, cfg)
    assert "Q001" in codes(res)


def test_poc_without_brief_fails(poc, catalogue, as_of, cfg):
    poc["poc_brief"] = None
    assert "Q001" in codes(check(poc, catalogue, as_of, cfg))


def test_bad_employee_id_fails(new_hire, catalogue, as_of, cfg):
    new_hire["employee_id"] = "X12"
    assert "Q001" in codes(check(new_hire, catalogue, as_of, cfg))


# ---- JD and rubric versions
def test_missing_jd_version(new_hire, catalogue, as_of, cfg):
    new_hire["jd_ref"]["version"] = None
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q002"]


def test_outdated_jd_version(new_hire, catalogue, as_of, cfg):
    new_hire["jd_ref"]["version"] = 2
    res = check(new_hire, catalogue, as_of, cfg)
    assert codes(res) == ["Q003"]
    assert "current is v3" in res.issues[0]["message"]


def test_unknown_jd_is_a_reference_error(new_hire, catalogue, as_of, cfg):
    new_hire["jd_ref"] = {"jd_id": "JD-XX-99", "version": 1}
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q010"]


def test_outdated_target_jd_is_caught_too(promotion, catalogue, as_of, cfg):
    promotion["target_jd_ref"]["version"] = 1
    assert "Q003" in codes(check(promotion, catalogue, as_of, cfg))


def test_outdated_rubric_version(new_hire, catalogue, as_of, cfg):
    new_hire["rubric_ref"]["version"] = 1
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q004"]


def test_missing_rubric_version(new_hire, catalogue, as_of, cfg):
    new_hire["rubric_ref"]["version"] = None
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q004"]


# ---- conflicting feedback
def test_sharp_conflict_in_interview_ratings(new_hire, catalogue, as_of, cfg):
    new_hire["interview_feedback"]["interviewers"][0]["skill_ratings"]["Kafka"] = 5
    new_hire["interview_feedback"]["interviewers"][1]["skill_ratings"]["Kafka"] = 1
    res = check(new_hire, catalogue, as_of, cfg)
    assert codes(res) == ["Q005"] and "Kafka" in res.issues[0]["field"]


def test_small_disagreement_is_fine(new_hire, catalogue, as_of, cfg):
    new_hire["interview_feedback"]["interviewers"][0]["skill_ratings"]["Kafka"] = 4
    new_hire["interview_feedback"]["interviewers"][1]["skill_ratings"]["Kafka"] = 2     # gap of 2
    assert check(new_hire, catalogue, as_of, cfg).blocking_codes == []


def test_conflict_in_360_feedback(promotion, catalogue, as_of, cfg):
    promotion["feedback_360"][0]["ratings"]["Mentoring"] = 1
    promotion["feedback_360"][1]["ratings"]["Mentoring"] = 5
    assert "Q005" in codes(check(promotion, catalogue, as_of, cfg))


def test_conflict_messages_do_not_leak_comments(promotion, catalogue, as_of, cfg):
    promotion["feedback_360"][0]["ratings"]["Mentoring"] = 1
    promotion["feedback_360"][1]["ratings"]["Mentoring"] = 5
    res = check(promotion, catalogue, as_of, cfg)
    text = json.dumps(res.issues)
    assert "mentor" not in text.lower().replace("mentoring", "")


# ---- schedule feed
def test_missing_schedule_feed(new_hire, catalogue, as_of, cfg):
    new_hire["schedule"] = None
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q006"]


def test_empty_schedule_entries(new_hire, catalogue, as_of, cfg):
    new_hire["schedule"]["entries"] = []
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q006"]


def test_stale_schedule_feed(new_hire, catalogue, as_of, cfg):
    new_hire["schedule"]["feed_as_of"] = "2026-11-01"
    assert codes(check(new_hire, catalogue, as_of, cfg)) == ["Q006"]


# ---- contradictions
def test_promotion_to_the_same_role(promotion, catalogue, as_of, cfg):
    promotion["target_jd_ref"] = dict(promotion["jd_ref"])
    assert "Q008" in codes(check(promotion, catalogue, as_of, cfg))


def test_poc_ends_before_it_starts(poc, catalogue, as_of, cfg):
    poc["poc_brief"]["delivery_start"], poc["poc_brief"]["delivery_end"] = "2026-12-28", "2026-12-14"
    assert "Q008" in codes(check(poc, catalogue, as_of, cfg))


def test_impossible_experience(new_hire, catalogue, as_of, cfg):
    new_hire["experience_years"] = -2
    assert "Q008" in codes(check(new_hire, catalogue, as_of, cfg))


# ---- PII: masked, flagged, never blocking by itself
def test_pii_in_free_text_is_masked_and_flagged(new_hire, catalogue, as_of, cfg):
    new_hire["free_text"]["resume_summary"] = "Call me on 98765 43210, PAN ABCDE1234F"
    res = check(new_hire, catalogue, as_of, cfg)
    assert res.status == "PASS_WITH_WARNINGS" and res.warning_codes == ["Q007"]
    _, left_over = mask_structure(res.masked_record, skip_keys=gates.SYSTEM_KEYS)
    assert left_over == []                      # nothing personal is left after masking
    assert "98765 43210" not in json.dumps(res.masked_record)


def test_pii_in_nested_feedback_is_masked(new_hire, catalogue, as_of, cfg):
    new_hire["interview_feedback"]["interviewers"][0]["comments"] = "reach him at a.b@example.com"
    res = check(new_hire, catalogue, as_of, cfg)
    assert "a.b@example.com" not in json.dumps(res.masked_record)


# ---- the malformed demo case
def test_case4_is_quarantined_for_every_planted_fault(pipeline):
    r = pipeline["summary"]["results"]["E1004"]
    assert r["status"] == "QUARANTINE"
    assert set(r["blocking"]) == {"Q001", "Q002", "Q004", "Q005", "Q006", "Q008"}
    assert r["warnings"] == ["Q007"]


# ---- fallback routing
def test_fallback_holds_when_there_is_no_earlier_good_record(new_hire, catalogue, as_of, cfg):
    new_hire["schedule"] = None
    res = check(new_hire, catalogue, as_of, cfg, lkg=None)
    assert res.fallback["action"] == "HOLD_AND_REQUEST_FIX"
    assert res.fallback["route_to"] == ["hr_admin"]


def test_fallback_uses_last_known_good_when_one_exists(new_hire, catalogue, as_of, cfg):
    earlier = {"record_id": "PR-E1001-earlier"}
    new_hire["schedule"] = None
    res = check(new_hire, catalogue, as_of, cfg, lkg=earlier)
    assert res.fallback["action"] == "USE_LAST_KNOWN_GOOD"
    assert res.fallback["last_known_good_record"] == "PR-E1001-earlier"


def test_one_bad_record_does_not_affect_the_others(pipeline):
    s = pipeline["summary"]
    assert s["passed"] == ["E1001", "E1002", "E1003"] and s["quarantined"] == ["E1004"]


# ---- malformed sections are quarantined, never crash the gate
def test_section_with_the_wrong_shape_is_quarantined(new_hire, catalogue, as_of, cfg):
    new_hire["interview_feedback"] = [1, 2]            # a list where an object is expected
    res = check(new_hire, catalogue, as_of, cfg)
    assert res.status == "QUARANTINE" and "Q001" in codes(res)
    assert any("feedback_conflict check could not read" in i["message"] for i in res.issues)
