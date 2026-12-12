# L&D Platform: Data Pipeline and Learning Plan System (Group 94)

Group project for the enterprise Learning & Development platform. This repo holds the code for every stage. The data pipeline (ingestion, storage, quality gates, privacy) is built. The other stages have an empty folder, ready for their owners to add code.

## Run it

```bash
pip install -r requirements.txt
python run_pipeline.py --clean                          # normal run
python run_pipeline.py --clean --inject-failure transient   # feed fails twice, retries recover
python run_pipeline.py --clean --inject-failure permanent   # feed never loads, records quarantined
python -m pytest tests                                  # 113 tests
python data/generate_synthetic.py                       # regenerate the sample data
```

Expected on a normal run: E1001 PASS, E1002 PASS_WITH_WARNINGS (Q007), E1003 PASS, E1004 QUARANTINE. Ad-hoc documents: the KT note passes, the meeting notes pass with Q007. Sample outputs are in `documentation/sample_outputs/`.

## Folder map

| Folder | Purpose | Rubric component |
|---|---|---|
| `common/` | config, audit log, retry, schemas, catalogue, reason codes, run context | shared |
| `ingestion/` | read sources, retries, parse into candidate records | Data Pipeline |
| `storage/` | Bronze helpers, Silver, quarantine, OLAP, OLTP, vector index | Data Pipeline |
| `quality_gates/` | profiling, rules, reason codes, fallback routing | Data Pipeline |
| `governance/` | PII masking, role-based access, erasure | Data Pipeline |
| `orchestration/` | runs the stages in order | Versioning, Orchestration, Demo |
| `feature_engineering/` | features and feature store | Feature Store |
| `learning_plan/` | plan generation and evaluation rubric | Plan, Evaluation, Schedule |
| `scheduling/` | dynamic schedule engine | Plan, Evaluation, Schedule |
| `versioning/` | versioning, observability, drift | Versioning, Orchestration, Demo |
| `config/` | settings.yaml, rbac.yaml | |
| `contracts/` | agreed formats between stages | |
| `data/` | synthetic input data and its generator | |
| `demo/` | demo plan | Demo |
| `diagrams/` | architecture diagrams (.mmd source and .png) | |
| `documentation/` | CONOPS, design write-ups, report outline, sample outputs | CONOPS, Report |
| `tests/` | one folder per code folder | |
| `logs/`, `reports/` | audit log and gate reports (generated) | |

## How the stages connect

`orchestration/pipeline.py` runs `ingestion.stage`, `quality_gates.stage`, `storage.stage` in order. Later stages read the Silver records and catalogue from `data_lake/` (not committed, created by a run). To add a stage, see `orchestration/README.md` and `contracts/stage_interface.md`.

## Known limits

- OLAP uses SQLite.
- The vector index is TF-IDF, not embeddings, and Silver is JSON lines, not Parquet.
- PII detection is regex (email, phone, PAN, Aadhaar). It does not find names or addresses in free text.
- DPDP: masking, minimisation, role-based access, erasure and a raw-data retention purge are built. Consent capture, encryption at rest and login are not built (see `documentation/design/quality_gates_and_governance.md`).
- Runs on one machine, one process. The data is synthetic.
