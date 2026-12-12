# Reason codes

Generated from `common/reasons.py`. A blocking code sends the record (or ad-hoc document) to quarantine. Q007 is a warning only. Q011 applies to catalogue items: the broken item is dropped, the run continues.

Ad-hoc documents use two of these codes: Q001 when a document has no title or no readable lines, Q007 when personal data was masked in it.

| Code | Name | Severity | Goes to | What happens meanwhile |
|---|---|---|---|---|
| Q001 | SCHEMA_OR_MANDATORY_FIELD | blocking | hr_admin | Send back to the source owner to complete the missing or invalid fields. |
| Q002 | JD_VERSION_MISSING | blocking | hr_admin | Do not guess the version. Ask the role owner which JD version applies. |
| Q003 | JD_VERSION_OUTDATED | blocking | ld_partner | Re-run against the current JD once the owner confirms the mapping. |
| Q004 | RUBRIC_VERSION_OUTDATED | blocking | ld_partner | Re-map the evaluation to the current rubric version before planning. |
| Q005 | FEEDBACK_CONFLICT | blocking | manager | Manager settles the conflicting ratings. No plan uses the disputed skill until then. |
| Q006 | SCHEDULE_FEED_MISSING_OR_STALE | blocking | hr_admin | Re-pull the leave and shift feed. Timelines stay on hold until it arrives. |
| Q007 | PII_MASKED | warning | compliance_admin | Personal data was masked in Silver. Review why it appeared in free text. |
| Q008 | CONTRADICTORY_FIELDS | blocking | manager | Owner corrects the contradicting fields and resubmits. |
| Q010 | REFERENCE_NOT_FOUND | blocking | ld_partner | The JD or rubric is not in the catalogue. Fix the reference or add it to the catalogue. |
| Q011 | CATALOGUE_INTEGRITY | item dropped | ld_partner | The catalogue item is dropped until its owner fixes it. |
| Q011 | CATALOGUE_INTEGRITY | blocking | ld_partner | The catalogue item is dropped until its owner fixes it. |

## Actions after a quarantine

- `USE_LAST_KNOWN_GOOD`: the employee had a record that passed in an earlier run. Downstream stages keep using it and the owner is told.
- `HOLD_AND_REQUEST_FIX`: there is no earlier good record. No plan or timeline is made until the owner fixes the input.
