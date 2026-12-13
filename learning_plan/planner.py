"""Plan generation: turn a feature vector into an ordered, prerequisite-aware learning plan with evaluation criteria.

The module list and its order come from the feature `module_prereq_order`, so there is one implementation of
"which modules and in what order" (feature_engineering.transforms.plan_modules). This file adds the reasons,
the evaluation criteria and the human review requirements. The plan only recommends: it never approves itself and
never decides promotion or probation.
"""
from learning_plan.rubrics import evaluation_for

REQUIRED_APPROVALS = {
    "new_hire": ["manager"],
    "promotion": ["manager", "ld_partner"],
    "poc": ["manager"],
}


def _norm(s):
    return str(s).strip().casefold()


def _reason(module, need_keys, dependents):
    covers = [s for s in module["skills"] if _norm(s) in need_keys]
    if covers:
        return {"kind": "covers_need", "skills": covers}
    return {"kind": "prerequisite", "needed_by": sorted(dependents.get(module["module_id"], []))}


def build_plan(record, features, modules, rubrics, run_id, as_of, registry_version, revision=1):
    """Return the plan dict for one employee. `modules` maps module_id to module, `rubrics` is a list."""
    order = features.get("module_prereq_order") or []
    need_keys = {_norm(s) for s in features.get("learning_need_skills") or []}
    warnings = []

    in_plan = set(order)
    dependents = {}
    for mid in order:
        for pre in modules[mid]["prerequisites"]:
            if pre in in_plan:
                dependents.setdefault(pre, []).append(mid)

    plan_modules = []
    for seq, mid in enumerate(order, start=1):
        m = modules[mid]
        evaluation, warn = evaluation_for(m, rubrics)
        if warn:
            warnings.append(warn)
        plan_modules.append({
            "seq": seq,
            "module_id": mid,
            "title": m["title"],
            "est_hours": m["est_hours"],
            "prerequisites": [p for p in m["prerequisites"] if p in in_plan],
            "reason": _reason(m, need_keys, dependents),
            "evaluation": evaluation,
        })

    if not order:
        warnings.append("no learning need identified for this employee")
    if features.get("uncovered_need_skills_count"):
        warnings.append(f"{features['uncovered_need_skills_count']} needed skill(s) have no module in the catalogue")

    case = record["case_type"]
    return {
        "plan_id": f"PLAN-{record['employee_id']}",
        "employee_id": record["employee_id"],
        "case_type": case,
        "revision": revision,
        "status": "DRAFT",
        "decision_scope": "learning recommendation only; promotion and probation decisions stay with humans",
        "review": {"required_approvals": REQUIRED_APPROVALS[case], "approvals": []},
        "generated_from": {"run_id": run_id, "as_of": str(as_of), "registry_version": registry_version},
        "total_hours": sum(m["est_hours"] for m in plan_modules),
        "modules": plan_modules,
        "warnings": warnings,
    }
