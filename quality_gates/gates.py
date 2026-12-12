"""Quality gates: PASS, PASS_WITH_WARNINGS or QUARANTINE.

Order: mask PII, check the schema, run the rules, then route anything that blocks.
"""
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath

from pydantic import ValidationError

from common.reasons import REASONS
from common.schemas import ProfileRecord, error_fields
from governance.pii import mask_structure
from .rules import ALL_RULES, Issue, RuleContext

# ids and hashes are not scanned for PII: a hash can look like a phone number
SYSTEM_KEYS = ("provenance", "record_id", "run_id", "source_id", "sha256")


@dataclass
class GateResult:
    record_id: str
    employee_id: str | None           # None for ad-hoc documents
    status: str                       # PASS, PASS_WITH_WARNINGS, QUARANTINE
    issues: list = field(default_factory=list)
    masked_record: dict = field(default_factory=dict)
    pii_findings: list = field(default_factory=list)
    fallback: dict | None = None

    @property
    def blocking_codes(self):
        return sorted({i["code"] for i in self.issues if i["severity"] == "block"})

    @property
    def warning_codes(self):
        return sorted({i["code"] for i in self.issues if i["severity"] == "warn"})


def route_failure(blocking_codes, last_known_good):
    owners = sorted({REASONS[c]["route_to"] for c in blocking_codes})
    return {
        "action": "USE_LAST_KNOWN_GOOD" if last_known_good else "HOLD_AND_REQUEST_FIX",
        "route_to": owners,
        "steps": [f"{c} {REASONS[c]['name']}: {REASONS[c]['fallback']}" for c in blocking_codes],
        "last_known_good_record": last_known_good["record_id"] if last_known_good else None,
    }


def _result(record_id, employee_id, issues, masked, findings, last_known_good=None):
    if any(i.severity == "block" for i in issues):
        status = "QUARANTINE"
    else:
        status = "PASS_WITH_WARNINGS" if issues else "PASS"
    res = GateResult(record_id, employee_id, status, [asdict(i) for i in issues], masked, findings)
    if status == "QUARANTINE":
        res.fallback = route_failure(res.blocking_codes, last_known_good)
    return res


def evaluate(candidate, catalogue, as_of, cfg, last_known_good=None):
    masked, findings = mask_structure(candidate, skip_keys=SYSTEM_KEYS)
    issues = []
    try:
        # a missing value should read "Field required", not "Input should be a valid string"
        ProfileRecord.model_validate({k: v for k, v in masked.items() if v is not None})
    except ValidationError as e:
        issues += [Issue("Q001", "block", fld, msg) for fld, msg in error_fields(e)]

    # The rules still run on a record that failed the schema, so the owner sees every
    # problem at once. A section with the wrong shape can make a rule fail; that record
    # is quarantined instead of stopping the run.
    ctx = RuleContext(catalogue, as_of, cfg, findings)
    for rule in ALL_RULES:
        try:
            issues += rule(masked, ctx)
        except (AttributeError, KeyError, TypeError, ValueError):
            issues.append(Issue("Q001", "block", "record",
                                f"the {rule.__name__.removeprefix('rule_')} check could not read this record"))
    return _result(candidate["record_id"], candidate["employee_id"], issues, masked, findings, last_known_good)


def evaluate_adhoc(doc, run_id):
    """Ad-hoc document gate: Q001 if nothing readable, Q007 warning if PII was masked."""
    issues = []
    if not doc.get("title") or not doc.get("items"):
        issues.append(Issue("Q001", "block", "content", "document has no title or no readable lines"))
    if doc.get("pii_types"):
        issues.append(Issue("Q007", "warn", "text", f"{', '.join(doc['pii_types'])} found in the text and masked"))
    findings = [{"path": "text", "type": t} for t in doc.get("pii_types", [])]
    return _result(f"AD-{PurePosixPath(doc['source_id']).stem}-{run_id}", None, issues, doc, findings)
