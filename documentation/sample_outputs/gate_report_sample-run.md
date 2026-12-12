# Quality gate report: sample-run

| Employee | Status | Blocking | Warnings |
|---|---|---|---|
| E1001 | PASS | - | - |
| E1002 | PASS_WITH_WARNINGS | - | Q007 |
| E1003 | PASS | - | - |
| E1004 | QUARANTINE | Q001, Q002, Q004, Q005, Q006, Q008 | Q007 |

## Details

### E1002 (PASS_WITH_WARNINGS)
- Q007 warn: $.free_text.resume_summary: 1 PHONE value(s) found in free text and masked

### E1004 (QUARANTINE)
- Q001 block: manager_id: Field required
- Q002 block: jd_ref.version: JD-BE-02 has no version, so the plan cannot be tied to a JD
- Q004 block: rubric_ref.version: RB-BACKEND v1 is outdated, current is v3
- Q005 block: feedback_360.Spring Boot: ratings for Spring Boot range from 1 to 5
- Q006 block: schedule: no leave, shift or capacity rows for this employee
- Q008 block: target_jd_ref: promotion target JD-BE-02 is the same role as the current one
- Q007 warn: $.committee_inputs.notes: 1 AADHAAR value(s) found in free text and masked
- Q007 warn: $.free_text.resume_summary: 1 PAN value(s) found in free text and masked
- Action: HOLD_AND_REQUEST_FIX, routed to hr_admin, ld_partner, manager

## Ad-hoc documents

| Document | Type | Status | Blocking | Warnings |
|---|---|---|---|---|
| adhoc/kt_billing_service.md | kt_document | PASS | - | - |
| adhoc/meeting_notes_2026-12-03.txt | meeting_notes | PASS_WITH_WARNINGS | - | Q007 |
