"""Evaluation criteria for a module: the current rubric version, turned into a task, a pass mark and a reviewer."""

TASKS = {
    "hands_on_task": ("Complete a hands-on task on '{title}'.",
                      "Working solution and a short walkthrough for the reviewer"),
    "design_review": ("Present a design for a scenario based on '{title}' and defend the trade-offs.",
                      "Design document and a review session"),
    "poc_demo": ("Demonstrate a working PoC component built with '{title}'.",
                 "Working demo and handover notes"),
}


def current_rubric(rubrics, rubric_id):
    """The newest rubric version whose status is 'current', or None. Superseded versions are never used."""
    live = [r for r in rubrics if r["rubric_id"] == rubric_id and r["status"] == "current"]
    return max(live, key=lambda r: r["version"]) if live else None


def evaluation_for(module, rubrics):
    """Evaluation block attached to a plan module. Returns (block, None) or (None, warning)."""
    rubric = current_rubric(rubrics, module["rubric_id"])
    if rubric is None:
        return None, f"no current rubric for {module['rubric_id']} (module {module['module_id']})"
    task, deliverable = TASKS.get(rubric["task_type"], TASKS["hands_on_task"])
    return {
        "rubric_ref": {"rubric_id": rubric["rubric_id"], "version": rubric["version"]},
        "task_type": rubric["task_type"],
        "task": task.format(title=module["title"]),
        "deliverable": deliverable,
        "criteria": [{"name": c["name"], "weight": c["weight"]} for c in rubric["criteria"]],
        "pass_threshold": rubric["pass_threshold"],
        "reviewer_role": rubric["reviewer_role"],
        "status": "PENDING",        # becomes PASSED or NOT_YET_PASSED only when the reviewer records a score
        "reviewer_sign_off": None,
    }, None
