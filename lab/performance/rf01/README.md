# RF-01-CONC-P01
Throwaway, non-adoption experiment. Production sources/configuration/lock are unchanged from
`63bdcfc761742158a639a64d79a66b4cf5a3ac1c`. Do not merge or adopt its lab monkeypatches as runtime architecture.

Spec and frozen hypotheses: ../../../docs/superpowers/specs/2026-12-08-rf01-concurrency-poc-design.md.
Plan: ../../../docs/superpowers/plans/2026-12-08-rf01-concurrency-poc.md.
Results: report.md (written after formal runs). evidence/ contains sanitized structured raw samples,
phase records and logs; no operational DB or private source payloads.

Reproduce on the same WSL host in an independent worktree. Select a NEW RF01_ROOT and RF01_OUTPUT,
and set RF01_PYTHON to an installed locked-compatible free-threaded Python. env.sh refuses an existing
unowned/symlink root and clears inherited UTILITY_MCP_* settings. It never copies credentials.

```sh
export RF01_ROOT=/tmp/rf01-reproduction-unique
export RF01_OUTPUT="$PWD/lab/performance/runs/rf01-reproduction-unique"
export RF01_PYTHON=/home/mia/.local/share/uv/python/cpython-3.15.2+freethreaded-linux-x86_64-gnu/bin/python3.15
bash lab/performance/rf01/env.sh /home/mia/.local/bin/uv sync --locked --all-groups
bash lab/performance/rf01/env.sh python -m pytest -q tests lab/performance/rf01/test_admission.py
bash lab/performance/rf01/env.sh python -m lab.performance.rf01.matrix --smoke
# Use another NEW RF01_OUTPUT for formal run; existing raw result paths are never overwritten.
bash lab/performance/rf01/env.sh python -m lab.performance.rf01.matrix
bash lab/performance/rf01/env.sh python -m lab.performance.rf01.asv_run
```

ASV uses the stable benchmarks/ discovery directory and the same installed locked existing interpreter
for all modes. Existing fixed baseline/target profiles select different historical APIs and cannot select
these mode parameters, so this lab runner records explicit commands/config and samples without changing
run_asv.py or its profiles. No baseline wheel is mislabeled: B0/B1/B2 are parameters of the same
candidate lab harness over byte-identical baseline product code. ASV labels that harness commit.

Rulings and review:
- Approved spike scope is executed inline; pre-registration is separate from product design approval.
- Per-command core.filemode=false handles v9fs executable-mode artifacts without changing shared Git config.
- Independent reviewer caught DB override, B1 worker count, query-size oracle, unequal traces and missing
read/write race. They were addressed before formal measurements; RED logs preserve the two false-evidence defects.
- Native Task.cancel bypasses AnyIO worker shielding in the unguarded control. B2 retains a child that owns
resources until completion; cancelling a caller is not rollback. A pre-start reservation leak was reproduced
and fixed with task completion ownership.
- Trail Vite wrapper initially rejected fixture builds. The same installed 0.30.5 package direct Node entrypoint
was then run without credentials: two-scope KeyError and post-publication freshness failure were reproduced.
Trail parallel safety remains NOT_VERIFIED. No provider/CLI product repair was made.
- Lab-only lint exceptions cover dynamic fixture signatures, fixed trusted CLI paths, explicit oracle assertions
and seeded sampling. No product lint configuration changes.
- Full process CPU/RSS includes server startup, warmup and drain; cell CPU is Linux scheduler ticks and
sampled RSS/CPU have 10ms resolution. Serialization phase is application JSON/model preparation, not separately
observable MCP transport encoding. Client response size is reserialized SDK result bytes, excluding framing.
- Unsafe/unconfigured Trail/CLI/bindings and absent Git provider receive no threaded safety claim.

Corrected run: see spec infrastructure amendment. Initial evidence/matrix is INVALID after stdio
cap1 deadlock. Only evidence/corrected/matrix supports final performance analysis. B1 uses a separate
standard tool-call limiter around native FunctionTool.run; transport's default limiter is unchanged.
