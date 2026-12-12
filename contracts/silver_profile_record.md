# Silver profile record (the contract between this stage and the next ones)

One JSON object per employee. Stored in `data_lake/silver/latest/<employee_id>.json` and in `profiles_<run_id>.jsonl`.
Only records that passed the quality gates are stored. All text is already masked. Check names and values in `common/schemas.py`.

## Mandatory fields (a record without these is quarantined with Q001)

| Field | Type | Notes |
|---|---|---|
| `record_id` | text | `PR-<employee_id>-<run_id>` |
| `run_id` | text | |
| `employee_id` | text | `E` plus 4 digits |
| `case_type` | `new_hire`, `promotion`, `poc` | |
| `manager_id` | text | |
| `jd_ref` | `{jd_id, version}` | the version must exist and be current (Q002, Q003) |
| `rubric_ref` | `{rubric_id, version}` | the version must be current (Q004) |
| `skills_current` | list of text | at least one |

## Needed depending on the case

| Case | Must also have |
|---|---|
| `new_hire` | `interview_feedback`, `week1_notes` |
| `promotion` | `target_jd_ref`, `appraisals` |
| `poc` | `poc_brief` |

## Other fields

| Field | What it holds |
|---|---|
| `display_name` | initials only, for example `A.M.` |
| `experience_years` | number |
| `interview_feedback` | `{interview_date, interviewers: [{interviewer, skill_ratings{skill: 1-5}, positives[], improvements[], comments}]}` |
| `appraisals` | `[{year, rating, summary, comments}]` |
| `feedback_360` | `[{reviewer_role, ratings{skill: 1-5}, comments}]` |
| `delivery_history` | `[{project, year, role, outcome}]` |
| `committee_inputs` | `{date, recommendation, notes}` (restricted, see `config/rbac.yaml`) |
| `week1_notes` | `[{line_no, text, tags[], delta_type, tools_mentioned[], tools_not_in_jd[], note_date, source_id}]` |
| `poc_brief` | `{project, target_platform, current_stack[], required_skills[], not_in_current_skills[], delivery_start, delivery_end, scope[]}` |
| `schedule` | `{feed_as_of, entries: [{entry_type, start, end, weekly_hours_available}], calendar: [{type, title, start, end}]}` |
| `free_text` | masked resume summary and extra lines |
| `provenance` | `[{section, source_id, sha256}]`: which file each section came from |

## `week1_notes[].delta_type`

| Value | Meaning |
|---|---|
| `tool_gap` | the note mentions a tool that the JD does not (the "unsaid" part) |
| `handoff` | someone owns or hands over something |
| `stakeholder` | meetings, reviews, sign offs |
| `covered_by_jd` | only mentions things the JD already lists |
| `other` | none of the above |

`tags` holds every match, `delta_type` is the first by this priority: tool_gap, handoff, stakeholder.

## Things the next stages can rely on

- A record in Silver has no blocking issue. Its `schedule` has at least one entry and the feed is not older than the limit in `config/settings.yaml`.
- `weekly_hours_available` is the HRMS number as given. Leave and shift rows are kept as rows, not folded into one number. Turning them into capacity is the feature store's job.
- Ratings are 1 to 5. Raw comments are kept only for roles allowed to see them. Use `governance.rbac.AccessController.view()` when showing a record to a person.
- Do not use anything after the decision date as an input (post-training scores, promotion outcomes). None are stored in this stage.
