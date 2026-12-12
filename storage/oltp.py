"""OLTP layer (SQLite). This stage fills employee_state; active_plans and
timeline_versions are created empty for the plan and schedule engine."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS employee_state (
        employee_id TEXT PRIMARY KEY, case_type TEXT, gate_status TEXT,
        record_id TEXT, run_id TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS active_plans (
        plan_id TEXT PRIMARY KEY, employee_id TEXT, version INTEGER,
        status TEXT, plan_json TEXT, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS timeline_versions (
        timeline_id TEXT PRIMARY KEY, plan_id TEXT, version INTEGER,
        diff_json TEXT, created_at TEXT)""",
]


class OltpStore:
    def __init__(self, base):
        base = Path(base)
        base.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(base / "operational.sqlite"))
        for s in SCHEMA:
            self.con.execute(s)
        self.con.commit()

    def set_states(self, run_id, states):
        """states: (employee_id, case_type, gate_status, record_id) per employee, saved together."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.con:      # one transaction: all employees are updated or none are
            self.con.executemany("INSERT OR REPLACE INTO employee_state VALUES (?,?,?,?,?,?)",
                                 [(emp, case, status, rec, run_id, now) for emp, case, status, rec in states])

    def states(self):
        return self.con.execute(
            "SELECT employee_id, case_type, gate_status, record_id FROM employee_state ORDER BY employee_id").fetchall()

    def erase(self, employee_id):
        with self.con:
            # timelines link to employees only through plan_id
            sub = "SELECT plan_id FROM active_plans WHERE employee_id = ?"
            n = self.con.execute(f"SELECT COUNT(*) FROM timeline_versions WHERE plan_id IN ({sub})",
                                 (employee_id,)).fetchone()[0]
            self.con.execute(f"DELETE FROM timeline_versions WHERE plan_id IN ({sub})", (employee_id,))
            for t in ("employee_state", "active_plans"):
                n += self.con.execute(f"SELECT COUNT(*) FROM {t} WHERE employee_id = ?", (employee_id,)).fetchone()[0]
                self.con.execute(f"DELETE FROM {t} WHERE employee_id = ?", (employee_id,))
        return n

    def close(self):
        self.con.close()
