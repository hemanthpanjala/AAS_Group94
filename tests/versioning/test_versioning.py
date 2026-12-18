from versioning.stage import detect_drift, file_manifest, numeric_summary


def test_numeric_summary_pools_each_feature_across_employees():
    vectors = {"E1001": {"hours": 4, "match": 0.5, "level": "senior", "flag": True, "gap": None},
               "E1002": {"hours": 8, "match": 1.0},
               "E1003": {"hours": 6, "scores": {"java": 3, "sql": 5}}}
    s = numeric_summary(vectors)
    assert s["hours"] == {"count": 3, "mean": 6.0, "min": 4.0, "max": 8.0}
    assert s["match"] == {"count": 2, "mean": 0.75, "min": 0.5, "max": 1.0}
    assert s["scores.java"]["count"] == 1 and s["scores.sql"]["mean"] == 5.0     # nested values by path
    assert not {"level", "flag", "gap"} & set(s)                                  # not numbers to average


def test_drift_warns_only_when_the_mean_moves_more_than_20_percent():
    baseline = {"a": {"mean": 10.0}, "b": {"mean": 10.0}, "c": {"mean": 10.0}}
    current = {"a": {"mean": 13.0}, "b": {"mean": 11.0}, "c": {"mean": 12.0}, "new": {"mean": 5.0}}
    status = {d["feature"]: d["status"] for d in detect_drift(current, baseline)}
    assert status == {"a": "WARNING", "b": "OK", "c": "OK"}       # exactly 20% is not drift; no baseline, no check


def test_file_manifest_uses_forward_slashes(tmp_path):
    (tmp_path / "silver" / "latest").mkdir(parents=True)
    (tmp_path / "silver" / "latest" / "E1001.json").write_text("{}", encoding="utf-8")
    assert [f["path"] for f in file_manifest(tmp_path)] == ["silver/latest/E1001.json"]
