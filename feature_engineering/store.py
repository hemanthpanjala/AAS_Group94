
"""Unified feature store: one SQLite file with an offline and an online table.

feat_offline keeps every computed value per (employee, as_of, run), so training sets and audits can ask
"what was known on date X". feat_online keeps only the latest value per employee and feature, for low-latency reads.
Both tables are written in one transaction from the same vector, so they cannot drift apart.
"""
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS feat_offline (
    employee_id TEXT NOT NULL, as_of TEXT NOT NULL, feature TEXT NOT NULL,
    value TEXT NOT NULL, feature_version INTEGER NOT NULL, run_id TEXT NOT NULL,
    PRIMARY KEY (employee_id, as_of, feature, run_id)
);

CREATE TABLE IF NOT EXISTS feat_online (
    employee_id TEXT NOT NULL, feature TEXT NOT NULL, value TEXT NOT NULL,
    feature_version INTEGER NOT NULL, as_of TEXT NOT NULL, run_id TEXT NOT NULL,
    PRIMARY KEY (employee_id, feature)
);

CREATE TABLE IF NOT EXISTS feat_registry (
    run_id TEXT PRIMARY KEY, registry_version INTEGER NOT NULL, registry_fingerprint TEXT NOT NULL
);
"""

class FeatureStore:
    def __init__(self, base):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.path = self.base / "feature_store.sqlite"
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self):
        return sqlite3.connect(self.path)

    def write(self, run_id, as_of, employee_id, vector, versions):
        as_of = str(as_of)
        rows = [(
                employee_id, as_of, name, json.dumps(value), versions[name], run_id) for name, value in vector.items()]

        with self._conn() as c:
            c.executemany("INSERT OR REPLACE INTO feat_offline VALUES (?, ?, ?, ?, ?, ?)",rows)
            c.executemany("INSERT OR REPLACE INTO feat_online VALUES (?, ?, ?, ?, ?, ?)",
                [(e, f, v, ver, a, r) for e, a, f, v, ver, r in rows])

    def record_registry(self, run_id, registry):
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO feat_registry  VALUES (?, ?, ?)",
                (run_id, registry.version, registry.fingerprint))

    def get_online(self, employee_id):
        with self._conn() as c:
            rows = c.execute("SELECT feature, value, feature_version, as_of, run_id FROM feat_online WHERE employee_id = ?",
                (employee_id,)).fetchall()

        if not rows:
            return None

        return {
            "as_of": rows[0][3], "run_id": rows[0][4],
            "features": {f: json.loads(v) for f, v, _, _, _ in rows},
            "versions": {f: ver for f, _, ver, _, _ in rows}}

    def get_offline(self, employee_id, as_of):
        """Latest vector computed for a decision date on or before as_of (point-in-time retrieval)"""
        as_of = str(as_of)

        with self._conn() as c:
            rows = c.execute("SELECT feature, value, feature_version, as_of, run_id FROM feat_offline "
                    "WHERE employee_id = ? AND as_of = ( SELECT MAX(as_of) FROM feat_offline "
                    "WHERE employee_id = ? AND as_of <= ? ) "
                    "ORDER BY rowid",(employee_id, employee_id, as_of)).fetchall()
        if not rows:
            return None

        return {"as_of": rows[-1][3], "run_id": rows[-1][4],
            "features": {f: json.loads(v) for f, v, _, _, _ in rows},
            "versions": {f: ver for f, _, ver, _, _ in rows}}

    def employees(self):
        with self._conn() as c:
            return [ r[0] for r in c.execute("SELECT DISTINCT employee_id FROM feat_online ORDER BY employee_id")]

    def erase(self, employee_id):
        with self._conn() as c:
            n = c.execute("DELETE FROM feat_offline WHERE employee_id = ?",(employee_id,)).rowcount
            n += c.execute("DELETE FROM feat_online WHERE employee_id = ?",(employee_id,)).rowcount
        return n
