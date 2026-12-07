# Git operations execution ledger
Base 63bdcfc761742158a639a64d79a66b4cf5a3ac1c, feat/git-hunk-tools,
/home/mia/Github/mcp/utility-mcp/.lab/worktrees/git-hunk-tools.
Native connector reused registered clean checkout. Original untracked archive untouched.
Baseline: 287 passed, 6 skipped, Python 3.15.2 free-threaded.

1. GIT-01..07 real Git fixture tests (RED), then byte-preserving provider (GREEN).
2. Opt-in catalog and actual stdio workflow and refusal integration.
3. Deterministic ASV fixtures, equivalent CLI result/oracle, isolated recorded run.
4. Quality recipes, review, decisions and measured report.

Ruling: reuse existing topic worktree and naming; no second checkout.
Ruling: user explicitly authorized recommended choices without more design gates.
Review focus: EOF/CRLF coordinates, whole-index stale checks, foreign refs,
attributes/filter refusal, repeated stage setup and equivalent timing boundaries.

Tasks1–4: implemented; 317 passed,6 skipped; ruff and uv build passed before
review follow-ups. Review found gitlink dereference and staged HEAD-side budget
gaps; added real-Git regressions for a single fix pass.
Pilot ASV: check passed, full execution underway; CLI inspect fixture failed
with empty patch after reset. Failure is not a zero-time result. Investigate
stat-cache restoration and validate every reset before final measurement.
Final minor (deferred): fresh unborn checkout without Index is unsupported.
Final minor (deferred): performance fixture covers LF text replacements; do not
generalize measurements to unsupported changes or stdio latency.

Final review fixes: gitlink OID lookup skipped; staged preflight covers HEAD-side
removed/replaced blobs. Three regression failures observed before fixes.
Pilot fixture: reproduced empty CLI patch immediately after setup/reset. Changed
fixture edits to length-changing `changed`; added reset/repeated-stage regression
and post-reset oracle parity. Initial draft fixture results are invalid, not a
performance comparison. Final rounds1/repeat5/number1/warmup0 records five samples.

Completed: source5f526db43c7f6334ffe20176c0652bf879c4f2ec signed and verified.
Final full suite322 passed,6 skipped; unit218/3,integration104/3. Project recipes
lint/unit/integration passed with verified source/checkout identity.
Final ASV check and all36 parameter cases passed,5 raw samples each,number1.
Source/product/harness hashes unchanged across timing. Dedicated locked environment
and explicit --set-commit-hash used. Curated raw JSON/log/sample report retained.
Actual stdio workflows checked independently twice; every result<=32768 bytes.
Measured64-file metadata503.426ms vsCLI8.789ms, E2E537.705ms vs22.725ms.
No broad optimization: full-diff/page/ref cost is now a measurable follow-up target.
No merge,push,original checkout mutation or worktree deletion performed.

Final isolation correction: catalog unit test had invoked Measurement.from_environment
and registered four Git tool names in /home/mia/.local/state/utility-mcp/measurement.sqlite3.
No default-path Git fixture or benchmark data was used, but this catalog metadata
write violated the intended test isolation. A factory-rejection guard reproduced
the failure; explicit temporary Measurement with finally-close fixes the test.
Existing DB metadata was inspected read-only and left untouched afterward; no
unsolicited deletion/rollback of that store. ASV product/harness source remains5f526db;
only this test isolation and evidence/helper/docs change after measurement.

Final registered ASV check: process0, connector state failed/verifiedfalse because
the standard runner emitted an untracked archive. Original/source HEADs and tracked
files were unchanged. Preserved that generated archive under existing ignored
.asv/runs/check-bqgga592/generated-archive, restored clean status without policy
edits or deleting data. See project-asv-check-receipt.json; receipt not overridden.


Backend selection follow-up (user-authorized,2026-12-07): chose pygit2 from paired
Dulwich pure/Rust comparisons; optimized scoped reads and preserved staging.
See lab/performance/reports/2026-12-07-git-backend-selection.md. Detailed original
Dulwich-first draft is historical and superseded by benchmark-driven selection.
