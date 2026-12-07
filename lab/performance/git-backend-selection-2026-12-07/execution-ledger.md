# SDD ledger — plan: docs/superpowers/plans/2026-12-07-dulwich-git-migration.md
User approval: implementation and autonomous library selection from meaningful benchmark evidence; no further routine approval required.
Ruling: latest user instruction supersedes Dulwich predetermined cutover. Benchmark both first; implement selected library, preserve unselected as experiment. Cost if wrong: rerun product-equivalent measurements.
Ruling: reuse already isolated desktop worktree at required location; environments/fixtures/benchmark source snapshots under WSL /tmp. Use command-local core.fileMode=false only. No shared config edits.
Pre-flight D00→D01: pinned candidate APIs and baseline needed; compare before selecting product backend.
Pre-flight D01→D02: preserve existing public method/ref/schema shape; engine-specific patch classes remain internal.
Pre-flight D02→D03: actual full-product contract timings separated from library primitive timings.
Pre-flight D03→D04: backend choice now conditional on evidence; no assumed Dulwich rename.
Pre-flight D04→D06: selected default dependency, source provenance and library-specific IDs must agree.
Task D00: in_progress.

Ruling: installed Dulwich1.2.22 apply_patches(cached=True) calls _load_patch_target without cached index source, reading working-tree bytes; fixture fails. Compare B (apply_patch_hunks + public Index/Blob) rather than known incorrect cached path. Retain failure diagnostics.

D00: baseline full suite 322 passed/6 skipped; CPython3.15.2t GIL disabled after both native imports. Dulwich1.2.22 actual pure and Rust wheels tested.
D03 preliminary: two paired runs,192 rows each,5 samples each row;96/96 pairwise conditions favor pygit2 in each run. Median D/P ratios Rust3.0915,pure3.1329. Raw JSON retained.
Ruling: choose pygit2 per latest user's benchmark-dependent goal. D04 Dulwich canonical/dependency/alias cutover superseded; existing .pygit2 identities retained. Dulwich only git-experimental dependency and lab APIs. No generic product runtime.
D01-D02: new contracts RED3 failures/3 existing passes, then GREEN40 Git requirement tests; scoped patch ownership and file-local queries implemented.
Ruling: existing private-index transaction retained rather than extracted into a new helper; selected pygit2 implementation already owns boundary and tests pin it. Cost: one large module, avoiding duplicated transaction framework.
Ruling: library benchmark uses direct paired samples in addition to retained ASV suite; original36 ASV cases remain unchanged and will be rerun on final product. Full product timings compared separately; no backend-only claim from old503ms.

D00: complete; paired environments and actual wheel/GIL/license inventory retained.
D01: complete selected pygit2 scoped status/diff/inspect; response/ref contracts tested.
D02: complete; original private-index path hardened, review race and core.filemode failures RED→GREEN;47 then49 Git tests pass.
D03: complete; paired library384 rows1920 raw samples total, paired product30 rows150 samples, ASV36 cases/check, actual stdio all oracles pass. CLI is simpler reference.
D04: complete per superseding user approval: pygit2 remains sole product; Dulwich only optional laboratory group. No aliases/history/operational DB migration.
D05: deferred by scope (unstage/whole-file/new change types), not an incomplete migration requirement.
D06: complete: report/raw evidence, rollback contract, final default-only339/9 full suite, experiment5/0, lint/format/build checks pass.
Final review: fresh reviewer found2 Important issues; both reproduced and fixed; no Critical findings. No deferred minor code findings. Added absent-config and preparse budget hardening with tests.
Ruling: keep branch/worktree as-is per explicit no-main/no-remote constraint; no finishing permission/menu needed. Preserve execution evidence/ledger rather than deleting it.
