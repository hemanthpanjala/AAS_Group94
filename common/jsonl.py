"""JSON and JSON-lines files, written atomically.

Each write goes to a temporary file that then replaces the target, so a run that crashes
half-way leaves the previous file intact instead of a truncated one.
"""
import json
import os
from pathlib import Path


def _replace(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_json(path, obj):
    _replace(path, json.dumps(obj, indent=2, ensure_ascii=False))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_jsonl(path, rows):
    _replace(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def read_jsonl(path):
    """Rows of a JSON-lines file; an absent file has no rows."""
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def remove_rows(path, drop):
    """Rewrite a JSON-lines file without the rows where drop(row) is true. Returns how many went."""
    rows = read_jsonl(path)
    keep = [r for r in rows if not drop(r)]
    if len(keep) != len(rows):
        write_jsonl(path, keep)
    return len(rows) - len(keep)
