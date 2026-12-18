"""Small demo UI. No extra packages needed.

    python demo/ui/server.py          then open http://localhost:8000

It only shows what the pipeline already wrote and calls the existing code:
run_pipeline for runs, scheduling.events for schedule changes, governance.rbac for role views.
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.audit import AuditLog                     # noqa: E402
from common.config import load_config                 # noqa: E402
from governance.rbac import AccessController          # noqa: E402
from learning_plan.store import PlanStore             # noqa: E402
from orchestration.pipeline import run_pipeline       # noqa: E402
from scheduling.events import EventError, handle_event  # noqa: E402
from feature_engineering.store import FeatureStore    # noqa: E402
from storage.vector import VectorStore                # noqa: E402

CFG = load_config()
LAKE = ROOT / CFG["paths"]["lake"]
LOGS = ROOT / CFG["paths"]["logs"]
EVENTS = ROOT / "demo" / "events"
LOCK = threading.Lock()


def _json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def state():
    import sqlite3
    out = {"ready": False, "employees": [], "events": sorted(p.name for p in EVENTS.glob("*.json")),
           "roles": list(yaml.safe_load((ROOT / "config" / "rbac.yaml").read_text())["roles"])}
    olap = LAKE / "olap" / "analytics.sqlite"
    if not olap.exists():
        return out
    con = sqlite3.connect(str(olap))
    rows = con.execute("SELECT run_id, employee_id, status, blocking_codes, warning_codes FROM fact_quality "
                       "ORDER BY rowid").fetchall()
    con.close()
    if not rows:
        return out
    run_id = rows[-1][0]
    plans = PlanStore(LAKE / "oltp")
    try:
        for r in [x for x in rows if x[0] == run_id]:
            emp = {"employee_id": r[1], "status": r[2],
                   "blocking": [c for c in r[3].split(",") if c], "warnings": [c for c in r[4].split(",") if c]}
            if r[2] == "QUARANTINE":
                q = _json(LAKE / "quarantine" / run_id / f"PR-{r[1]}-{run_id}.json")
                emp["quarantine"] = q
            plan = plans.get_plan(r[1])
            if plan:
                hist = plans.timeline_history(plan["plan_id"])
                emp["plan"] = plan
                emp["timelines"] = [{"version": h["version"], "trigger": h.get("trigger"), "diff": h.get("diff"),
                                     "timeline": {k: v for k, v in h["timeline"].items() if k != "schedule_basis"}}
                                    for h in hist]
            out["employees"].append(emp)
    finally:
        plans.close()
    out["ready"] = True
    out["run_id"] = run_id
    return out


def pipeline_info():
    """Ingestion and storage facts for the page, read from what the run wrote."""
    import sqlite3
    from collections import Counter
    info = {"ready": False}
    mans = sorted((LAKE / "bronze").glob("*/_manifest.jsonl")) if (LAKE / "bronze").exists() else []
    if not mans:
        return info
    rows = [json.loads(l) for l in mans[-1].read_text(encoding="utf-8").splitlines() if l.strip()]
    info["ready"] = True
    info["sources"] = len(rows)
    info["by_category"] = dict(Counter(r.get("category") for r in rows))
    info["by_format"] = dict(Counter(r.get("format") for r in rows))
    info["failed"] = [r.get("source_id") for r in rows if r.get("status") == "failed"]
    events = []
    p = LOGS / "pipeline_audit.jsonl"
    if p.exists():
        events = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    info["audit_total"] = len(events)
    info["audit_by_stage"] = dict(Counter(e["stage"] for e in events))
    info["audit_notable"] = [{"ts": e["ts"][11:19], "stage": e["stage"], "event": e["event"], "detail": e.get("detail")}
                             for e in events if e["event"].startswith("read_") or e["event"].endswith("failed")
                             or e["event"] in ("record_evaluated", "adhoc_evaluated", "retention_applied")][:60]
    info["audit_tail"] = [{"ts": e["ts"][11:19], "stage": e["stage"], "event": e["event"], "status": e["status"]}
                          for e in events[-25:]]
    layers = {}
    olap = LAKE / "olap" / "analytics.sqlite"
    if olap.exists():
        con = sqlite3.connect(str(olap))
        layers["OLAP"] = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                          for t in ("dim_employee", "dim_jd", "fact_skill", "fact_week1_delta", "fact_adhoc_link", "fact_quality")}
        con.close()
    oltp = LAKE / "oltp" / "operational.sqlite"
    if oltp.exists():
        con = sqlite3.connect(str(oltp))
        layers["OLTP"] = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                          for t in ("employee_state", "active_plans", "timeline_versions")}
        con.close()
    try:
        vs = VectorStore.load(LAKE / "vector" / "store.joblib")
        layers["Vector store"] = {"documents": len(vs.docs)}
    except Exception:
        pass
    layers["Silver"] = {"latest records": len(list((LAKE / "silver" / "latest").glob("*.json")))}
    layers["Quarantine"] = {"records": len(list((LAKE / "quarantine").glob("*/*.json")))}
    info["layers"] = layers
    return info


def feature_info():
    fs = FeatureStore(LAKE / "features")
    out = {}
    for emp in fs.employees():
        out[emp] = fs.get_online(emp)
    files = sorted((ROOT / "reports").glob("feature_vectors_*.json"), key=lambda p: p.stat().st_mtime)
    skew = _json(files[-1], {}) if files else {}
    return {"employees": out, "skew_check": skew.get("skew_check"), "registry_version": skew.get("registry_version")}


def do_search(q):
    vs = VectorStore.load(LAKE / "vector" / "store.joblib")
    res = vs.search(q, k=5)
    for r in res:
        d = next((x for x in vs.docs if x["doc_id"] == r["doc_id"]), {})
        r["text"] = (d.get("text") or "")[:240]
        r["meta"] = d.get("meta")
    return res


def versioning_info():
    d = ROOT / "reports" / "versioning"
    out = {"ready": False}
    runs = sorted(d.glob("run_*.json"), key=lambda p: p.stat().st_mtime) if d.exists() else []
    if not runs:
        return out
    rec = _json(runs[-1], {})
    lineage = []
    lp = d / "lineage.jsonl"
    if lp.exists():
        lineage = [json.loads(l) for l in lp.read_text(encoding="utf-8").splitlines() if l.strip()]
    files = rec.get("data_files", [])
    out.update({"ready": True, "run_id": rec.get("run_id"), "timestamp": rec.get("timestamp"),
                "pipeline_version": rec.get("pipeline_version"), "as_of": rec.get("as_of"),
                "source_count": rec.get("source_count"), "passed": rec.get("passed_count"),
                "quarantined": rec.get("quarantined_count"), "baseline_status": rec.get("baseline_status"),
                "drift": rec.get("drift", []), "file_count": len(files),
                "files_sample": [{"path": f["path"], "sha256": f["sha256"][:12], "size": f["size_bytes"]} for f in files[:8]],
                "lineage": lineage[-8:]})
    return out


def do_run(mode):
    import shutil
    from datetime import datetime, timezone
    with LOCK:
        shutil.rmtree(LAKE, ignore_errors=True)
        (LOGS / "pipeline_audit.jsonl").unlink(missing_ok=True)
        run_id = datetime.now(timezone.utc).strftime("run-%H%M%S")
        s = run_pipeline(run_id, ROOT / CFG["paths"]["synthetic"], LAKE, CFG, inject=mode)
    return {"run_id": s["run_id"], "failed_sources": s["failed_sources"]}


def do_event(employee, event_file):
    path = EVENTS / Path(event_file).name           # only files from demo/events
    event = json.loads(path.read_text(encoding="utf-8"))
    audit = AuditLog(LOGS / "pipeline_audit.jsonl", f"evt-{event.get('event_id', 'unknown')}")
    with LOCK:
        try:
            r = handle_event(LAKE, employee, event, audit, cfg=CFG)
        except EventError as e:
            return {"error": str(e)}
    return {"timeline_version": r["timeline_version"], "duplicate": r["duplicate"], "diff": r["diff"],
            "elapsed_ms": r["elapsed_ms"]}


def do_view(employee, role, requester):
    record = _json(LAKE / "silver" / "latest" / f"{employee}.json")
    if record is None:
        return {"error": f"no Silver record for {employee} (it may be quarantined)"}
    policy = yaml.safe_load((ROOT / "config" / "rbac.yaml").read_text())
    ac = AccessController(policy, AuditLog(LOGS / "pipeline_audit.jsonl", "ui-view"))
    return ac.view(record, role, requester_id=requester or None)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self._send(200, (Path(__file__).parent / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/state":
                return self._send(200, state())
            if u.path == "/api/pipeline":
                return self._send(200, pipeline_info())
            if u.path == "/api/versioning":
                return self._send(200, versioning_info())
            if u.path == "/api/features":
                return self._send(200, feature_info())
            if u.path == "/api/search":
                return self._send(200, do_search(q.get("q", "")))
            if u.path == "/api/view":
                return self._send(200, do_view(q.get("employee", ""), q.get("role", ""), q.get("requester", "")))
        except Exception as e:                       # show the problem in the page instead of a blank screen
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        try:
            if self.path == "/api/run":
                mode = body.get("mode", "none")
                if mode not in ("none", "transient", "permanent"):
                    return self._send(400, {"error": "bad mode"})
                return self._send(200, do_run(mode))
            if self.path == "/api/event":
                return self._send(200, do_event(body.get("employee", ""), body.get("event", "")))
        except Exception as e:
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"Demo UI on http://localhost:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
