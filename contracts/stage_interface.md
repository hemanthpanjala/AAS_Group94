# Stage interface

Every stage is a module `<folder>/stage.py` with:

```python
NAME = "feature_engineering"

def run(ctx):   # ctx: common.context.RunContext
    ...
```

`ctx` fields: `run_id`, `cfg` (config/settings.yaml), `input_path`, `output_path` (data lake root), `audit`, `reports_dir`, `as_of` (fixed date from config), `state` (dict).

## Stage order and hand-over

| Stage | Reads | Leaves behind |
|---|---|---|
| ingestion | `data/synthetic/**` | Bronze files, `state`: manifest, contents, catalogue, candidates |
| quality_gates | `state.candidates` | quarantine files, reports, `state.results` |
| storage | `state.results` | Silver, OLAP, OLTP, vector index |
| feature_engineering | Silver, catalogue snapshot (`state.results`, `state.catalogue`) | feature store `data_lake/features/`,  `reports/feture_vectors_<run_id>.json`, `state.feature_vectors` (see `feature_vector.md`) |
| later stages | Silver / OLAP / OLTP in the data lake | their own outputs, documented in a contract file here |
Rules: log through `ctx.audit.log(stage, event, status, **detail)`, never log raw personal data. Read only records that passed the gates (Silver).
