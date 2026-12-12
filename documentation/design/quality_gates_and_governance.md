# Data profiling, quality gates and privacy

Diagram: `diagrams/quality_gate_flow.png`. Code: `quality_gates/` (gates.py, rules.py, profile.py, stage.py), `governance/` (pii.py, rbac.py, privacy.py).
Sample outputs (in `documentation/sample_outputs/`): `gate_report_sample-run.md`, `profile_sample-run.json`, `quarantined_record_E1004.json`, `audit_log_sample.jsonl`, `adhoc_reconciliation_sample.json`, `role_views_and_search.txt`. A run writes the live versions to `reports/` and `data_lake/quarantine/<run>/`.

## 1. Checks before data enters the feature pipeline

| Code | Check | Blocks? |
|---|---|---|
| Q001 | schema and mandatory fields, including the sections each case needs | yes |
| Q002 | JD version missing | yes |
| Q003 | JD version outdated (a newer current version exists) | yes |
| Q004 | rubric version missing or outdated | yes |
| Q005 | conflicting feedback: ratings of the same skill differ by 3 or more points (interviewers, or 360 reviewers) | yes |
| Q006 | schedule feed missing for the employee, or older than 7 days | yes |
| Q007 | personal data found in free text (masked) | no, warning |
| Q008 | contradictory fields: promotion to the same role, PoC that ends before it starts, impossible experience | yes |
| Q010 | JD or rubric not in the catalogue | yes |
| Q011 | catalogue item broken (missing prerequisite, loop in prerequisites, unknown rubric, catalogue file missing) | the item is dropped |

A catalogue item with a bad schema, such as rubric weights that do not add up to 1, is dropped with Q001 in the same way.

**Ad-hoc documents** (meeting notes, KT documents) pass their own gate before they reach Silver, OLAP or the vector store (`evaluate_adhoc` in `quality_gates/gates.py`). A document with no title or no readable lines is quarantined with Q001. Personal data found in the text is masked and flagged with Q007 (warning).

The limits (3 points, 7 days) are in `config/settings.yaml`. Messages never quote feedback text or personal data.

## 2. What happens to a record that fails

1. It goes to `quarantine/<run>/`. Only the masked copy is stored, with every reason, its code and the queue it is routed to. A quarantined ad-hoc document is handled the same way and is never indexed or linked to anyone.
2. A fallback is chosen so a bad input never reaches a plan:
   - an earlier good record exists: `USE_LAST_KNOWN_GOOD`, downstream keeps using it and the owner is told
   - no earlier good record: `HOLD_AND_REQUEST_FIX`, no plan or timeline is made
3. It is written to the audit log and to the quality table in OLAP, so failure rates can be tracked.

Owners: HR admin (missing fields, JD version, schedule feed), L&D partner (outdated JD or rubric, catalogue), manager (conflicting feedback, contradictions), compliance admin (PII warnings).

## 3. Demonstration on the four sample records

| Employee | Case | Result | Why |
|---|---|---|---|
| E1001 | new hire | PASS | all checks pass |
| E1002 | promotion | PASS_WITH_WARNINGS | a phone number in the resume summary was masked (Q007) |
| E1003 | PoC | PASS | all checks pass |
| E1004 | malformed | QUARANTINE | no manager (Q001), no JD version (Q002), rubric v1 but current is v3 (Q004), Spring Boot rated 5 and 1 by two reviewers (Q005), no schedule rows (Q006), promotion to the same role (Q008). A PAN and an Aadhaar number were also found and masked (Q007). |

Ad-hoc documents in the same run:

| Document | Result | Why |
|---|---|---|
| `adhoc/kt_billing_service.md` | PASS | readable, no personal data |
| `adhoc/meeting_notes_2026-12-03.txt` | PASS_WITH_WARNINGS | an email and a phone number were masked (Q007) |

Profile of the run: 26 source files, 0 failed, field completeness of `manager_id` 75% (3 of 4), outcomes 2 PASS, 1 PASS_WITH_WARNINGS, 1 QUARANTINE. Ad-hoc documents: 2 (1 KT document, 1 meeting notes), 6 lines, 2 schedule signals, 1 PASS, 1 PASS_WITH_WARNINGS.

## 4. Privacy and governance (India DPDP Act and HR practice)

**Masking.** Aadhaar (last 4 digits kept), PAN, Indian mobile numbers and email are found by pattern and masked before anything is validated, stored in Silver, quarantined or indexed. Name, email and phone are dropped from the resume altogether (initials only). Ad-hoc documents are masked before they are indexed. Raw originals stay only in Bronze. A test scans every layer except Bronze, and the audit log, for the raw sample values and finds none.

**Role based access** (`config/rbac.yaml`). One record, different views:

| Section | Employee | Manager | L&D partner | SME assessor | HR admin |
|---|---|---|---|---|---|
| Interview feedback | hidden | full | ratings only | hidden | full |
| 360 feedback | averages only | full | averages only | hidden | full |
| Promotion committee input | hidden | decision only | hidden | hidden | full |
| Appraisals | full | full | ratings only | hidden | full |
| Calendar and schedule | full | busy and available windows, no titles | same | hidden | full |
| Skills | full | full | full | full | full |

A sixth role, **compliance admin**, receives the PII warnings (Q007) and erasure requests. It sees only the employee ID and case type, never HR content.

Employees see only their own record, and managers only their direct reports. An unknown role sees nothing. Every request is written to the audit log with role, record and sections granted or denied, never the data.

**How this maps to the DPDP principles.**

| Principle | What the prototype does | Not done |
|---|---|---|
| Purpose limitation | each access is logged with a purpose | purposes are not checked against a list |
| Data minimisation | name, email and phone dropped, only initials kept | |
| Security safeguards | masking, role views, audit trail, raw data only in Bronze | no encryption at rest, no sign-in |
| Accuracy | quality gates stop wrong or outdated inputs | |
| Storage limitation | every run deletes Bronze (raw) run folders older than `retention_days_raw` (365 days) and logs the purge (`purge_expired_raw` in `governance/privacy.py`). Silver and the other layers hold only masked data. | retention periods for Silver, OLAP and quarantine are not set |
| Right to erasure | `erase_employee()` removes a person from Bronze, Silver (including their links in ad-hoc documents), quarantine, OLAP, OLTP (state, plans and their timeline versions) and the vector index, and logs only the fact and the counts | |
| Consent and notice | the data is processed for employment purposes. The prototype assumes the employment ground for processing without fresh consent (DPDP Act 2023, section 7(i)); the group should confirm this reading. | no consent or notice records are kept |

## 5. Limits to state in the report

- Detection is pattern based. It finds Aadhaar, PAN, mobile numbers and email, but not names or addresses written in free text.
- A sequence of digits can look like an identifier by chance, so system fields (IDs and hashes) are excluded from scanning.
- Feedback conflict is checked per skill within one source type. It does not compare an appraisal with a 360 review.
- The access rules are enforced in code, not by a database or identity provider. There is no sign-in, so the role is taken as given.
- Data is not encrypted at rest. Bronze (raw data) should be on encrypted, admin-only storage in a real deployment.
- Names written in ad-hoc documents ("ask Ravi") are not masked.
