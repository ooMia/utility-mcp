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
