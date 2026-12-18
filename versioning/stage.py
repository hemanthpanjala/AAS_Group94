
"""Versioning, lineage, observability and drift monitoring."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

NAME = "versioning"


def file_manifest(root):
    files = []
    root = Path(root)

    if not root.exists():
        return files

    for path in sorted(root.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            files.append({
                "path": path.relative_to(root).as_posix(),   # same paths on Windows, Mac and Linux
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "size_bytes": path.stat().st_size,
            })

    return files


def numeric_summary(vectors):
    """vectors = {employee_id: {feature: value}}. Pools each feature across employees, so
    drift means the group's average moved, not one person's value. A nested value is
    named by its path (feature.part); text, booleans and missing values are skipped."""
    values = {}

    def collect(obj, name):
        if isinstance(obj, dict):
            for key, value in obj.items():
                collect(value, f"{name}.{key}")
        elif isinstance(obj, (list, tuple)):
            for value in obj:
                collect(value, name)
        elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
            values.setdefault(name, []).append(float(obj))

    for features in vectors.values():
        for feature, value in features.items():
            collect(value, feature)

    summary = {}
    for name, numbers in values.items():
        if numbers:
            summary[name] = {
                "count": len(numbers),
                "mean": sum(numbers) / len(numbers),
                "min": min(numbers),
                "max": max(numbers),
            }

    return summary


def detect_drift(current, baseline):
    drift = []

    for name, stats in current.items():
        previous = baseline.get(name)
        if not previous:
            continue

        old_mean = previous["mean"]
        new_mean = stats["mean"]
        change = abs(new_mean - old_mean) / max(abs(old_mean), 1e-9)

        drift.append({
            "feature": name,
            "baseline_mean": old_mean,
            "current_mean": new_mean,
            "relative_change": round(change, 4),
            "status": "WARNING" if change > 0.20 else "OK",
        })

    return drift


def run(ctx):
    report_dir = Path(ctx.reports_dir) / "versioning"
    report_dir.mkdir(parents=True, exist_ok=True)

    state = ctx.state
    results = state.get("results", [])
    source_manifest = state.get("manifest", [])

    feature_summary = numeric_summary(
        state.get("feature_vectors", {})
    )

    baseline_path = report_dir / "feature_baseline.json"

    if baseline_path.exists():
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        baseline_status = "existing_baseline"
    else:
        baseline = feature_summary
        baseline_status = "baseline_created"

        if feature_summary:
            baseline_path.write_text(
                json.dumps(baseline, indent=2),
                encoding="utf-8",
            )

    drift = detect_drift(feature_summary, baseline)

    passed = sum(
        1 for item in results if item.status != "QUARANTINE"
    )
    quarantined = sum(
        1 for item in results if item.status == "QUARANTINE"
    )

    record = {
        "run_id": ctx.run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pipeline_version": "1.0",
        "as_of": str(ctx.as_of),
        "source_count": len(source_manifest),
        "passed_count": passed,
        "quarantined_count": quarantined,
        "feature_summary": feature_summary,
        "drift": drift,
        "baseline_status": baseline_status,
        "data_files": file_manifest(ctx.output_path),
    }

    report_path = report_dir / f"run_{ctx.run_id}.json"
    report_path.write_text(
        json.dumps(record, indent=2),
        encoding="utf-8",
    )

    with (report_dir / "lineage.jsonl").open(
        "a", encoding="utf-8"
    ) as file:
        file.write(json.dumps({
            "run_id": ctx.run_id,
            "stage": NAME,
            "timestamp": record["timestamp"],
            "report": report_path.name,
        }) + "\n")

    warnings = sum(1 for item in drift if item["status"] == "WARNING")

    ctx.audit.log(
        NAME,
        "versioning_observability_completed",
        status="warn" if warnings else "ok",
        report=report_path.name,
        data_file_count=len(record["data_files"]),
        drift_warning_count=warnings,
        baseline_status=baseline_status,
    )

    state["versioning_report"] = record
    state["drift_report"] = drift
