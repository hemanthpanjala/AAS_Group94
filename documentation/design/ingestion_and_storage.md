# Data ingestion and multi-layer storage

Diagram: `diagrams/storage_and_ingestion.png`. Code: `ingestion/` (ingest.py, readers.py, parse.py, adhoc.py, stage.py), `storage/`.

## 1. What comes in

| Category | What it holds | Format | How it arrives |
|---|---|---|---|
| Employee and role profiles | resume, interview feedback, appraisals, 360 feedback, committee input, delivery history, Week-1 notes, PoC brief | txt, json | batch (pre-joining, promotion sweeps) or on demand (after Week-1 check-in, nomination, PoC tagging) |
| Learning and rubric catalogues | JDs with versions, training modules and prerequisites, evaluation rubrics with versions, PoC guides | json, md | batch, when the L&D partner changes the catalogue |
| Schedule and workload signals | leave and shift feed from HRMS, calendar events (releases, audits, PoC milestones) | csv, json | nightly batch, event driven for changes |
| Ad-hoc documents | meeting notes, KT documents, transcripts | txt, md | on demand |

The prototype reads these from folders under `data/synthetic`. The folder name decides the category, and the employee folder name (`E1001_new_hire`) decides whose record a file belongs to.

## 2. The five layers

| Layer | What is stored | Tool used | Why |
|---|---|---|---|
| Raw (Bronze) | the original files, unchanged, plus a manifest (source, category, time, size, SHA-256) | plain folders | the one place where the original text stays, so any later step can be checked or replayed. It should be open to admins only (the prototype does not enforce this). |
| Cleansed (Silver) | one validated, masked record per employee, the checked catalogue, and the parsed ad-hoc documents with their links to employees (`adhoc_<run>.jsonl`) | JSON lines, one file per run, plus `latest/` per employee | simple, easy to read and diff, no setup |
| Analytical (OLAP) | tables for employees, JDs, skills (have, required, target required), Week-1 deltas, ad-hoc document links (`fact_adhoc_link`), quality results | SQLite | skill gaps and quality trends are group-by questions. SQLite is a single file and needs no server. |
| Vector / document | current JDs, rubrics, modules, PoC guides, Week-1 notes, masked ad-hoc document lines (each with its line number and tags) | TF-IDF vectors with scikit-learn | finds the closest module or guide for a gap without any model download. Swappable for real embeddings. |
| Operational (OLTP) | state per employee, and empty `active_plans` and `timeline_versions` tables for the plan engine | SQLite | fast single-row reads and writes for the plan and schedule engine |

Quarantine sits beside Silver and holds only the masked copy of a failed record or ad-hoc document.

Retention: at the end of every run, Bronze run folders older than `privacy.retention_days_raw` (365 days) are deleted, and the purge is written to the audit log (`retention_applied`).

## 3. Ingestion flow

1. Find every source and tag it with category and employee.
2. Read it with the reader for its type, with up to 3 retries and growing waits (0.2 s, 0.4 s, 0.8 s). Only temporary errors (timeouts, a busy feed, a dropped connection) are retried. A missing or unreadable file, or a badly formed one, fails at once, because trying again would give the same result.
3. Store the bytes that were read in Bronze and write their hash into the manifest. The file is read once, so the parsed content, the Bronze copy and the hash always match.
4. If a source still fails, mark it `failed` in the manifest, write an error to the audit log, and carry on with the rest.

Every step writes one JSON line to the audit log (time, run, stage, event, status, details). The log holds IDs, counts and reason codes only, never personal data.

What happens when something fails:

| Failure | Result |
|---|---|
| Schedule feed fails twice, then works | 2 `read_retry` lines and a `read_recovered` line. The run is normal. |
| Schedule feed never loads | the run continues, every employee is quarantined with Q006, and each gets "use last known good" or "hold" |
| One catalogue module breaks (loop in prerequisites) | that module, and every module that needs it, is dropped and reported (Q011). The other modules and all employees are unaffected. |
| One leave/shift row or calendar event is unusable (bad date, hours not a number) | that row is skipped and logged (`schedule_rows_rejected` with the row number). The employee's other rows still count. |
| An employee file has the wrong shape (a list where an object is expected) | that employee is quarantined with Q001. The other employees are unaffected. |
| The input folder does not exist | the run stops at once with a clear error, instead of finishing with no data. |

## 4. Week-1 "unsaid" notes, PoC briefs and ad-hoc documents

**Week-1 notes.** Each bullet becomes one entry. The bullet is compared with the person's JD (the exact version in their record):

- it names a tool the JD does not list: `tool_gap` (for example Jenkins, Terraform)
- it says who owns or hands over something: `handoff`
- it is about meetings, reviews or sign-offs: `stakeholder`
- it only repeats what the JD lists: `covered_by_jd`

Each entry keeps its source file, line number and note date. In the sample, E1001's five notes give two tool gaps (Jenkins and Terraform, both also marked as handoffs), two more notes about meetings and review sign-offs, and one note the JD already covers.

**PoC briefs.** The brief's required skills are compared with the person's current stack and resume skills. What is missing goes into `not_in_current_skills`. For E1003 that is Azure Functions, Cosmos DB and Terraform. The delivery window is kept so the schedule engine can size the plan.

**Ad-hoc documents** (meeting notes, KT documents, transcripts). Code: `parse_adhoc_doc` and `reconcile_adhoc` in `ingestion/adhoc.py`.

1. **Mask first.** Personal data is masked before the text is parsed, so nothing after this step holds the raw values.
2. **Parse.** The first line is the title. The type (KT document, meeting notes, transcript) comes from the file name and title, and the document date from the file name or title. Every other line becomes one item, tagged:
   - `tool`: names a tool
   - `handoff`: who owns something or must be asked
   - `stakeholder`: meetings, syncs, sign-offs
   - `known_issue`: legacy quirks and workarounds
   - `schedule`: a dated event such as a release freeze

   Dates without a year ("16 Dec") take the year of the run date. Month-only mentions ("in January") are kept as a month.
3. **Gate.** A document with no readable lines is quarantined (Q001). Masked personal data gives a warning (Q007).
4. **Reconcile.** Each document that passed is compared with every employee record that passed:
   - **Link.** The document is linked to an employee when it names a tool from their work context (current skills, formal JD, target JD, PoC brief, Week-1 notes), or when one of its dated events falls on their calendar or inside their assignment window.
   - **Gaps.** For a linked employee, each line that names a tool their formal JD does not list is a `tool_gap`. Handoffs and known issues are kept as deltas too.
   - **Schedule check.** Each dated event is checked against the calendar feed: `confirmed_by_calendar_feed`, `missing_from_calendar_feed`, or `missing_from_calendar_feed_inside_assignment_window`.
5. **Store.** Silver keeps the parsed document with its links, OLAP keeps one row per delta or schedule check, and the vector store indexes each line.

Result on the sample data (`documentation/sample_outputs/adhoc_reconciliation_sample.json`):

| Document | Linked to | What was found |
|---|---|---|
| KT note, billing service | E1001, E1002, E1003 (Spring Boot, Kafka, and Jenkins for E1001) | line 5: Jenkins is not in JD-BE-02 v3 (tool gap; the service account can only be created by the platform team). Line 7: a legacy quirk in the invoice export (known issue). |
| Meeting notes, 3 Dec | E1001 (Jenkins); E1003 (by date) | E1001: line 3, Jenkins access goes through one person (tool gap and handoff). Line 4: the 4.2 release freeze on 16 Dec is **not** in E1001's calendar feed, so it is flagged. E1003: the same freeze **is** in the calendar feed, inside the PoC window (14 to 28 Dec), so it is confirmed. |

E1004 is quarantined, so no document is linked to it.

**Provenance.** Every section of a Silver record lists the file it came from and the first 12 characters of that file's hash. Every ad-hoc document keeps its `source_id` and hash, and every item, link and OLAP row keeps its line number. The vector store keeps `source_id` and `line_no` for every note and ad-hoc line.

## 5. Choices and trade-offs

| Choice | Why | What we gave up |
|---|---|---|
| Files and SQLite instead of a cloud warehouse | runs on any laptop, nothing to set up for the evaluators | no concurrency or scale |
| Rule based parsing of notes | repeatable, easy to explain and test | misses meaning that has no keyword. An LLM step can replace `parse_week1_notes` later. |
| TF-IDF instead of embeddings | no download, no network | matches words, not meaning |
| One run folder per run in Bronze | easy replay and rollback | more disk |
| Drop name, email and phone at parsing | data minimisation | the person is identified only by employee ID |

## 6. Limits to state in the report

- OLAP runs on SQLite. The SQL is plain, so it could move to a warehouse later.
- Everything is single machine. No scheduler and no real HRMS connection.
- Re-ingesting the same file creates a new Bronze copy under the new run. There is no de-duplication across runs yet.
- Ad-hoc parsing is keyword based. It finds tools from the configured vocabulary and dates in common formats. It does not detect people's names ("ask Ravi" keeps the name), and it does not understand meaning without a keyword.
