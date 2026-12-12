"""Feature registry: loads registry.yaml, validates it, and fingerprints it.

The registry is the single definition of a feature. Validation enforces the leakage and fairness rules
statically, so a feature that reads a forbidden source or mixes schedule data into a fitment score
cannot be registered.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

REGISTRY_PATH = Path(__file__).with_name("registry.yaml")
CASES = {"new_hire", "promotion", "poc"}
GROUPS = {"fitment_gap", "schedule_capacity"}
FAIRNESS = {"leave_blind", "capacity_only"}
DTYPES = {"int", "float", "list[str]"}
LEAVE_SENSITIVE_SOURCES = {"schedule.leave_shift","schedule.calendar"}
REQUIRED_KEYS = {"name","group","applies_to","dtype","sources","formula","version","fairness","leakage"}


class RegistryError(ValueError):
    pass

@dataclass(frozen=True)
class Registry:
    version: int
    params: dict
    allowed_sources: dict
    forbidden_sources: tuple
    defaults: dict
    features: tuple
    fingerprint: str

    def names(self):
        return [f["name"] for f in self.features]

    def feature(self, name):
        for f in self.features:
            if f["name"] == name:
                return f
        raise KeyError(name)

    def versions(self):
        return {f["name"]: f["version"] for f in self.features}

    def allowed_roots(self):
        return set(self.allowed_sources)


def _fingerprint(raw):
    return hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _validate(raw):
    allowed = set(raw["allowed_sources"])
    forbidden = set(raw["forbidden_sources"])
    if allowed & forbidden:
        raise RegistryError(f"sources both allowed and forbidden: {sorted(allowed & forbidden)}")
    seen = set()
    for f in raw["features"]:
        missing = REQUIRED_KEYS - set(f)
        if missing:
            raise RegistryError(f"feature {f.get('name')!r} is missing {sorted(missing)}")
        name = f["name"]
        if name in seen:
            raise RegistryError(f"duplicate feature {name}")
        seen.add(name)
        if f["group"] not in GROUPS:
            raise RegistryError(f"{name}: unknown group {f['group']}")
        if f["dtype"] not in DTYPES:
            raise RegistryError(f"{name}: unknown dtype {f['dtype']}")
        if f["fairness"] not in FAIRNESS:
            raise RegistryError(f"{name}: unknown fairness flag {f['fairness']}")
        if not f["applies_to"] or set(f["applies_to"]) - CASES:
            raise RegistryError(f"{name}: applies_to must be a non-empty subset of {sorted(CASES)}")
        if not isinstance(f["version"], int) or f["version"] < 1:
            raise RegistryError(f"{name}: version must be a positive integer")
        for src in f["sources"]:
            root = src.split(".")[0]
            if root in forbidden or src in forbidden:
                raise RegistryError(f"{name}: reads forbidden source {src}")
            if root not in allowed:
                raise RegistryError(f"{name}: reads source {src} that is not on the allow-list")
        touches_leave = bool(set(f["sources"]) & LEAVE_SENSITIVE_SOURCES)
        if f["fairness"] == "leave_blind" and touches_leave:
            raise RegistryError(f"{name}: leave_blind feature reads leave, shift or calendar data")
        if f["fairness"] == "capacity_only" and not touches_leave:
            raise RegistryError(f"{name}: capacity_only feature does not read leave, shift or calendar data")
        if f["group"] == "fitment_gap" and f["fairness"] != "leave_blind":
            raise RegistryError(f"{name}: fitment and gap features must be leave_blind")


def load_registry(path=None):
    raw = yaml.safe_load(Path(path or REGISTRY_PATH).read_text(encoding="utf-8"))
    _validate(raw)
    return Registry(version=raw["registry_version"],params=raw["params"],
        allowed_sources=raw["allowed_sources"],forbidden_sources=tuple(raw["forbidden_sources"]),
        defaults=raw.get("defaults", {}),features=tuple(raw["features"]),
        fingerprint=_fingerprint(raw))