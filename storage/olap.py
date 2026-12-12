"""OLAP layer: analytical tables (star-style facts and dimensions), stored in SQLite.

SQLite is a single file with no server, so the prototype runs anywhere. The SQL below
is plain, so it would carry over to a real warehouse later.
"""
import sqlite3
from pathlib import Path

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS dim_employee (
        run_id TEXT, employee_id TEXT, case_type TEXT, manager_id TEXT,
        experience_years INTEGER, jd_id TEXT, jd_version INTEGER)""",
    """CREATE TABLE IF NOT EXISTS dim_jd (
        jd_id TEXT, version INTEGER, role TEXT, level TEXT, status TEXT)""",
    """CREATE TABLE IF NOT EXISTS fact_skill (
        run_id TEXT, employee_id TEXT, skill TEXT, kind TEXT, avg_rating DOUBLE)""",
    """CREATE TABLE IF NOT EXISTS fact_week1_delta (
        run_id TEXT, employee_id TEXT, line_no INTEGER, delta_type TEXT,
        tools_not_in_jd TEXT, source_id TEXT)""",
    """CREATE TABLE IF NOT EXISTS fact_adhoc_link (
        run_id TEXT, employee_id TEXT, source_id TEXT, line_no INTEGER, kind TEXT,
        delta_type TEXT, tools_not_in_jd TEXT, signal_date TEXT, check_result TEXT)""",
    """CREATE TABLE IF NOT EXISTS fact_quality (
        run_id TEXT, record_id TEXT, employee_id TEXT, status TEXT,
        blocking_codes TEXT, warning_codes TEXT)""",
]
# tables with one set of rows per run (dim_jd is the current catalogue and is replaced whole)
RUN_TABLES = ("dim_employee", "fact_skill", "fact_week1_delta", "fact_adhoc_link", "fact_quality")


class OlapStore:
    def __init__(self, base):
        base = Path(base)
        base.mkdir(parents=True, exist_ok=True)
        self.kind = "sqlite"
        # autocommit mode: transactions are opened and closed explicitly below
        self.con = sqlite3.connect(str(base / "analytics.sqlite"), isolation_level=None)
        for stmt in SCHEMA:
            self.con.execute(stmt)

    def _in_transaction(self, work):
        self.con.execute("BEGIN TRANSACTION")
        try:
            result = work()
        except Exception:
            self.con.execute("ROLLBACK")
            raise
        self.con.execute("COMMIT")
        return result

    def load_run(self, run_id, rows_by_table):
        """Replace this run's rows and the JD dimension in one transaction, so a failure
        half-way leaves the previous load in place. Rows are tuples in table column order."""
        def work():
            for t in RUN_TABLES:
                self.con.execute(f"DELETE FROM {t} WHERE run_id = ?", [run_id])
            self.con.execute("DELETE FROM dim_jd")
            for table, rows in rows_by_table.items():
                if rows:
                    marks = ",".join("?" * len(rows[0]))
                    self.con.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
        self._in_transaction(work)

    def query(self, sql, params=()):
        return self.con.execute(sql, list(params)).fetchall()

    def erase(self, employee_id):
        def work():
            n = 0
            for t in RUN_TABLES:
                n += self.query(f"SELECT COUNT(*) FROM {t} WHERE employee_id = ?", [employee_id])[0][0]
                self.con.execute(f"DELETE FROM {t} WHERE employee_id = ?", [employee_id])
            return n
        return self._in_transaction(work)

    def close(self):
        self.con.close()
