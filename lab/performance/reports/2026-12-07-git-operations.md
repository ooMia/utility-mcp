# Git operations MVP and performance baseline — 2026-12-07

## Result and provenance

Implemented source: `5f526db43c7f6334ffe20176c0652bf879c4f2ec` (signed, locally verified).
Base: `63bdcfc761742158a639a64d79a66b4cf5a3ac1c`; branch `feat/git-hunk-tools`.
Checkout: `/home/mia/Github/mcp/utility-mcp/.lab/worktrees/git-hunk-tools`.
Original main and other checkouts were not modified, merged, pushed or removed.
A test telemetry side effect is recorded explicitly below.

Python3.15.2 free-threaded, GIL disabled; pygit2 1.21.0; libgit2 1.9.7.
WSL2 Linux6.18.58.1, Intel i7-12650H. Exact CPU/OS/lock/dependency/wheel/license
inventory and source hashes: [environment](../git-operations-2026-12-07-final/environment.json).
ASV0.6.6 in a dedicated uv.lock-synced existing environment, not a clean ASV wheel build.
The measured product/harness tree was committed and clean before generated output.

## Verification

Baseline:287 passed,6 skipped. Final:322 passed,6 skipped.
`uv run --locked ruff check`; `uv run --locked ruff format --check`; `git diff --check` passed.
`uv run --locked pytest -m unit -q`:218 passed,3 skipped.
`uv run --locked pytest -m integration -q`:104 passed,3 skipped.
`uv build`:sdist and wheel built. Registered project recipes lint,unit,integration also
succeeded with verified worktree identity; integration recipe used xdist (104/3).
The first dirty-worktree recipe attempt was refused; after source commit the exact
same worktree was accepted. No config or ignore policy was weakened.
Independent review found gitlink dereferencing and staged HEAD-size budget defects;
real-Git tests reproduced3 failures, fixes passed. Coordinate/EOF and byte preservation
were checked with real temporary repositories and independent Git CLI blob/diff oracles.
Unborn checkout without Index remains unsupported; synthetic ASV coverage is LF replacements.

## Timing contract

Stable workload `git-text-v1`, seed20261207, changed files1/16/64,3 separated Hunks
per256-line file, plus an unrelated pre-staged file. Source/working content digests
are in stdio-costs.json; fixture builder is shared by ASV and stdio measurement.
Warm fixtures, call-local repository opening included; OS cache/desktop load uncontrolled.
Number1,repeat5,rounds1,warmup0; five raw samples per case, seconds. No affinity pinning.
Fixture creation and independent parity oracle are outside micro timings.
Both backends project and JSON-serialize equivalent semantic results. Product refs,
envelope checks and safety protocol remain inside product API timings; CLI is an
equivalent-result fixture reference, not an identical MCP authority protocol.
CLI stage includes apply-check/apply and full index-entry/target blob/working/HEAD read-back.
Stage timing includes raw fixture Index restoration on EVERY invocation. E2E includes
reset,status,all metadata pages,inspection,stage,independent verify and serialization.
These are API/task timings, not measured stdio transport latency; startup is excluded.

## Measured medians and variability

Ratio=pygit2/CLI; below1 favors pygit2. Ranges are observed min–max of5 samples,
not a confidence claim. All36 cases passed; no missing/error item is represented as0.

| Workload | Files | pygit2 ms (min–max) | CLI ms (min–max) | Ratio |
|---|---:|---:|---:|---:|
| time_status | 1 | 0.616 (0.598–0.880) | 1.512 (1.449–1.773) | 0.41× |
| time_status | 16 | 1.621 (1.474–1.747) | 1.989 (1.893–2.156) | 0.81× |
| time_status | 64 | 5.493 (5.280–6.585) | 2.198 (2.077–2.416) | 2.50× |
| time_diff_hunk_metadata | 1 | 1.602 (1.485–1.958) | 1.539 (1.461–1.773) | 1.04× |
| time_diff_hunk_metadata | 16 | 41.584 (39.912–42.452) | 3.472 (3.404–3.667) | 11.98× |
| time_diff_hunk_metadata | 64 | 503.426 (498.268–515.136) | 8.789 (8.571–9.852) | 57.28× |
| time_inspect_hunk | 1 | 0.903 (0.852–1.008) | 1.491 (1.447–1.874) | 0.61× |
| time_inspect_hunk | 16 | 1.609 (1.542–1.831) | 1.891 (1.804–2.232) | 0.85× |
| time_inspect_hunk | 64 | 3.781 (3.432–3.864) | 2.001 (1.869–2.076) | 1.89× |
| time_stage_hunks | 1 | 2.578 (2.431–3.050) | 6.385 (6.045–7.299) | 0.40× |
| time_stage_hunks | 16 | 3.995 (3.819–4.758) | 7.285 (6.940–8.386) | 0.55× |
| time_stage_hunks | 64 | 8.098 (7.834–8.976) | 7.470 (7.090–8.996) | 1.08× |
| time_task | 1 | 9.993 (9.245–10.457) | 14.948 (14.198–15.989) | 0.67× |
| time_task | 16 | 52.674 (51.036–54.063) | 17.718 (16.634–18.783) | 2.97× |
| time_task | 64 | 537.705 (526.666–542.494) | 22.725 (22.353–24.215) | 23.66× |
| time_repo_open | 1 | 0.173 (0.162–0.193) | 1.336 (1.136–1.349) | 0.13× |
| time_repo_open | 16 | 0.206 (0.164–0.225) | 1.510 (1.490–1.703) | 0.14× |
| time_repo_open | 64 | 0.212 (0.195–0.242) | 1.552 (1.469–1.616) | 0.14× |

Small-fixture status,inspection,stage and E2E are faster than this CLI reference.
That advantage does not extend to all sizes.64-file metadata and E2E are materially
slower; source inspection identifies full diff regeneration for pagination plus
per-row signing/envelope serialization as plausible contributors, not an isolated
causal benchmark. Scope-aware regeneration or smaller stateless refs are follow-up
hypotheses; this task does not claim an optimization or set an arbitrary target %.

## Actual stdio cost

`measure_git_stdio.py` runs the production server and independent Git oracle.
Counts include status,all diff pages,inspect,stage,post-status; bootstrap/discovery
and JSON-RPC framing are excluded. Sizes are actual serialized CallToolResult UTF-8
bytes, including text+structured content. Token counts were not measured.

| Changed files | MCP calls | Sum result bytes | Largest result bytes |
|---:|---:|---:|---:|
| 1 | 5 | 9608 | 4691 |
| 16 | 7 | 84565 | 32127 |
| 64 | 14 | 324927 | 32143 |

All results fit the provider32KiB budget. Every final index and all working fixture
files were independently checked. [Detailed calls](../git-operations-2026-12-07-final/stdio-costs.json).

## Raw evidence and reproduction

[Config and commands](../git-operations-2026-12-07-final/README.md);
[raw ASV JSON archive](../git-operations-2026-12-07-final/raw-results.tar.gz);
[five samples per case](../git-operations-2026-12-07-final/summary.json);
[ASV log](../git-operations-2026-12-07-final/run.log.gz).
Live results:lab/performance/.asv/git-operations-2026-12-07-final/results/GitMVP-WSL/5f526db4-env-6a74039bd664279135a712bfe7186b4e.json.
ASV check and full run both exited0; --record-samples and --set-commit-hash were used.
For future commit comparisons, use separate clean worktrees, matching fixture/timing
definitions, locked environments and unique result paths. Existing-env ASV does not
automatically rebuild another commit; do not label dirty inputs as a revision.

The initial [pilot](../git-operations-2026-12-07/README.md) exited1. Reproduced empty
CLI patches after same-length edits and raw Index reset made that draft invalid.
Changed fixture edits to length-changing data, added repeated reset/stage tests and
post-reset parity assertions. Pilot values are excluded from every table above.

## Implementation decisions and remaining limits

[API, alternatives, freshness,locking,budgets and reevaluation](../../../docs/reference/git-operations.md).
Only ordinary tracked non-executable text modifications can stage. Unsupported types,
filters/attributes and conflicts are refused. Reads have repository-metadata preservation
tests. Stage writes ODB blobs+Index, preserves existing entries and working bytes, and
returns applied_unverified on post-write uncertainty. Cooperative index.lock and process
locks do not exclude arbitrary external working-file/HEAD writers or provide global CAS.
No performance conclusion is generalized to binary/rename/new/deleted/conflicted files,
cold filesystem caches, another machine or actual user repositories.

## Changed files

Source:src/utility_mcp/tools/git_operations.py; opt-in wiring in tools/__init__.py and server.py.
Dependency:pyproject.toml,uv.lock. Tests:test_git_operations.py,test_server.py,
integration/fixtures/git_checkout.py,integration/test_git_stdio.py.
ASV:asv.conf.jsonc,benchmarks/git_workloads.py,benchmarks/README.md and dedicated run config.
Documentation:README.md,docs/git-operations-plan.md,reference/git-operations.md,
reference/integration-tests.md. Evidence:pilot/final run directories and this report.
Additional stdio measurement helper is evidence-only; it does not change measured product source.

## Test isolation incident and correction

The catalog unit test initially called build_server without a temporary Measurement.
This registered four `git.*.pygit2` catalog names in the default store
`/home/mia/.local/state/utility-mcp/measurement.sqlite3`. No Git fixture repository
was that store, and benchmark/stdio telemetry was already isolated, but the catalog
metadata write violated the requested isolation. The final test rejects the default
factory and explicitly supplies/closes a temporary Measurement. Guard RED→GREEN
and the full suite were rerun. Existing default-store metadata was not deleted or
rolled back. The measured product and ASV workload remain exactly source5f526db;
the test-only isolation correction is in the following evidence commit.

## Registered ASV check receipt

The final registered `asv_check` recipe ran ASV check successfully (process0),
but its connector receipt is **failed / worktree.verified=false**. Inspection
showed unchanged source/original HEADs and clean tracked files; the existing ASV
runner had created only an untracked archive under archive/runs/check-bqgga592.
That generated archive (including its automatic own-checkout config snapshot) was
not committed. It was preserved by moving it into the existing ignored
`.asv/runs/check-bqgga592/generated-archive` path; checkout then returned clean.
No original checkout config or other session changes were copied into this worktree.
This is recorded separately from the independently successful final ASV check/run;
the connector's failed postcondition receipt is not relabeled as success.
