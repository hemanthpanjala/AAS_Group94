import json

from common.audit import AuditLog
from governance.rbac import AccessController

from conftest import audit_events


def ctl(policy, tmp_path):
    return AccessController(policy, AuditLog(tmp_path / "access.jsonl", "t"))


def test_employee_cannot_see_interview_feedback(promotion, new_hire, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(new_hire, "employee", requester_id="E1001")
    assert v["allowed"] and "interview_feedback" not in v["sections"]
    assert "interview_feedback" in v["denied"]


def test_employee_sees_only_own_record(new_hire, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(new_hire, "employee", requester_id="E9999")
    assert v["allowed"] is False and v["sections"] == {}


def test_employee_gets_a_summary_of_360_feedback(promotion, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(promotion, "employee", requester_id="E1002")
    s = v["sections"]["feedback_360"]
    assert "feedback_360" in v["summarised"] and "average_ratings" in s
    assert "comments" not in json.dumps(s) and "reviewer_role" not in json.dumps(s)


def test_committee_inputs_hidden_from_employee_and_ld(promotion, rbac_policy, tmp_path):
    c = ctl(rbac_policy, tmp_path)
    assert "committee_inputs" not in c.view(promotion, "employee", "E1002")["sections"]
    assert "committee_inputs" not in c.view(promotion, "ld_partner")["sections"]


def test_manager_sees_committee_decision_but_not_the_notes(promotion, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(promotion, "manager", requester_id=promotion["manager_id"])
    assert v["sections"]["committee_inputs"] == {"recommendation": promotion["committee_inputs"]["recommendation"]}


def test_manager_scope_is_direct_reports_only(new_hire, rbac_policy, tmp_path):
    c = ctl(rbac_policy, tmp_path)
    assert c.view(new_hire, "manager", requester_id=new_hire["manager_id"])["allowed"]
    assert not c.view(new_hire, "manager", requester_id="M9999")["allowed"]


def test_manager_sees_interview_notes_of_own_hire(new_hire, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(new_hire, "manager", requester_id=new_hire["manager_id"])
    assert "comments" in json.dumps(v["sections"]["interview_feedback"])


def test_ld_partner_gets_ratings_without_comments(new_hire, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(new_hire, "ld_partner")
    s = json.dumps(v["sections"]["interview_feedback"])
    assert "skill_ratings" in s and "comments" not in s and "INT-A" not in s


def test_calendar_titles_are_hidden_from_everyone_but_owner_and_hr(new_hire, rbac_policy, tmp_path):
    c = ctl(rbac_policy, tmp_path)
    title = new_hire["schedule"]["calendar"][0]["title"]
    for role, rid in (("manager", new_hire["manager_id"]), ("ld_partner", None)):
        s = c.view(new_hire, role, requester_id=rid)["sections"]["schedule"]
        assert title not in json.dumps(s) and "busy_windows" in s
    assert title in json.dumps(c.view(new_hire, "employee", "E1001")["sections"]["schedule"])
    assert title in json.dumps(c.view(new_hire, "hr_admin")["sections"]["schedule"])


def test_sme_assessor_sees_skills_only(new_hire, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(new_hire, "sme_assessor")
    assert set(v["sections"]) <= {"profile_basics", "skills_current", "poc_brief"}
    assert "schedule" in v["denied"] and "interview_feedback" in v["denied"]


def test_unknown_role_gets_nothing(new_hire, rbac_policy, tmp_path):
    v = ctl(rbac_policy, tmp_path).view(new_hire, "intern")
    assert v["allowed"] is False and v["sections"] == {}


def test_every_access_is_logged_without_the_data(new_hire, rbac_policy, tmp_path):
    c = ctl(rbac_policy, tmp_path)
    c.view(new_hire, "manager", requester_id=new_hire["manager_id"])
    c.view(new_hire, "intern")
    ev = audit_events(tmp_path / "access.jsonl")
    assert [e["status"] for e in ev] == ["ok", "denied"]
    raw = (tmp_path / "access.jsonl").read_text(encoding="utf-8")
    assert "Good problem solving" not in raw and "Jenkins" not in raw
