"""The object every pipeline stage receives. Stages read what earlier stages left in `state`."""
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from common.audit import AuditLog


@dataclass
class RunContext:
    run_id: str
    cfg: dict
    input_path: Path
    output_path: Path          # the data lake root (bronze, silver, olap, ...)
    audit: AuditLog
    reports_dir: Path
    as_of: date
    injector: object = None    # ingestion.readers.FailureInjector, used for the demo only
    sleep: Callable[[float], None] = time.sleep
    state: dict = field(default_factory=dict)   # hand-over between stages
