# Feature vector contract

Produced by the `feature_engineering` stage. Later stages (plan and evaluation, schedule listener, versioning) read features through `FeatureService` or `FeatureStore`, never by recomputing them.

## Where it lives

`data_lake/features/feature_store.sqlite`

| Table | Key | Content |
|---|---|---|
| `feat_offline` | `employee_id, as_of, feature, run_id` | Every computed value, for point-in-time reads |
| `feat_online` | `employee_id, feature` | Latest value per feature |
| `feat_registry` | `run_id` | Registry version and fingerprint used by the run |

`value` is JSON text (number, list of strings, or `null`). `feature_version` is the version of the feature definition that produced it.

## Reading

```python
from feature_engineering.service import FeatureService
svc = FeatureService(lake_path)
svc.get_online("E1001")             # {"as_of", "run_id", "features", "versions", "stale_features"}
svc.get_offline("E1001", "2026-12-10")  # latest vector computed on or before that date
svc.compute("E1001", as_of, schedule_override=new_schedule)  # on demand, nothing stored
svc.refresh("E1001", as_of, run_id, schedule_override=new_schedule)  # recompute and store (scheduleevent)
svc.training_set([("E1001", "2026-12-10"), ("E1002", "2026-11-01")])  # point-in-time rows; features is None if nothing existed by then
svc.skew_report("E1001")            # [] when the stored vector equals a fresh computation
```

A non-empty `stale_features` means the registry changed after the vector was stored; recompute before use.

## Vector

27 features, the same keys for every case. A feature that does not apply to the case is `null`. Names, types, formulas, sources and safeguards are in `documentation/design/feature_store.md` (generated from `feature_engineering/registry.yaml`)

## Rules for consumers

- Do not read the `committee_inputs`, outcome or score fields from Silver to build more features. Add a feature to the registry instead, so the leakage and fairness checks apply.
- Use `leave_blind` features for any fit or readiness decision. `capacity_only` features answer "when can they learn", never "are they suited". They may drive scheduling and nothing else: never ranking, fit, readiness or selection.
- Quarantined employees have no new vector. Their previous online vector, if any, is the last known good one.
- Erasure: `erase_employee(..., features=FeatureStore(...))` removes both tables for the employee.

## Per-run report

`reports/feature_vectors_<run_id>.json`: registry version and fingerprint, skew check result per employee, each vector, and the leakage guard counts (items dropped by the point-in-time filter, forbidden fields blocked.). Sample: `documentation\sample_outputs\feature_vectors_sample-run.json`.