# Structural verification PoC — 2026-12-07

PoC implementation/validation complete. Product adoption is a separate decision.

## Isolation
Worktree: /mnt/c/Users/user/.codex/worktrees/verify-structure-poc/utility-mcp
Windows: C:/Users/user/.codex/worktrees/verify-structure-poc/utility-mcp
Branch: feat/verify-structure-poc
HEAD/base: df4f47ab73db555d22d23d7152626f0372cd12ac

Uncommitted implementation; no commit/merge/push. Actual source snapshots provide dirty-source provenance. No uncommitted prerequisite copied. Current committed Workspace/registration/test policy was sufficient.

Initial original checkout: main, same HEAD, clean. No repository/ancestor AGENTS.md found. Existing three topic worktrees and stale temporary registrations preserved. Initial process check found only Ruff server; later another owner ran middleware tests concurrently.

Final original checkout externally changed to feat/b-boundaries-observations at 50bb26fb4890cd3913a7c2b37e5b2f11901fe08d, modified .gitignore and untracked tests/test_asv_runner.py. This task did not change its checkout/index/source.

DrvFS reports mode-only 100644→100755 differences. Content review uses git -c core.filemode=false status/diff; shared Git configuration was not changed.

## Implementation
New src/utility_mcp/tools/verify_structure.py evaluator, NativeFiles method and READ closed-world entry in independent_rw.py. No new product dependency, DB or endpoint. Existing RW_ROOT/Workspace/Catalog allowlist reused. Contract decisions: docs/verify-structure-poc.md.

Unit functionality owner: tests/test_verify_structure.py, 56 cases. Provider exports and existing runtime profile/catalog/actual READ dispatch boundary updated.

## Validation
- Full pytest: 244 passed, 6 skipped.
- Unit: 167 passed, 3 skipped.
- Integration: 77 passed, 3 skipped.
- Ruff check .: passed.
- Ruff format --check src tests lab: passed, 64 files.
- Ruff format --check .: existing Markdown plan W01–W05 fail; preserved.
- ASV check: passed. Actual ASV: 18 conditions × 3 samples, number=1, rounds=1, all successful.
- Adapter and actual stdio MCP: 108 raw observations; false PASS/source changes: 0/0. Negative FAIL control preserved.

Skips: 3 ast_grep_py unit tests (binding missing); CLI integration UTILITY_MCP_AST_GREP unset; Trail integration UTILITY_MCP_TRAIL unset; binding integration UTILITY_MCP_SG_PY disabled. Configured engine failures would fail, not skip.

Failed attempts: first test established missing API; expected provider catalog changed. Reusing original editable environment loaded old source in child process (1 runtime failure). DrvFS virtualenv caused 15-second MCP startup timeouts (2 failed,32 setup errors before interruption). Final WSL /tmp/utility-verify-structure-venv uses same lock and resolves both environmental issues.

Independent reviewer found no evaluator defect, independently passed 56 tests, and identified duplicate benchmark digest reads. Final measurements remove the bias. Source/lock hashes match final snapshot.

## Workloads
Exact 4/64/256 KiB structural fixtures: four literal target calls across decorator/nested/dead branches; attribute/string/comment decoys; increasing real filler function definitions.

B01: fresh native lines retrieval and local evaluator versus verification.
B02: exact source/version held from prior edit response; prior edit/transfer excluded. Baseline incremental bytes are zero.
B03: new NativeFiles instance; separate actual MCP process/session. Startup/connection time excluded.

Both methods use identical evaluator and expected-version gates (two source observations), with an independent literal count oracle. Adapter bytes are compact UTF8 JSON args/results. MCP bytes are compact SDK call/result models, include duplicate text/structured content, exclude JSON-RPC envelope/framing. No token measurement.

Task time includes evaluator/version gates and payload accounting. ASV wraps adapter task including correctness/preservation assertions. Standalone and ASV timings have separate boundaries.

## Reproduction
Run in this worktree. P=/tmp/utility-verify-structure-venv/bin

    UV_PROJECT_ENVIRONMENT=/tmp/utility-verify-structure-venv uv sync --locked --group benchmark
    $P/pytest -q
    $P/pytest -m unit -q -rs
    $P/pytest -m integration -q -rs
    $P/ruff check .
    $P/ruff format --check src tests lab
    $P/python lab/performance/measure_verify_structure.py

Runner prints a NEW unique directory; use its generated config and never overwrite old results.
Final C=lab/performance/.asv/20261206T203600-3801c44a/asv.conf.json

    $P/asv check --config "$C" -E existing:$P/python
    $P/asv run --config "$C" -E existing:$P/python --bench verify_structure --attribute repeat=3 --attribute number=1 --attribute rounds=1 --machine Windows --set-commit-hash df4f47ab73db555d22d23d7152626f0372cd12ac --record-samples --show-stderr

ASV commit is the base label for a dirty editable existing environment, not a clean commit build or before/after commit comparison. Both algorithms use the saved actual source.

## Evidence
Final run: lab/performance/.asv/20261206T203600-3801c44a/

provenance.json contains source/lock/config hashes, aggregate digest, commit/branch/dirty, Python/executable/platform/filesystem, fixture/checks and engine settings. snapshot/ preserves actual bytes. raw.json/summary.json preserve 108 task observations; results/ preserves all 54 ASV samples/machine metadata; ASV logs, asv-summary.json, negative-control.json and validation.json alongside.

Earlier exploratory runs remain separate. Existing results were not overwritten. This worktree initially had no results at the new target; original-checkout results untouched. Ignored .asv data are non-regenerable evidence; keep them when removing environments.

## Limits
Syntactic counts do not resolve runtime binding. Digest endpoints cannot detect ABA or changes after final read. No hard CPU timeout/process isolation; trusted Workspace, 1 MiB/node limits and CPython parser/recursion limits apply.

Synthetic fixture family and concurrent external work limit performance conclusions. B02 models retained edit source without performing an edit. Startup excluded. Three repeats support median/range only; no p95/token or general latency claim. ≥50% new-query payload reduction is provisional, observed here only.

Next: review product contract, then representative repository/adversarial supported workloads and deployment Python versions. Operator-configured engines can be enabled separately for synergy experiments; integration/merge remains a separate decision.

## Adapter B01 measured comparison

Milliseconds: median [min,max], three repeats.

| Size | Baseline ms | Verify ms | Response bytes | Request bytes |
|---|---:|---:|---:|---:|
| 4 KiB | 2.67 [2.63,3.29] | 2.90 [2.73,3.20] | 4425 → 1085 | 20 → 254 |
| 64 KiB | 45.25 [41.42,60.78] | 35.55 [35.43,59.77] | 67903 → 1085 | 20 → 254 |
| 256 KiB | 176.12 [168.22,190.80] | 173.62 [173.36,180.72] | 270853 → 1085 | 20 → 254 |

64KiB response decrease 98.4%; 256KiB 99.6% for this fixture family. B02 baseline 0 incremental bytes versus verify 254 request+1085 response bytes.

## ASV measured comparison

Milliseconds: median [min,max], three samples.

| Size | Workload | Baseline | Verify |
|---|---|---:|---:|
| 4 KiB | B01 | 2.45 [2.41,2.58] | 2.83 [2.80,2.88] |
| 4 KiB | B02 | 2.50 [2.47,2.91] | 2.87 [2.78,2.95] |
| 4 KiB | B03 | 2.43 [2.43,2.45] | 3.00 [2.90,3.04] |
| 64 KiB | B01 | 38.54 [36.91,39.07] | 34.29 [33.75,34.48] |
| 64 KiB | B02 | 34.11 [33.93,34.89] | 33.55 [33.49,34.63] |
| 64 KiB | B03 | 33.58 [33.56,34.11] | 33.73 [33.66,35.33] |
| 256 KiB | B01 | 147.22 [147.16,151.85] | 143.14 [142.14,149.62] |
| 256 KiB | B02 | 150.94 [147.97,152.33] | 155.64 [143.65,157.93] |
| 256 KiB | B03 | 150.50 [148.10,152.68] | 147.03 [140.86,147.86] |
