# Git backend selection and implementation — 2026-12-07

## Evidence retention note

Under [ADR 0007](../../../docs/adr/0007-lab-structured-results.md), the 15 standalone console logs in the selection evidence directory are retired from the current tree. Their original bytes and the matching historical checksum inventory are recoverable from local commit `00a2b182ca6dab4e3af561fbc4d87656a2e46c36` at the original paths. Receipt `log` fields refer to that historical snapshot. Structured measurement data and the raw ASV archive remain in place; do not interpret the original checksum inventory as a list of current files.

## Decision

Select **pygit2 1.21.0** for the product. Retain Dulwich1.2.22 in the optional
git-experimental group and reproducible laboratory code. The latest user instruction
explicitly changed the success criterion from a predetermined Dulwich cutover to a
meaningful measured choice between the two libraries, followed by implementation.

Each actual Dulwich wheel run has96 matched primitive conditions against pygit2,
five raw samples per condition. All96 median pairs favor pygit2 in both runs.
Median Dulwich/pygit2 time ratios across the declared matrix: Rust3.0915, pure3.1329;
ranges1.427–8.232 and1.508–8.152. These are descriptive paired medians, not confidence
intervals or universal library rankings. Status repeats across selection/hunk cells;
do not interpret the aggregate median as an independent population estimate.

The decision combines consistent measured primitive advantages with reuse of the
already validated product, preserving existing names/dependency/Measurement identity,
and observed Dulwich integration costs. It is not based on the old503ms product
result being intrinsic libgit2 performance.

## What was compared

Python3.15.2 free-threaded, GIL disabled after actual operations; pygit2 1.21.0,
libgit2 1.9.7; Dulwich1.2.22 Rust cp315-cp315t-manylinux_2_28_x86_64 wheel and actual
py3-none-any wheel in separate environments. Rust run loaded three native modules;
pure run loaded none. Versions, wheel hashes, lock/dependencies and installed
license texts/hashes: [environment](../git-backend-selection-2026-12-07/environment.json).

Stable git-text-v1 bytes: seed20261207,256 lines,3 separated edits/file and an
unrelated staged file. Library selection matrix: changed1/16/64/256 × selected1/4/16/all
(valid cells only), selecting1 or3 hunks/file. Each operation uses public APIs and
same scope/fixture. Five rounds alternate P-D / D-P. Fixtures/environments/executed
harness snapshots are on WSL native /tmp. No affinity pinning/cold-cache or
controlled desktop-load claim. Fixture construction, GC and independent full
Git CLI blob/index/worktree/HEAD oracles are outside primitive timers.

Core stage includes raw-index reset on every invocation, cooperative exclusive
index.lock, private index preparation, ODB writes, fsync and one publication.
It excludes product ref authentication, stale revalidation and complete readback.
The256-file core batch is NOT the public MCP100-ref batch; product workflows over100
refs must publish bounded batches and reacquire refs after each publish.

Dulwich cached apply did not work for this index-vs-working fixture:
apply_patches(cached=True) still loads original working-tree content in1.2.22.
This was reproduced, not assumed. Successful comparison therefore uses planned B:
apply_patch_hunks + public Index/Blob APIs and one private-index write. See
[cached apply probe](../git-backend-selection-2026-12-07/cached-apply-probe.json).
Staged porcelain diff also creates ODB trees; read-only product use would need
public lower-level Index/diff adaptation. Pure wheel portability is a real option,
but does not outweigh this measured workload and current integration cost.

## Library primitive medians (ms)

Pygit2 column uses the Rust-run paired baseline; pure run has its own paired baseline
in raw JSON. Do not divide cross-run table columns to claim a paired speed ratio.

| Changed | Selected | Operation | pygit2 | Dulwich Rust | Dulwich pure |
| ---: | ---: | --- | ---: | ---: | ---: |
| 1 | 1 | metadata | 0.587 | 1.753 | 1.791 |
| 1 | 1 | stage_reset | 1.288 | 3.310 | 3.311 |
| 64 | 1 | metadata | 0.556 | 2.117 | 2.493 |
| 64 | 1 | stage_reset | 1.347 | 4.179 | 4.264 |
| 64 | 64 | metadata | 8.933 | 22.576 | 24.112 |
| 64 | 64 | stage_reset | 20.027 | 33.966 | 34.679 |
| 256 | 1 | metadata | 0.667 | 3.061 | 3.167 |
| 256 | 1 | stage_reset | 1.620 | 7.226 | 7.225 |
| 256 | 256 | metadata | 34.648 | 84.140 | 89.767 |
| 256 | 256 | stage_reset | 72.649 | 126.148 | 128.396 |

## Implemented product

Status, diff, complete hunk inspection and exact selected-hunk staging use pygit2.
Existing four MCP endpoints, git.*.pygit2 TIDs, opt-in root, allowlist/effects,
Measurement identities and32KiB complete result envelope contract remain.

Changes: scope preflight before content diff; lazy per-file patch materialization
with at most one budget lookahead; one-file inspection; unique-file resolution
under the index lock; explicit buffer ownership; input-based stateless cursor
fingerprints without a duplicate patch pass; linear diff row-size accounting and
binary search for status pages. Byte limits, complete items and stale refusal
remain. Snapshot input bytes are reread for consistency; there is no persistent
patch cache and status/index metadata may still scan the repository.

Existing private-index transaction retained and hardened. Independent review found
and tests reproduced an external working-byte edit race and core.filemode=false
regression; both fixed. Also normalize unsupported mandatory/split index formats,
retain optional extension entry semantics, preserve absent core.filemode Git default,
and enforce index byte limit before native parsing. Prepublish failure preserves
the live index; postpublish uncertainty returns applied_unverified. No global
HEAD/working-tree CAS, foreign-lock cleanup or power-loss durability promise.

## Same-contract product paired comparison (ms)

Same existing Scenario methods/projections/serialization and byte/index oracles,
same environment and matching fixtures. Five rounds alternate old/new order.
Baseline source fba20cbc2195fd3ee2a2ca934d8d6f39bbda3abc; final product source
0a7c920d3609eca01f2ec368f27cea8bfc8f8b1d. Baseline provider source is archived.
Task includes all metadata pages, inspection, stage/reset, serialization and
independent CLI verification; it is not stdio wire latency.

| Changed | Operation | Baseline | Final product | Baseline/final |
| ---: | --- | ---: | ---: | ---: |
| 1 | metadata | 2.095 | 2.086 | 1.00× |
| 1 | inspect | 1.308 | 1.609 | 0.81× |
| 1 | stage | 3.323 | 2.869 | 1.16× |
| 1 | task | 19.738 | 18.759 | 1.05× |
| 16 | metadata | 43.370 | 20.406 | 2.13× |
| 16 | inspect | 2.033 | 1.730 | 1.18× |
| 16 | stage | 4.836 | 3.051 | 1.59× |
| 16 | task | 71.063 | 42.231 | 1.68× |
| 64 | metadata | 524.196 | 144.516 | 3.63× |
| 64 | inspect | 4.403 | 1.915 | 2.30× |
| 64 | stage | 8.763 | 3.644 | 2.40× |
| 64 | task | 567.137 | 173.822 | 3.26× |

At64 files, metadata decreases524.196→144.516ms (3.63×), task567.137→173.822ms
(3.26×). One-file inspection regresses1.308→1.609ms in this run; small inputs do
not uniformly improve. No arbitrary target ratio was invented; exact correctness,
authority/byte bounds, side-effect isolation and reproducibility were hard gates.

The historical10pages×2diff passes×64files=1280 materializations is a theoretical
count, not a profiler result. New structural tests assert page-only+lookahead
materialization, one-file inspection and one resolution per unique stage file.
The product is still much slower than a simpler CLI reference for full metadata;
do not interpret that residual safety/protocol cost as backend-only overhead.

## ASV and actual stdio

Original36 git-text-v1 ASV cases all passed,5 raw samples each; check passed.
Measured source6683a588c837f7b29af3cc58321a69c0d3e20b86. Later0a7c920 hardening adds
absent-config fallback and pre-native index size guards; same-contract paired run
above uses that final source. Do not silently label the earlier ASV run as final SHA.

ASV64-file metadata about136ms and task154ms; CLI about10.3ms and34.8ms,
respectively. Different timing boundaries from the paired product table; keep them
separate. Raw samples/config/logs/commands in the evidence directory and
[ASV raw archive](../git-backend-selection-2026-12-07/raw-asv.tar.gz).
ASV launcher redirects only its machine metadata file to /tmp; it does not alter
product or benchmark behavior. Initial missing-config and unsupported check --bench
attempts are retained as failed setup attempts, not successful measurements.

Actual final production stdio byte/oracle check:
| Changed | Calls | Sum CallToolResult bytes | Largest bytes |
| ---: | ---: | ---: | ---: |
| 1 | 5 | 9864 | 4883 |
| 16 | 7 | 87933 | 28896 |
| 64 | 15 | 339069 | 28896 |

All results <=32768 complete UTF-8 bytes.64-file calls14→15 and aggregate bytes
increase versus historical baseline: backend/protocol-tagged refs and conservative
page sizing cost an extra page. This is reported rather than hidden behind latency
improvement. No tokenizer or stdio latency timing was used.

Core-run process peak RSS125120KiB Rust run /130512KiB pure run includes both
libraries and the product import; it is NOT an isolated per-library memory ranking.
FD counts were recorded for every cell, with no increase beyond the declared
one-FD tolerance. Memory attribution/cold-cache/binary/rename/filter/new-file
performance remain unmeasured; no broader claim is made.

## Verification and reproducibility

Baseline:322 passed/6 skipped. Full experimental environment after main implementation:
340 passed/6 skipped. Final hardening:49 Git requirement tests passed. Final default-only
non-editable package full suite:339 passed/9 skipped; three additional skips are
Dulwich-only cases because the optional package is absent. Final experimental
comparison suite:5 passed. Installed module bytes match final source and GIL remains
disabled with no Dulwich present; product Requires-Dist contains only FastMCP/pygit2.
Ruff lint/format and sdist/wheel build passed; actual stdio independent oracle passed.
Default-only wheel does not require Dulwich; experimental cases skip only when
optional dependency is absent. Tests use temporary Measurement/XDG_STATE_HOME and
catalog factory guards; operational DB untouched.

[harness snapshot](../git-backend-selection-2026-12-07/harness-measured.txt),
[library Rust raw](../git-backend-selection-2026-12-07/library-rust.json),
[library pure raw](../git-backend-selection-2026-12-07/library-pure.json),
[product paired raw](../git-backend-selection-2026-12-07/product-paired.json),
[stdio detail](../git-backend-selection-2026-12-07/stdio-costs.json).
Source/config/runtime fingerprints, logs and SHA256SUMS accompany these artifacts.
Use independent locked environments and new result paths; never label dirty source
with another SHA or overwrite historical evidence. Experimental backend dispatch
exists only in lab, never as a product fallback.

## Outcome and remaining scope

Success criterion met by an evidence-based library choice and implemented/verified
original four-operation MVP. D04 unconditional Dulwich cutover/alias migration was
superseded by user-authorized selection, not left as pending work. D05 unstage,
whole-file stage and broader change-type support remain separate follow-ups.

Implementation retained in isolated feat/git-backend-selection branch. No main
merge, remote push, PR change, deployment or operational DB migration. Main ZIP
and externally generated archive preserved. Rollback is previous artifact/environment
with fresh refs, never rewriting user repository HEAD/index.

Reevaluate with explicit new requirements, platform/wheel constraints or materially
different measured workloads. A full Dulwich MCP provider was not built: this choice
rests on comparable primitives, correctness probes and integration cost plus
same-contract validation of the selected product, not a fabricated full-provider
Dulwich comparison. Existing tests alone do not prove all future Git behavior.
