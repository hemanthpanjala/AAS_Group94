"""Read a source file once and parse it by file type, plus a way to simulate flaky sources."""
import csv
import io
import json
from pathlib import Path

from common.retry import TransientSourceError


class FailureInjector:
    """Makes chosen sources fail a set number of times (used to show retries in the logs).

    plan = {"leave_shift_feed": 2}  -> any source whose id contains that text fails twice.
    """

    def __init__(self, plan=None):
        self.remaining = dict(plan or {})

    def maybe_fail(self, source_id):
        for key, left in self.remaining.items():
            if key in source_id and left > 0:
                self.remaining[key] = left - 1
                raise TransientSourceError(f"simulated timeout reading {source_id}")


def _text(raw: bytes) -> str:
    return raw.decode("utf-8-sig")      # files saved on Windows often start with a BOM


PARSERS = {
    ".txt": _text,
    ".md": _text,
    ".json": lambda raw: json.loads(_text(raw)),
    ".csv": lambda raw: list(csv.DictReader(io.StringIO(_text(raw), newline=""))),
}


def read_source(path, source_id, injector=None):
    """Return (raw bytes, parsed content). The parsed content always comes from exactly
    these bytes, so the hash and the Bronze copy match what the pipeline used."""
    path = Path(path)
    parse = PARSERS.get(path.suffix.lower())
    if parse is None:
        raise ValueError(f"no reader for file type {path.suffix}")
    if injector:
        injector.maybe_fail(source_id)
    raw = path.read_bytes()
    return raw, parse(raw)
