# Git operations final baseline

Inputs: `../benchmarks/git_workloads.py`, git-text-v1, deterministic seed20261207.
This run uses its own `.asv/runtime`, created with the unchanged uv.lock/Python.
Results/cache are under existing ignored `../.asv/git-operations-2026-12-07-final/`.
The curated raw-result archive, environment metadata and report are retained here.
The initial invalid pilot is preserved separately and is not comparable.

Reproduce from the exact source commit listed in environment.json, in a fresh
isolated checkout; create a NEW run directory/config/results path to avoid overwrite.

```sh
UV_PROJECT_ENVIRONMENT=lab/performance/git-operations-2026-12-07-final/.asv/runtime uv sync --locked --group benchmark
PY=lab/performance/git-operations-2026-12-07-final/.asv/runtime/bin/python
$PY -m asv check --config lab/performance/git-operations-2026-12-07-final/asv.conf.json
$PY -m asv run --config lab/performance/git-operations-2026-12-07-final/asv.conf.json --bench git_workloads --machine GitMVP-WSL --record-samples --no-pull --set-commit-hash "$(git rev-parse HEAD)"
```

Existing-environment ASV does not checkout/build arbitrary revisions. For a future
comparison, run each reviewed commit in a separate clean worktree, `uv sync --locked`
into that run's independent environment, use the same stable workload definitions,
record --set-commit-hash and preserve both result sets. Then compare those ASV
result files (`asv compare --config <comparison-config> <base> <candidate>`).
Do not label a changed dirty source with another commit SHA or compare the failed
pilot as if it were an earlier implementation baseline. Product source and harness
hashes in environment.json allow checking source drift. MCP stdio latency is not
measured by these in-process API workloads.

Actual stdio response cost (use a new output file; overwrite is refused):

```sh
$PY lab/performance/measure_git_stdio.py lab/performance/.asv/NEW-stdio-costs.json
```

The retained stdio-costs.json is one observed run. Opaque ref expiry strings can
change serialized sizes by a few bytes; a second run retained under ignored
`.asv/git-operations-2026-12-07-final/stdio-repeat.json` also passed all oracles.
No tokenizer was used. `evidence.json` records curated artifact hashes.

The captured config intentionally records the absolute interpreter used by this
run. In another checkout, update `pythons` to that checkout's locked Python (or
select `-E existing:/absolute/new/python`). Never label the old environment as a
new revision. Update unique result/env/html paths before starting another run.
