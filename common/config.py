from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config(path=None):
    p = Path(path) if path else ROOT / "config" / "settings.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def load_rbac(path=None):
    p = Path(path) if path else ROOT / "config" / "rbac.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))
