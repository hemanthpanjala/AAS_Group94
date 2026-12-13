# Plan and timeline contract

Produced by the `learning_plan` stage (plan) and the `scheduling` stage (timeline), and updated by `scheduling.events` when a schedule-change event arrives.

## Where it lives

`data_lake/oltp/operational.sqlite`

| Table | Key | Content |
|---|---|---|
| `active_plans` | `plan_id` (`PLAN-<employee_id>`) | Current plan as JSON (`plan_json`). `version` is the plan revision, which goes up each time the pipeline regenerates the plan. |
| `timeline_versions` | `timeline_id` (`<plan_id>-t<n>`) | Every timeline version. `diff_json` holds `{"timeline", "diff", "trigger"}`, so any earlier version can be read back or restored. |

Quarantined employees have no plan. Reading and writing goes through `learning_plan.store.PlanStore`.

## Plan

```
plan_id, employee_id, case_type, revision, status, decision_scope, total_hours, warnings
status:   DRAFT -> PENDING_REVIEW -> APPROVED   (set only by PlanStore.approve, never by the pipeline)
review:   {required_approvals: [role], approvals: [{role, approver_id, at}]}
generated_from: {run_id, as_of, registry_version}
modules[]: {seq, module_id, title, est_hours, prerequisites, reason, evaluation}
timeline, timeline_version   (latest timeline without the raw schedule)
```

Required approvals: new hire `manager`; promotion `manager` and `ld_partner`; PoC `manager`. An employee cannot approve their own plan. The plan recommends learning only; promotion and probation decisions stay with humans.

`modules` are exactly the feature `module_prereq_order` (same code as the feature store, no second implementation). `reason` is `covers_need` (with the skills) or `prerequisite` (with the modules that need it).

### Evaluation (per module)

```
rubric_ref {rubric_id, version}   always the current version, never a superseded one
task_type, task, deliverable, criteria[{name, weight}], pass_threshold, reviewer_role
status PENDING, reviewer_sign_off null   (filled in by the human reviewer, not by the system)
```

## Timeline

```
start, effective_from, finish_date, unscheduled_modules[], deadline, deadline_status (OK | AT_RISK | null)
items[]: {module_id, est_hours, start, end, checkpoint_date, phase}
phase: elapsed (ended before effective_from) | in_progress | upcoming | unscheduled
schedule_basis   the schedule the dates were built from (timeline_versions only)
```

Rules: modules run one after another in plan order, so a prerequisite always ends before its dependant starts (`check_prerequisites` fails the whole recalculation otherwise). Daily capacity uses the feature store's rule (weekly hours / 5, leave and shift overrides, 25% on high-load days). The checkpoint is the next working day with capacity after the module ends. Days before `effective_from` keep the old schedule, so recalculation never rewrites the past.

## Schedule-change events

```json
{"event_id": "...", "type": "capacity_change", "source": "HRMS", "effective_date": "2026-12-14",
 "start": "2026-12-14", "end": "2027-01-31", "weekly_hours_available": 1.5}
```

| `type` | Extra fields | Effect |
|---|---|---|
| `calendar_add` | `event_type` (release, audit, travel, ...), `title`, `start`, `end` | high-load window |
| `capacity_change` | `start`, `end`, `weekly_hours_available` | new weekly hours for the period |
| `leave_add` | `start`, `end` | no learning hours |
| `shift_add` | `start`, `end`, `weekly_hours_available` | reduced hours |
| `poc_deadline_shift` | `new_delivery_end` | moves the PoC delivery date and its milestone |

`source` must be one of `planning.authorised_event_sources` in `config/settings.yaml`. Rejected events are logged as `schedule_event_rejected` and change nothing. The same `event_id` is applied once. Events build on each other: each starts from the schedule of the latest timeline.

Run one: `python -m scheduling.events --employee E1002 --event demo/events/e1002_capacity_drop.json`

Result: a new `timeline_versions` row whose `diff` has `changes` (module, field, from, to), `finish_date` (shift in days), `deadline_status`, `capacity_features` (what changed in the feature store) and `prerequisites_respected`. The capacity features are refreshed in the feature store through the shared `build_feature_vector`. `FeatureService.skew_report` compares against Silver, so after an event it reports the capacity features as different until the next pipeline run loads the new HRMS feed.

Audit events (`scheduling`): `schedule_event_received`, `timeline_recalculated`, `schedule_event_rejected`, `schedule_event_duplicate`; stages log `plan_generated`, `plan_skipped`, `timeline_created`.

Samples: `documentation/sample_outputs/plans_and_timelines.{json,md}` (regenerate with `python -m scheduling.sample_outputs`).
