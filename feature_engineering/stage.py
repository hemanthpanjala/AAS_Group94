"""Feature stage: compute features for every employee that passed the gates, load the feature store, and check for skew."""
from common.jsonl import write_json
from feature_engineering.registry import load_registry
from feature_engineering.service import FeatureService
from feature_engineering.store import FeatureStore
from feature_engineering.transforms import CatalogueView, build_feature_vector

NAME = "feature_engineering"


def run(ctx):
    st, audit = ctx.state, ctx.audit
    registry = load_registry()
    store = FeatureStore(ctx.output_path / "features")
    catalogue = CatalogueView.from_catalogue(st["catalogue"])
    versions = registry.versions()
    audit.log("feature_engineering", "registry_loaded", registry_version=registry.version,
            registry_fingerprint=registry.fingerprint, features=len(registry.features))

    vectors, report = {}, {}
    for res in st["results"]:
        emp = res.employee_id
        if res.status == "QUARANTINE":
            # The previous online vector (if any) stays; a record that failed the gates must not feed features.
            audit.log("feature_engineering", "employee_skipped", status="warn", employee_id=emp,
                reason="quarantined", fallback=(res.fallback or {}).get("action"))
            continue

        try:
            vector, dropped = build_feature_vector(res.masked_record, catalogue, ctx.as_of, registry)

        except Exception as e:
            audit.log("feature_engineering", "features_failed", status="error", employee_id=emp,
                error_type=type(e).__name__, message=str(e))
            continue

        store.write(ctx.run_id, ctx.as_of, emp, vector, versions)
        vectors[emp] = vector
        report[emp] = {"case_type": res.masked_record["case_type"], "features": vector, "leakage_guard_dropped": dropped}

        audit.log("feature_engineering", "features_computed", employee_id=emp,
            features=len(vector), non_null=sum(v is not None for v in vector.values()),
            leakage_guard_dropped=dropped)
    store.record_registry(ctx.run_id, registry)

    # Online path: recompute from the silver file on disk and compare wit what was stored 
    service = FeatureService(ctx.output_path, registry)
    skew = {}

    for emp in vectors:
        mismatched = service.skew_report(emp)
        skew[emp] = mismatched

        audit.log("feature_engineering", "skew_check", status="error" if mismatched else "ok",
            employee_id=emp, mismatched_features=mismatched)

    write_json(ctx.reports_dir / f"feature_vectors_{ctx.run_id}.json",
        {"run_id": ctx.run_id, "as_of": str(ctx.as_of), "registry_version": registry.version,
          "registry_fingerprint": registry.fingerprint, "skew_check": skew, "employees": report})

    st["feature_vectors"] = vectors

    audit.log("feature_engineering", "stage_summary", employees=len(vectors),
        skew_free=sum(1 for m in skew.values() if not m))
