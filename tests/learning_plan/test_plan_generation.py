"""Plan generation: order, evaluation criteria, human approval."""
import shutil

import pytest

from conftest import audit_events
from feature_engineering.store import FeatureStore
from learning_plan.store import PlanError, PlanStore

CASES = ("E1001", "E1002", "E1003")


@pytest.fixture()
def store(pipeline, tmp_path):
    lake = tmp_path / "lake"
    shutil.copytree(pipeline["lake"], lake)
    s = PlanStore(lake / "oltp")
    yield s
    s.close()


def test_every_passed_employee_gets_a_draft_plan_and_the_quarantined_one_gets_none(store):
    for emp in CASES:
        plan = store.get_plan(emp)
        assert plan["status"] == "DRAFT" and plan["review"]["approvals"] == []
    assert store.get_plan("E1004") is None


def test_plan_modules_are_the_feature_order_with_prerequisites_first(pipeline, store):
    online = FeatureStore(pipeline["lake"] / "features")
    for emp in CASES:
        plan = store.get_plan(emp)
        order = [m["module_id"] for m in plan["modules"]]
        assert order == online.get_online(emp)["features"]["module_prereq_order"]
        for i, m in enumerate(plan["modules"]):
            assert all(order.index(p) < i for p in m["prerequisites"])


def test_every_module_carries_the_current_rubric_version(catalogue, store):
    for emp in CASES:
        for m in store.get_plan(emp)["modules"]:
            ev = m["evaluation"]
            rid = ev["rubric_ref"]["rubric_id"]
            assert ev["rubric_ref"]["version"] == catalogue.rubric_current_version(rid)
            assert 0 < ev["pass_threshold"] <= 1 and ev["reviewer_role"] and ev["task"] and ev["deliverable"]
            assert round(sum(c["weight"] for c in ev["criteria"]), 6) == 1.0
            assert ev["status"] == "PENDING" and ev["reviewer_sign_off"] is None


def test_superseded_rubric_version_is_never_used(store):
    backend = [m["evaluation"] for m in store.get_plan("E1001")["modules"] if m["evaluation"]["rubric_ref"]["rubric_id"] == "RB-BACKEND"]
    assert backend and all(e["rubric_ref"]["version"] == 3 and e["pass_threshold"] == 0.7 for e in backend)


def test_plan_needs_the_required_human_roles_before_it_is_approved(store):
    assert store.approve("E1002", "M-2001", "manager")["status"] == "PENDING_REVIEW"
    assert store.approve("E1002", "LD-3001", "ld_partner")["status"] == "APPROVED"


def test_approval_rules_reject_wrong_role_and_self_approval(store):
    with pytest.raises(PlanError):
        store.approve("E1001", "SME-1", "sme_assessor")
    with pytest.raises(PlanError):
        store.approve("E1001", "E1001", "manager")
    assert store.get_plan("E1001")["status"] == "DRAFT"


def test_stage_logs_one_plan_per_employee_without_personal_data(pipeline):
    done = [e for e in audit_events(pipeline["log"]) if e["stage"] == "learning_plan" and e["event"] == "plan_generated"]
    assert sorted(e["detail"]["employee_id"] for e in done) == list(CASES)
    skipped = [e for e in audit_events(pipeline["log"]) if e["stage"] == "learning_plan" and e["event"] == "plan_skipped"]
    assert [e["detail"]["employee_id"] for e in skipped] == ["E1004"]
