# Repository consolidation — 2026-12-07

## Integration

The user requested consolidating all local branches/worktrees into one main
checkout and deleting redundant material.

- Middleware main f2c58d1 retained (source-verified ASV evidence and contracts).
- ASV runner 0eb3f77 + a86738a integrated by merge 5f9af28.
  Conflict in .gitignore resolved by retaining managed-worktree and ASV-temp rules.
  Full combined suite at this step: 227 passed, 6 skipped.
- Original middleware probe 470ac22 has the same test AST as the port, after
  adapter import normalization; all requirement entries exist in the current
  reference. A provenance-only ours merge preserves its parent/history without
  resurrecting obsolete root docs or undoing the current implementation.
- The 11-file structural-verification PoC matched its final measured source
  hashes, passed 244 tests (6 skipped), and was preserved at 60c9df2.
  Merge 44b1e03 integrates it with middleware and ASV: 287 passed, 6 skipped.
  Ruff lint passed; src/tests/lab format passed (73 files).

No remote push, history rewrite, schema change or operational DB migration.

## Evidence preservation before cleanup

562 experiment/source-snapshot files, 4,439,007 bytes, copied into the canonical
checkout's existing lab/performance/runs and lab/performance/.asv paths.
Each source and destination SHA256 matched; conflicting destination data is
rejected rather than overwritten.

The tracked manifest is
../../lab/performance/archive/worktree-consolidation-2026-12-07.json.
Raw experiment data retain their existing ignored-storage policy. They are not
replaced by regenerable ASV environments, bytecode, caches or graph indexes.

## Cleanup criteria

Only linked worktrees with clean tracked/untracked state and branch tips already
reachable from main are removable. Ignored unique evidence is verified against
the central copies immediately before removal. Use non-force Git worktree
removal and safe branch deletion; no reset/stash or forced deletion.

Canonical target: /home/mia/Github/mcp/utility-mcp on main.
Completed removals: measurement-middleware-integration, measurement-middleware,
utility-r00-r08, verify-structure-poc linked checkouts; all five non-main local
branches; two already absent temporary detached registrations.
Keep canonical .env, its usable .venv, active plans, implementations and raw evidence.
Remove only regenerable project caches and duplicate linked-worktree environments.

## Review limits retained

Read-only independent review found no Critical/Important integration blocker.
Deferred minor concerns: AST budgets are applied after compile/parse and thus
are not a hard CPU/memory limit; the actual READ integration case is PASS-only.
Other documented PoC limitations remain: trusted-root path/read races, no ABA
detection or process isolation, syntactic rather than binding-aware counts,
and synthetic timing results that do not prove general performance.
These are preserved experimental limits, not newly claimed guarantees.

Existing whole-repository Markdown format failures in Proposed W01–W05 plans
and absent pyright are documented separately in middleware evidence. No unrelated
plan/dependency changes are included in this consolidation.


## Final result

Canonical repository: /home/mia/Github/mcp/utility-mcp, branch main.
Exactly one registered worktree and one local branch remain.

- Removed four verified linked worktrees, five safely merged local branches and
  two absent temporary registrations. No forced removal or branch deletion.
- Source history remains reachable through main, including 470ac22 and 60c9df2.
- Preserved and hash-verified 562 experiment files (4,439,007 bytes).
- Preserved canonical .env byte-for-byte and its usable .venv.
- Removed only regenerable caches, graph index, duplicate ASV environments and
  stale native-worktree receipt.
- Actual canonical default-environment test run:
  uv run --locked pytest -q --tb=short -> 287 passed, 6 skipped, 16.34s.
- uv run --locked ruff check . -> passed.
- uv run --locked ruff format --check src tests lab -> passed (73 files).
- No remote push. Implementation files did not change after this final test.

Cleanup receipt:
../../lab/performance/archive/consolidation-cleanup-2026-12-07.json.
Full final test output (gzip, byte-preserving):
../../lab/performance/archive/consolidation-final-tests-2026-12-07.log.gz.
