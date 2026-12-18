# 8. Versioning, Orchestration and Monitoring

## 8.1 Pipeline Orchestration

The platform uses a modular, stage-based orchestration architecture to execute the end-to-end learning and development workflow. The orchestration component coordinates individual stages in a predefined sequence.

The pipeline is implemented in `orchestration/pipeline.py`. Each stage exposes a common interface consisting of a stage name and a `run(ctx)` function. A shared `RunContext` carries configuration, run identifiers, input and output paths, audit logging, execution dates and intermediate state between stages.

The pipeline executes the following stages:

1. Ingestion
2. Quality Gates
3. Storage
4. Feature Engineering
5. Learning Plan Generation
6. Scheduling
7. Versioning and Observability

This modular design allows individual stages to be maintained and tested independently while preserving a consistent execution flow.

## 8.2 Execution Logging and Auditability

The orchestration component records important execution events through the shared audit logging mechanism.

The audit log captures events such as:

- Pipeline run started and completed.
- Individual stage started and completed.
- Stage failures and associated status information.
- Timeline creation and schedule recalculation.
- Versioning and observability completion.

Audit records are stored in JSON Lines format. Each record includes execution metadata such as timestamp, run identifier, stage, event type, status and relevant details.

To support privacy and data governance, raw employee personal information is not written into audit logs. Logging focuses on identifiers, counts and reason codes needed for operational traceability.

## 8.3 Timeline Versioning

The platform maintains version history for employee learning schedules using the operational SQLite database.

Two primary tables are used:

- `active_plans`: Stores the current employee learning plan and its revision.
- `timeline_versions`: Maintains successive versions of employee schedules, including the timeline, change information and event trigger metadata.

When a learning plan is initially scheduled, the system creates timeline version 1. When an authorised schedule-change event occurs, the scheduling event processor recalculates the affected timeline and stores a new version.

The event-driven recalculation process:

1. Validates the incoming event and its authorised source.
2. Retrieves the employee's current plan and latest timeline.
3. Applies the schedule change to the relevant employee record.
4. Recalculates capacity features and module dates.
5. Checks prerequisite constraints.
6. Computes differences between the previous and updated timelines.
7. Stores the updated timeline as a new version.

Earlier timeline versions remain available for historical comparison and traceability.

## 8.4 Event-Driven Schedule Recalculation

The platform supports schedule changes such as reduced weekly capacity, additional leave, shift changes, calendar additions and changes to proof-of-concept delivery deadlines.

A demonstrated scenario involved employee E1002, whose available schedule capacity was reduced.

The system generated a new timeline version and recalculated module dates while preserving the planned module set and prerequisite ordering.

The demonstrated results were:

| Metric | Previous timeline | Updated timeline |
|---|---|---|
| Timeline version | v1 | v2 |
| Expected finish date | 29 December 2026 | 25 January 2027 |
| Finish-date shift | — | 27 days |

The recalculation also updated module end dates, subsequent module start dates and evaluation checkpoints.

This demonstrates how the platform responds to changes in employee availability without manually rebuilding the learning plan.

## 8.5 Versioning, Lineage and Data Integrity

The versioning and observability stage generates a run-level JSON report containing execution metadata and data lineage information.

For files in the data lake, the stage records:

- Relative file path.
- SHA-256 checksum.
- File size in bytes.

These details help identify the files associated with a pipeline run and support integrity checks and reproducibility.

A lineage JSONL file maintains references to individual run reports, including their run identifiers and timestamps.

The implementation also records a pipeline version and a timestamp for each run.

## 8.6 Monitoring and Drift Detection

The versioning stage produces numerical summaries of available feature vectors. Each feature is summarised across all employees in the run, so a warning means the group's average moved, not one person's value. The summary includes:

- Number of observed values.
- Mean.
- Minimum.
- Maximum.

A baseline feature summary is stored for comparison with subsequent runs. The prototype compares current and baseline feature means using relative change.

A relative change exceeding the prototype threshold of 20% is marked as a warning; otherwise, the feature is marked as OK.

The monitoring report includes the baseline status and any detected warnings.

This provides an initial mechanism for identifying changes in feature distributions. It is a prototype mean-based monitoring approach and does not represent a full statistical or model-performance drift detection system.

## 8.7 Prototype Validation

The implementation was validated through automated tests and an end-to-end pipeline execution.

The project test suite completed with 195 passing tests. The pipeline execution processed 26 sources and generated learning plans, schedules, storage outputs and versioning reports.

The Streamlit demonstration further validated employee schedule retrieval and event-driven timeline updates. In the E1002 scenario, the dashboard displayed timeline version 2 with the revised finish date of 25 January 2027.

Overall, the orchestration, versioning and monitoring components provide execution traceability, schedule history, data lineage and an initial mechanism for operational monitoring.