"""Ad-hoc documents (meeting notes, KT documents): parsing, gate, reconciliation with employees, storage."""
from datetime import date

from governance.pii import mask_text
from ingestion.adhoc import find_dates, parse_adhoc_doc, reconcile_adhoc
from quality_gates.gates import evaluate_adhoc
from storage.olap import OlapStore
from storage.silver import SilverStore
from storage.vector import VectorStore

AS_OF = date(2026, 12, 10)
VOCAB = ["Jenkins", "Kafka", "Spring Boot", "Terraform"]
NOTES = """Billing team sync, 3 Dec
- Nightly build moves to the new pipeline in January.
- For Jenkins access ask Ravi (ravi.k@example.com or 90123 45678).
- Release freeze for 4.2 starts on 16 Dec.
"""


def parsed(text=NOTES, sid="adhoc/meeting_notes_2026-12-03.txt"):
    masked, found = mask_text(text)
    doc = parse_adhoc_doc(masked, sid, "a" * 64, VOCAB, AS_OF)
    doc["pii_types"] = sorted({f.type for f in found})
    return doc


def adhoc_by_source(pipeline):
    return {d["source_id"]: d for d in SilverStore(pipeline["lake"] / "silver").adhoc("test-run")}


# ---- parsing
def test_dates_without_a_year_are_resolved_from_the_as_of_date():
    assert find_dates("starts on 16 Dec", AS_OF)[0]["date"] == "2026-12-16"
    assert find_dates("due Dec 16", AS_OF)[0]["date"] == "2026-12-16"
    month = find_dates("moves to the new pipeline in January", AS_OF)[0]
    assert month["date"] is None and month["month"] == "2027-01"          # January after December: next year


def test_meeting_notes_are_split_into_tagged_lines_with_line_numbers():
    d = parsed()
    assert d["doc_type"] == "meeting_notes" and d["doc_date"] == "2026-12-03"
    assert d["title"] == "Billing team sync, 3 Dec"
    by_line = {i["line_no"]: i for i in d["items"]}
    assert set(by_line) == {2, 3, 4}
    assert {"tool", "handoff"} <= set(by_line[3]["tags"]) and by_line[3]["tools_mentioned"] == ["Jenkins"]
    assert "schedule" in by_line[4]["tags"]
    assert [(s["line_no"], s["date"]) for s in d["schedule_signals"] if s["date"]] == [(4, "2026-12-16")]


def test_text_is_masked_before_parsing():
    d = parsed()
    text = " ".join(i["text"] for i in d["items"])
    assert "ravi.k@example.com" not in text and "90123 45678" not in text
    assert d["pii_types"] == ["EMAIL", "PHONE"]


def test_kt_document_finds_legacy_quirks():
    kt = "# Billing service handover\n\nKnown quirk: the export endpoint times out. Use the batch export instead.\n"
    d = parsed(kt, "adhoc/kt_billing_service.md")
    assert d["doc_type"] == "kt_document" and d["title"] == "Billing service handover"
    assert "known_issue" in d["items"][0]["tags"]


# ---- gate
def test_document_with_masked_pii_passes_with_a_warning():
    res = evaluate_adhoc(parsed(), "r1")
    assert res.status == "PASS_WITH_WARNINGS" and res.warning_codes == ["Q007"]


def test_empty_document_is_quarantined():
    res = evaluate_adhoc(parsed("   \n", "adhoc/empty.txt"), "r1")
    assert res.status == "QUARANTINE" and res.blocking_codes == ["Q001"]
    assert res.fallback["action"] == "HOLD_AND_REQUEST_FIX"


# ---- reconciliation with an employee
def test_tool_not_in_the_formal_jd_is_a_gap(new_hire, catalogue):
    link = reconcile_adhoc(parsed(), new_hire, catalogue)
    assert link["matched_on"] == ["Jenkins"]                       # E1001's Week-1 notes mention Jenkins
    assert [(d["line_no"], d["delta_type"], d["tools_not_in_jd"]) for d in link["deltas"]] == [(3, "tool_gap", ["Jenkins"])]


def test_freeze_missing_from_the_calendar_feed_is_flagged(new_hire, catalogue):
    link = reconcile_adhoc(parsed(), new_hire, catalogue)
    assert [(c["date"], c["result"]) for c in link["schedule_checks"]] == [("2026-12-16", "missing_from_calendar_feed")]


def test_freeze_on_the_calendar_is_confirmed_and_inside_the_poc_window(poc, catalogue):
    link = reconcile_adhoc(parsed(), poc, catalogue)
    assert link["matched_on"] == [] and link["deltas"] == []       # linked by the date only, not the tools
    c = link["schedule_checks"][0]
    assert c["result"] == "confirmed_by_calendar_feed" and c["inside_assignment_window"]
    assert c["calendar_event_types"] == ["release"]


def test_unrelated_document_is_not_linked(promotion, catalogue):
    other = parsed("Facilities update\n- The cafeteria opens at 9 from Monday.\n", "adhoc/facilities.txt")
    assert reconcile_adhoc(other, promotion, catalogue) is None


# ---- end to end: what the storage layers hold
def test_silver_keeps_parsed_documents_with_links_and_provenance(pipeline):
    docs = adhoc_by_source(pipeline)
    assert set(docs) == {"adhoc/kt_billing_service.md", "adhoc/meeting_notes_2026-12-03.txt"}
    notes = docs["adhoc/meeting_notes_2026-12-03.txt"]
    assert len(notes["sha256"]) == 12 and all("line_no" in i for i in notes["items"])
    linked = {lk["employee_id"] for lk in notes["links"]}
    assert linked == {"E1001", "E1003"}                            # E1004 is quarantined: never linked
    kt = docs["adhoc/kt_billing_service.md"]
    assert {lk["employee_id"] for lk in kt["links"]} == {"E1001", "E1002", "E1003"}


def test_olap_holds_adhoc_deltas_and_schedule_checks(pipeline):
    olap = OlapStore(pipeline["lake"] / "olap")
    rows = olap.query("SELECT employee_id, kind, delta_type, signal_date, check_result FROM fact_adhoc_link "
                      "WHERE source_id = 'adhoc/meeting_notes_2026-12-03.txt' ORDER BY employee_id, kind")
    olap.close()
    assert ("E1001", "delta", "tool_gap", None, None) in rows
    assert ("E1001", "schedule", None, "2026-12-16", "missing_from_calendar_feed") in rows
    assert ("E1003", "schedule", None, "2026-12-16", "confirmed_by_calendar_feed") in rows


def test_vector_chunks_keep_line_numbers(pipeline):
    v = VectorStore.load(pipeline["lake"] / "vector" / "store.joblib")
    hit = v.search("release freeze", k=1, category="adhoc")[0]
    assert hit["meta"]["source_id"] == "adhoc/meeting_notes_2026-12-03.txt" and hit["meta"]["line_no"] == 4
    assert "schedule" in hit["meta"]["tags"]


def test_gate_report_lists_the_documents(pipeline):
    report = (pipeline["reports"] / "gate_report_test-run.md").read_text(encoding="utf-8")
    assert "## Ad-hoc documents" in report and "adhoc/meeting_notes_2026-12-03.txt" in report
