# orchestration

`pipeline.py` runs the stages listed in `STAGES`, in order, and writes `run_started`, `stage_started`, `stage_finished` (or `stage_failed`) and `run_finished` to the audit log.

## Adding a stage
1. Create `<folder>/stage.py` with `NAME = "..."` and `run(ctx)`. `ctx` is a `RunContext` (`common/context.py`): run id, config, input and output paths, audit log, as-of date.
2. Read what earlier stages left in `ctx.state`, or read files from the data lake. Put your results in `ctx.state` and/or the lake.
3. Add `"<folder>.stage"` to `STAGES` in `pipeline.py`.
4. Add tests under `tests/<folder>/`.

Contract: `contracts/stage_interface.md`.

Run: `python run_pipeline.py --clean`
