"""Plan stage: draft a learning plan with evaluation criteria for every employee that has features."""
from common.jsonl import write_json
from feature_engineering.registry import load_registry
from learning_plan.planner import build_plan
from learning_plan.store import PlanStore

NAME = "learning_plan"


def run(ctx):
    st, audit = ctx.state, ctx.audit
    catalogue = st["catalogue"]
    rubrics = list(catalogue.rubrics.values())
    registry_version = load_registry().version
    store = PlanStore(ctx.output_path / "oltp")

    plans = {}
    for res in st["results"]:
        emp = res.employee_id
        features = st.get("feature_vectors", {}).get(emp)
        if res.status == "QUARANTINE" or features is None:
            audit.log("learning_plan", "plan_skipped", status="warn", employee_id=emp,
                      reason="quarantined" if res.status == "QUARANTINE" else "no feature vector")
            continue
        try:
            plan = build_plan(res.masked_record, features, catalogue.modules, rubrics, ctx.run_id, ctx.as_of,
                              registry_version, revision=store.next_revision(emp))
        except (KeyError, TypeError) as e:
            audit.log("learning_plan", "plan_failed", status="error", employee_id=emp, error=type(e).__name__)
            continue
        store.save_plan(plan)
        plans[emp] = plan
        audit.log("learning_plan", "plan_generated", employee_id=emp, plan_id=plan["plan_id"],
                  revision=plan["revision"], status=plan["status"], modules=len(plan["modules"]),
                  rubric_versions={m["module_id"]: m["evaluation"]["rubric_ref"]["version"]
                                   for m in plan["modules"] if m["evaluation"]},
                  warnings=len(plan["warnings"]))
    store.close()

    st["plans"] = plans
    write_json(ctx.reports_dir / f"plans_{ctx.run_id}.json", {"run_id": ctx.run_id, "plans": plans})
    audit.log("learning_plan", "stage_summary", plans=len(plans))
