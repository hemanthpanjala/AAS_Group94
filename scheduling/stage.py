"""Scheduling stage: put every drafted plan on the calendar (timeline version 1)."""
from datetime import date

from feature_engineering.registry import load_registry
from learning_plan.store import PlanStore
from scheduling.scheduler import build_timeline, check_prerequisites, public_timeline

NAME = "scheduling"


def plan_items(plan):
    return [{"module_id": m["module_id"], "est_hours": m["est_hours"], "prerequisites": m["prerequisites"]}
            for m in plan["modules"]]


def poc_deadline(record):
    end = (record.get("poc_brief") or {}).get("delivery_end")
    return date.fromisoformat(end) if end else None


def run(ctx):
    st, audit = ctx.state, ctx.audit
    params = load_registry().params
    records = {r.employee_id: r.masked_record for r in st["results"] if r.status != "QUARANTINE"}
    store = PlanStore(ctx.output_path / "oltp")
    summary = {}

    for emp, plan in st.get("plans", {}).items():
        record = records[emp]
        sched = record.get("schedule")
        items = plan_items(plan)
        timeline = build_timeline(items, sched, sched, ctx.as_of, ctx.as_of, params,
                                  horizon_days=ctx.cfg.get("planning", {}).get("max_horizon_days", 365),
                                  deadline=poc_deadline(record))
        check_prerequisites(items, timeline)
        if sched is None:
            plan["warnings"].append("no schedule feed: modules are not dated")
        if timeline["unscheduled_modules"]:
            plan["warnings"].append(f"{len(timeline['unscheduled_modules'])} module(s) do not fit in the available capacity")
        if timeline["deadline_status"] == "AT_RISK":
            plan["warnings"].append("plan does not finish before the PoC delivery date")

        version = store.add_timeline(plan["plan_id"], {
            "timeline": timeline, "diff": None,
            "trigger": {"type": "initial_plan", "run_id": ctx.run_id}})
        plan["timeline_version"] = version
        plan["timeline"] = public_timeline(timeline)
        store.save_plan(plan)
        summary[emp] = {"modules": len(items), "finish_date": timeline["finish_date"],
                        "deadline_status": timeline["deadline_status"], "timeline_version": version}
        audit.log("scheduling", "timeline_created", employee_id=emp, plan_id=plan["plan_id"],
                  timeline_version=version, finish_date=timeline["finish_date"],
                  deadline_status=timeline["deadline_status"], unscheduled=len(timeline["unscheduled_modules"]))
    store.close()
    st["plan_summary"] = summary
    audit.log("scheduling", "stage_summary", timelines=len(summary))
