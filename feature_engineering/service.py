
"""Online access to features: compute on demand, read stored values, check them against a fresh computation.

compute() reads the latest Silver record and the catalogue snapshot from disk and calls the same
build_feature_vector the batch stage uses. The schedule event path passes schedule_override, so a leave
or shift change recomputes the capacity features without touching anything else.
"""

from datetime import date
from pathlib import Path

from common.jsonl import read_json
from feature_engineering.registry import load_registry
from feature_engineering.store import FeatureStore
from feature_engineering.transforms import CatalogueView, build_feature_vector
from storage.silver import SilverStore


class FeatureService:

    def __init__(self, lake_path, registry=None):
        self.lake = Path(lake_path)
        self.registry = registry or load_registry()
        self.silver = SilverStore(self.lake / "silver")
        self.store = FeatureStore(self.lake / "features")

    def _catalogue(self):
        return CatalogueView.from_snapshot(read_json(self.lake / "silver" / "catalogue.json"))

    def compute(self, employee_id, as_of, schedule_override=None):
        record = self.silver.latest(employee_id)
        if record is None:
            raise KeyError(f"no Silver record for {employee_id}")
        if schedule_override is not None:
            record = {**record, "schedule": schedule_override}

        return build_feature_vector(record, self._catalogue(), as_date(as_of), self.registry)

    def refresh(self, employee_id, as_of, run_id, schedule_override=None):
        vector, dropped = self.compute(employee_id, as_of, schedule_override)
        self.store.write(run_id, as_of, employee_id, vector, self.registry.versions())
        self.store.record_registry(run_id, self.registry)
        return vector, dropped

    def get_online(self, employee_id):
        """Stored vector plus a stale flag: true when a stored feature_version no longer matches the registry."""
        stored = self.store.get_online(employee_id)
        if stored is None:
            return None
        current = self.registry.versions()
        stored["stale_features"] = sorted(n for n, v in stored["versions"].items() if current.get(n) != v)
        stored["stale_features"] += sorted(set(current) - set(stored["versions"]))
        return stored

    def get_offline(self, employee_id, as_of):
        return self.store.get_offline(employee_id, as_date(as_of))

    def training_set(self, requests):
        """Point-in-time training rows. requests: (employee_id, decision date) pairs.

        Each row carries the latest vector computed on or before its decision date, or None when nothing
        had been computed by then. Nothing is back-filled, so a row never contains information from after its date.
        """
        rows = []
        for employee_id, as_of in requests:
            found = self.get_offline(employee_id, as_of)

            rows.append({"employee_id": employee_id, "decision_date": str(as_of),
                "as_of_used": found["as_of"] if found else None,
                "run_id": found["run_id"] if found else None,
                "features": found["features"] if found else None})

        return rows

    def skew_report(self, employee_id):
        """Compare the stored online vector with a fresh computation. Empty list means no skew."""
        stored = self.get_online(employee_id)
        if stored is None:
            return ["no stored vector"]
        fresh, _ = self.compute(employee_id, stored["as_of"])
        mismatched = [n for n in fresh if stored["features"].get(n) != fresh[n]]

        return mismatched + [f"stale:{n}" for n in stored["stale_features"]]


def as_date(value):
    return (value if isinstance(value, date) else date.fromisoformat(str(value)))
