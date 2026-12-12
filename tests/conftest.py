import copy
import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.audit import AuditLog  # noqa: E402
from common.catalogue import Catalogue  # noqa: E402
from common.config import load_config, load_rbac  # noqa: E402
from ingestion.ingest import ingest_all  # noqa: E402
from orchestration import pipeline as orchestrator  # noqa: E402


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def as_of(cfg):
    return date.fromisoformat(cfg["as_of_date"])


@pytest.fixture(scope="session")
def rbac_policy():
    return load_rbac()


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory, cfg):
    """One full run into a temp folder, shared by the tests that only read the outputs."""
    base = tmp_path_factory.mktemp("lake")
    logs = tmp_path_factory.mktemp("logs") / "audit.jsonl"
    reports = tmp_path_factory.mktemp("reports")
    summary = orchestrator.run_pipeline("test-run", ROOT / "data" / "synthetic", base, cfg,
                            log_path=logs, reports_dir=reports, sleep=lambda s: None)
    return {"summary": summary, "lake": base, "log": logs, "reports": reports}


@pytest.fixture(scope="session")
def catalogue(tmp_path_factory, cfg):
    tmp = tmp_path_factory.mktemp("cat")
    audit = AuditLog(tmp / "a.jsonl", "cat")
    _, contents = ingest_all(cfg, "cat", ROOT / "data" / "synthetic", tmp / "bronze", audit)
    return Catalogue.from_contents(contents)


def load_silver(pipeline, emp):
    return json.loads((pipeline["lake"] / "silver" / "latest" / f"{emp}.json").read_text(encoding="utf-8"))


@pytest.fixture()
def new_hire(pipeline):
    return copy.deepcopy(load_silver(pipeline, "E1001"))


@pytest.fixture()
def promotion(pipeline):
    return copy.deepcopy(load_silver(pipeline, "E1002"))


@pytest.fixture()
def poc(pipeline):
    return copy.deepcopy(load_silver(pipeline, "E1003"))


def audit_events(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
