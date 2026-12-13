"""Operational storage for plans and timelines (the active_plans and timeline_versions tables in the OLTP file).

active_plans holds the current plan of an employee (one row, replaced on regeneration, `version` = plan revision).
timeline_versions keeps every timeline version with its diff, so any earlier timeline can be read back or restored.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from storage.oltp import SCHEMA


class PlanError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PlanStore:
    def __init__(self, base):
        base = Path(base)
        base.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(base / "operational.sqlite"))
        for s in SCHEMA:
            self.con.execute(s)
        self.con.commit()

    def close(self):
        self.con.close()

    def get_plan(self, employee_id):
        row = self.con.execute("SELECT plan_json FROM active_plans WHERE employee_id = ?", (employee_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def next_revision(self, employee_id):
        row = self.con.execute("SELECT MAX(version) FROM active_plans WHERE employee_id = ?", (employee_id,)).fetchone()
        return (row[0] or 0) + 1

    def save_plan(self, plan):
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO active_plans VALUES (?,?,?,?,?,?)",
                             (plan["plan_id"], plan["employee_id"], plan["revision"], plan["status"],
                              json.dumps(plan, ensure_ascii=False), _now()))

    def add_timeline(self, plan_id, payload):
        """Append a timeline version. payload: {"timeline", "diff", "trigger"}. Returns the new version number."""
        with self.con:
            row = self.con.execute("SELECT MAX(version) FROM timeline_versions WHERE plan_id = ?", (plan_id,)).fetchone()
            version = (row[0] or 0) + 1
            self.con.execute("INSERT INTO timeline_versions VALUES (?,?,?,?,?)",
                             (f"{plan_id}-t{version}", plan_id, version, json.dumps(payload, ensure_ascii=False), _now()))
        return version

    def timeline_history(self, plan_id):
        rows = self.con.execute("SELECT version, diff_json, created_at FROM timeline_versions "
                                "WHERE plan_id = ? ORDER BY version", (plan_id,)).fetchall()
        return [{"version": v, "created_at": at, **json.loads(js)} for v, js, at in rows]

    def latest_timeline(self, plan_id):
        history = self.timeline_history(plan_id)
        return history[-1] if history else None

    def approve(self, employee_id, approver_id, role):
        """Record one human approval. The plan is APPROVED only when every required role has approved."""
        plan = self.get_plan(employee_id)
        if plan is None:
            raise PlanError(f"no plan for {employee_id}")
        review = plan["review"]
        if role not in review["required_approvals"]:
            raise PlanError(f"role {role!r} cannot approve a {plan['case_type']} plan")
        if approver_id == employee_id:
            raise PlanError("an employee cannot approve their own plan")
        if all(a["role"] != role for a in review["approvals"]):
            review["approvals"].append({"role": role, "approver_id": approver_id, "at": _now()})
        done = {a["role"] for a in review["approvals"]}
        plan["status"] = "APPROVED" if done >= set(review["required_approvals"]) else "PENDING_REVIEW"
        self.save_plan(plan)
        return plan
