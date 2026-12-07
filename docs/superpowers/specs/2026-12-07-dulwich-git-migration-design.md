# Dulwich-first Git migration — design review draft

> Execution authority update: user approved autonomous implementation and made meaningful benchmarking between Dulwich and pygit2 the selection criterion. This supersedes the draft's predetermined Dulwich cutover and further routine approval gates. Paired pure/Rust measurements selected pygit2; .pygit2 identities/default dependency retained, Dulwich remains experimental. No merge/push/deployment performed. See lab/performance/reports/2026-12-07-git-backend-selection.md and execution ledger.

Status: proposed detailed design; final goal authorized, implementation/merge/publication not authorized.
Date: 2026-12-07 (Asia/Seoul). Windows-mounted planning checkout has executable-mode artifacts (100644→100755); content equality is verified with command-local core.fileMode=false, no repository config changed. This document and its companion plan are the only authored changes.

## Intent and scope

Converge on Dulwich as the sole product Git implementation. Keep pygit2 as an isolated, reproducible experimental comparison. Reduce integration work caused by low-level engine differences while preserving the existing safety and response contracts. D00–D04 and D06 are migration scope. D05 (unstage, whole-file stage, new/deleted-file staging and wider Git functionality) is explicitly deferred.

Existing requirement tests remain the behavioral specification; do not assert equal hunk boundaries or patch formatting between engines. Validate exact selected resulting bytes against independent Git CLI blob/index oracles. Git CLI is allowed in fixtures/oracles/benchmarks, never a product backend or automatic fallback.

## Observed repository and authority

Read-only observation on 2026-12-07:
- Repository: /home/mia/Github/mcp/utility-mcp; origin https://github.com/ooMia/utility-mcp.git.
- main: 63bdcfc761742158a639a64d79a66b4cf5a3ac1c; no tracked changes; untracked utility-mcp-worktree-patches.zip retained. SHA256 0702d58a42089e7c7f7a5c3c59f1512d95a80d760fb38185a4041ffc2d0ebb6e.
- feat/git-hunk-tools: fba20cbc2195fd3ee2a2ca934d8d6f39bbda3abc, clean, three commits ahead of main: 5f526db, 051dacd, fba20cb. Registered checkout .lab/worktrees/git-hunk-tools.
- docs/measurement-comparison and test/sqlite-migration-regression: registered checkouts at main SHA, clean. These local names are NOT the remote PR head names.
- Final reobservation: main additionally has untracked lab/performance/archive/runs/check-z8dp69hu/ (ASV archive filenames). This appeared during investigation; this agent ran no ASV/test job and did not determine its origin. Retained without reading/moving/deleting its contents; all tracked bytes and HEADs unchanged, feature and other preexisting worktrees still clean. Treat this as current preserved external state at execution start.
- No repository/ancestor AGENTS.md found in /home/mia/Github/mcp or this repository. User-supplied AGENTS instructions apply. docs/README.md distinguishes proposed plans from reference behavior and retained evidence; docs/reference/integration-tests.md assigns requirement-based unit/integration ownership.
- PR #3: open Draft, docs/measurement-comparison-guide at dbd01bc6ba599a6671795d577f404baaed2a1518; only docs/reference/measurement.md.
- PR #4: open Draft, feat/measurement-asv-smoke at c2b81f15455e96313545b99d9df0227cabe83369; config.toml, lab/performance/run_asv.py, tests/test_asv_runner.py. Its ASV run is PARTIAL, not a passing comparison.
- PRs were read through GitHub connector. No fetch, checkout of their heads, edits, merges or remote writes.
- Planning checkout: C:/Users/user/.codex/worktrees/dulwich-plan/utility-mcp (WSL /mnt/c/Users/user/.codex/worktrees/dulwich-plan/utility-mcp), detached at fba20cbc. Created only to keep main and existing worktrees untouched. No setup/install/tests; no implementation branch created. Native repository tool only supports workspace-relative ignored placement; required desktop worktree location used through WSL Git instead. Attachment API unavailable in this session.

Verified present in feature checkout: src/utility_mcp/tools/git_operations.py, tests/test_git_operations.py, tests/integration/test_git_stdio.py, tests/integration/fixtures/git_checkout.py, lab/performance/benchmarks/git_workloads.py, lab/performance/measure_git_stdio.py, docs/reference/git-operations.md, docs/git-operations-plan.md, lab/performance/reports/2026-12-07-git-operations.md. Final evidence directory lab/performance/git-operations-2026-12-07-final contains environment.json, evidence.json, raw-results.tar.gz, run.log.gz, summary.json, stdio-costs.json and project-asv-check-receipt.json.

Existing reported results (not rerun here): 322 passed / 6 skipped; 36 ASV cases; 64 files metadata 503.426 vs CLI 8.789 ms, task 537.705 vs 22.725 ms. These compare a validated product API with security/refs/pagination to a simpler equivalent-result CLI, not backend-only performance. ASV registered recipe receipt is failed/worktree.verified=false despite process exit 0; generated archive postcondition is separate from passing ASV check/run. Catalog test incident wrote Git names to the operational Measurement DB; corrected test injects temporary Measurement, historical store left untouched.

## Approaches and proposed decisions

Goal (authorized): Dulwich-first; no generic backend runtime. Detailed choices below are proposals for plan approval.
1. A, preferred: public parse_unified_diff/FilePatch/PatchHunk and apply_patches(cached=True) against Repo(root, index_file=private_copy). Hold the REAL checkout index.lock; library per-file writes affect only private index. Validate the full prepared entry map/blobs, revalidate source, publish once and read back.
2. B, conditional replacement within D02: apply_patch_hunks plus public Index/Blob APIs, build private index as one batch. Use only if A fails byte, correctness, capability or measured cost gates. Keep one implementation, record evidence for choosing B; no runtime A/B fallback.
3. Direct apply to live index is rejected: apply_patches writes per file. check=True then apply is not atomic and has TOCTOU. reverse=True can mutate patch objects; do not reuse objects across check/reverse/apply. Current migration uses reverse=False; any future reverse path must recreate/deep-copy patches and prove isolation.

Use current GitOperations module boundary rather than a broad provider-framework refactor. A separate git_index_transaction.py owns only private-index preparation/publish. Retain call-local Repo/Index/patch objects, shared process RLock keyed by resolved checkout index path. Obtain checkout control/index paths from controldir()/index_path(); commondir() is shared ODB/refs location, not the linked worktree index. Reject bare/parent discovery and changed checkout identity.

## External source validation and compatibility

Python stays >=3.15,<3.16 with .python-version 3.15+freethreaded. Candidate dulwich==1.2.22. PyPI JSON rechecked: cp315-cp315t-manylinux_2_28_x86_64 and py3-none-any wheels exist. Existence does not prove runtime compatibility, GIL state or selected optional extensions. D00 records artifact hashes/license/dependencies and tests actual installed pure and Rust-backed variants in separate environments.

Context7 /jelmer/dulwich version 1.2.22 is not indexed; returned current docs were not accepted as pinned evidence. Firecrawl exact tagged sources rechecked:
- https://github.com/jelmer/dulwich/blob/dulwich-1.2.22/dulwich/repo.py — index_file override and controldir/commondir/index_path.
- https://github.com/jelmer/dulwich/blob/dulwich-1.2.22/dulwich/patch.py — byte parser, FilePatch/PatchHunk, apply_patch_hunks, apply_patches and per-file index.write.
- https://github.com/jelmer/dulwich/blob/dulwich-1.2.22/dulwich/index.py — Index semantics/extensions must be exercised in D00/D02; commit_index delegates to commit_tree and stores trees.
- https://github.com/jelmer/dulwich/blob/dulwich-1.2.22/dulwich/diff.py — byte diff routines.
- https://github.com/jelmer/dulwich/blob/dulwich-1.2.22/dulwich/porcelain/__init__.py — status(optional_locks=False,untracked_files="all"); diff(paths=...,staged=...,outstream=...).
- https://pypi.org/project/dulwich/1.2.22/#files and https://pypi.org/pypi/dulwich/1.2.22/json.

Important finding: status uses blob normalization/filter callbacks even with optional_locks=False. That flag prevents optional index refresh, not external filter execution or all side effects. Pre-screen configuration/attributes before normalization; refuse unsupported external filters without running them. If porcelain cannot satisfy a read-only case, use scoped public index/diff APIs under the same contract or fail explicitly. No private API dependency without a separately reviewed reason.

## Product compatibility and identity proposal

Keep the existing four MCP endpoints, input argument names, effects READ/closed and MUTATE/closed, annotations, opt-in root, operator allowlist and error normalization. No new endpoint, runtime selector or fallback.
- Final canonical TIDs: git.status.dulwich, git.diff.dulwich, git.inspect_hunk.dulwich, git.stage_hunks.dulwich. No second unsuffixed name family.
- Preserve git.*.pygit2 as legacy aliases to the same operation; manifest description/labels explicitly say Dulwich backend and legacy alias semantics. Alias is naming compatibility, never pygit2 execution.
- Tool.aliases=(old_pygit2_tid,) uses existing server registration to preserve persistent logical Measurement identity. Original requested TID stays in recorded calls; canonical name and run/source/version inventory establish backend provenance. Old observations must not be relabeled as Dulwich measurements. Test reopening a temporary DB seeded with old names; no schema or operational DB migration.
- Signed payload adds backend="dulwich", protocol=2 and diff-options identity. New provider key and backend check invalidate every old reference/cursor. Caller must rediscover/reinspect after restart/cutover/rollback; cross-engine opaque refs never accepted.
- Development D01/D02 directly instantiate DulwichGitOperations while product wiring still uses the old provider. Only D04 replaces the exported GitOperations implementation and catalog. No candidate product registration before D04.

Preserve complete serialized CallToolResult UTF-8 <=32768 bytes (both text and structured content); JSON-RPC framing/middleware metadata excluded as before. TTL 1800s, ref/cursor max4096, page default/max100, stage refs1..100, tracked entry cap10000, per-file/index8MiB, combined diff64MiB. Never split a file's hunk metadata or a complete inspected hunk; oversize_response on a single oversized item. Whole-index safety/state and selected content byte budgets remain enforced before diff materialization.

## Read architecture and pagination

Normalize/reject paths before content access. status may enumerate metadata broadly, but preflight and patch content work applies only to selected scope; do not follow symlink/gitlink paths. Staged preflight covers removed HEAD-side blobs as well as index. Conflicts remain visible but unstaged writers refuse the entire conflicted index.

Use porcelain.diff with explicit paths and staged=False to BytesIO then parse_unified_diff for ordinary unstaged files. For staged=True, do NOT call porcelain.diff: tagged diff_index_to_tree calls commit_index and writes tree objects to the real object store. Instead use public Index.changes_from_tree with read-only HEAD/index blob lookup and write_blob_diff (or write_object_diff) for selected files, then the same parser; derive existing output coordinates and raw_base64 line payloads without lossy decoding. Hunk format is engine-specific. Build a per-call input snapshot of index/HEAD plus ordered scoped candidate path/mode/content digests and fixed diff options. This detects patch-input changes without a second diff. Cursor binds scope, operation, staged flag, snapshot and offset. Reading source bytes to fingerprint a scope is allowed; rematerializing every patch to fingerprint is not. Document conservative invalidation when inputs change without changing a projected row.

Enumerate candidate file metadata once, lazily create patches for page files plus at most one lookahead, and sign refs only for returned files. Inspect resolves one file, stage resolves unique selected files once. No persistent patch cache; cursor state remains authenticated/stateless. Envelope sizing uses bounded page search (e.g. binary search over prefix length) and final actual serializer assertion, rather than serializing every growing row prefix. No full-diff pass per fingerprint. Preserve limits and explicitly test pagination/stale semantics.

## Index transaction

MVP stages ordinary tracked non-executable text modifications only, no mode change. Reject binary, rename/copy, new/deleted, symlink, gitlink, unsupported filters/attributes/encodings, protected/escaping paths, conflicts, duplicate or overlapping hunks, uninspected/expired/foreign/stale refs. Current no-index unborn repository remains explicit unsupported; existing-index unborn read behavior must be tested without claiming new support.

Acquire actual index.lock exclusively; never remove foreign locks. Under lock revalidate refs, read/copy live index, construct selected fresh FilePatch objects (reverse=False, no fuzz/3way), and apply only to temporary Repo index. Apply against existing staged same-file blob, not HEAD. Compute expected bytes independently of the library apply result, from validated old/context/deletion and selected insertion bytes; validation is not a second competing patch engine.

Validate prepared ALL path/OID/mode entries and selected Blob bytes, then revalidate original raw index digest, HEAD and selected working bytes. Precompute bounded success/uncertainty response before mutation. Single publish: write prepared bytes to owned real lock fd, fsync, atomic replace index, read back all entries/selected blobs plus HEAD/working bytes. Prepublish failure leaves actual index byte-identical; unreachable ODB blobs are allowed. After publish failure or uncertain readback returns outcome=applied_unverified, never misleading retry-safe failure. No automatic restore of an externally changed index or working file.

Read-only metadata preservation includes index raw bytes/stat, refs, ODB, config and lock creation; independent operational telemetry isolation is a separate invariant. Index extensions may be rewritten only when semantically safe and documented. Detect/refuse unsupported mandatory/split/sparse formats before publication; do not silently drop semantics. No power-loss durability or global CAS claim for external HEAD/working writers. Crash may leave owned temp/lock files; no foreign-lock cleanup.

## Gates and evidence

D00 must establish install/runtime/API/license reproducibility without changing Python. D01/D02 require all existing requirement assertions and new oracle/failure tests. D03 compares same-contract product scenarios separately from backend-only microbenchmarks; benchmark CLI remains a simpler reference unless a common safety wrapper is explicitly measured. Preserve git-text-v1 fixture and original36 cases; add a distinct git-selection-v1 matrix for changed1/16/64/256 × selected1/4/16/all, skipping impossible cells explicitly (not zeros), single/multiple hunk and batch variants. Split requests at100 refs; each publication invalidates prior refs, so reacquire fresh diffs/inspections for remaining byte targets; record those calls. A workflow with multiple publications is not one atomic batch. Backends: pure Dulwich, Rust-backed Dulwich, archived pygit2 baseline, CLI. Pure/Rust must show actual loaded modules and post-import GIL state.

No invented latency ratio or percent-success cutoff. Hard gates are exact correctness, no prepublish index corruption, authority/response bounds, no forbidden side effects and reproducibility. Structural work gate: no out-of-scope patch creation, no duplicate per-call patch pass, file-local inspect, unique-file stage resolution, bounded page serialization. Performance gate reports paired samples/variability and memory/FD/response bytes/calls; material regressions or uncertain results block D04 pending explicit review of measured tradeoffs. Do not declare success merely because Dulwich is preferred.

Retain source/harness SHA/digests, fixture digests, versions/lock/license/artifact inventory, execution order, command logs, raw ASV samples and failures. Same filesystem for compared runs: this Windows-mounted planning checkout is not a valid performance environment. Execute approved work in an isolated WSL-native worktree. Development cost records touched code, custom patch/transaction code, nonpublic API usage, test burden and measured effort; no fabricated estimates.

D04 removes pygit2 from product imports/default dependency and adds pinned experimental group with its lock. Preserve exact baseline provider in lab/performance/experimental/pygit2_operations.py with provenance and gated optional imports, independent environment and executable smoke. No generic multi-backend product runtime. D06 documents cutover, aliases, refusal differences, measurements and manual rollback to reviewed previous artifact/environment with fresh refs. Rollback affects product deployment only after separate approval; does not rewind user repository state.
