# Demo (max 5 minutes)

Suggested order:

| Time | What to show | Who | Command |
|---|---|---|---|
| 0:00 | Problem and architecture in one picture | Member 1 | `diagrams/` |
| 0:45 | Full run: ingestion, retries, Bronze to storage | Member 1 | `python run_pipeline.py --clean --inject-failure transient` |
| 1:45 | Quality gates: 3 records pass, 1 quarantined with reason codes | Member 2 | `reports/gate_report_<run>.md` |
| 2:30 | Same record, different roles | Member 2 | to do |
| 3:00 | Features for the three cases: vectors, skew check, leakage drops, leave-blind fairness | Members 3 | `reports/feature_vectors_<run>.json`, `python -m pytest tests/feature_engineering -v` |
| 3:30 | Plans for the three cases | Member 4| `python run_pipeline.py --clean`, then `documentation/sample_outputs/plans_and_timelines.md` |
| 4:00 | Schedule change and recalculated timeline | Member 5 | `python -m scheduling.events --employee E1002 --event demo/events/e1002_capacity_drop.json` (events for all cases in `demo/events/`) |
| 4:45 | Wrap up: versioning and drift | Member 5 | to do |


## Demo UI (optional)

A small page that shows the same things as the commands above, on screen: gate results with the quarantined record, the three plans, a schedule change that creates a new timeline version, and role views. It needs nothing beyond the project's own requirements.

    python demo/ui/server.py

Then open http://localhost:8000. Click "Run pipeline" first. The schedule change tab uses the event files in `demo/events/`.
