# Git backend selection evidence
Date: 2026-12-07. Latest user authorizes selecting either library from measurements.
Library runs: library-rust.json and library-pure.json;192 rows/run,5 raw samples/row.
All96 corresponding median pairs/run favored pygit2. These are library primitives,
not full product comparisons. Status scans all changed files; diff/inspect/stage
operate selected1/4/16/all of changed1/16/64/256, with1 or3 selected hunks/file.
Impossible selected>changed cells omitted. all==16 is the same cell as16.
Core256-file batch is not the public MCP100-ref batch. Product batches remain capped100.

Fixtures, source snapshot and both environments lived on WSL native /tmp.
Product editable source resides in desktop worktree; imports warmed before timings.
Pair order alternates P-D / D-P across five rounds; no CPU affinity or cold-cache
claim. GC happens outside timed call. Stage times include raw-index reset, private
index copy, lock, blob/index update, fsync and publication. Oracle is outside timing.
Library stage excludes product authorization, stale checks and complete read-back.

harness-measured.txt is exact executable source snapshot matching raw JSON hash;
copy to .py to execute. rust: run(output,pure=False), pure: run(output,pure=True)
using the corresponding actual wheel environment. Metadata records loaded .so;
pure has none, GIL disabled in both. Early --pure import blocker attempt failed on
_typing (not a performance result); final pure run used real py3-none-any wheel.

Install runtime: Python3.15t, uv sync --locked --group benchmark --group git-experimental.
For pure reproduce, use an independent environment with same locked packages and
install the exact py3-none-any wheel URL/hash in environment.json with --no-deps.
Do not downgrade Python or force-enable GIL.

Dulwich cached apply failed because its1.2.22 _load_patch_target reads worktree
bytes even with cached=True. Successful comparison uses documented fallback B:
apply_patch_hunks+public Index/Blob APIs, one private-index write. Baseline
prepublication failure may leave unreachable ODB blobs; no working files modified.

Existing source/harness hashes, versions and licenses are in environment.json.
Original provider source retained as baseline-provider.txt. Original36-case
git-text-v1 ASV fixture unchanged. Separate full-product results follow.


Product same-contract comparison: product-paired.json uses source0a7c920 vs
fba20cbc, paired5 rounds; product-paired-harness.txt reproduces it.
ASV36 cases/check pass at6683a588; subsequent0a7c920 hardening is not relabeled.
raw-asv.tar.gz/asv-summary.json preserve samples and command receipts.
stdio-costs.json is actual final production transport, all envelopes <=32768.
Final default-only non-editable full suite339 passed/9 skipped; experimental5
comparison tests pass. Product install contains no Dulwich, no automatic fallback.
Final report is ../reports/2026-12-07-git-backend-selection.md.
