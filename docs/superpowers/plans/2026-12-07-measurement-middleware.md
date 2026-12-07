# Measurement middleware integration implementation plan

> Execute inline with superpowers:executing-plans and test-driven-development.

Goal: finish MW00–MW06 on main df4f47a while preserving the current four-endpoint
and calls/responses contracts. Spec: original user request and attached MW00–MW06.
The proposed W01–W07 observation redesign is a separate project.

Architecture: on_call_tool owns a request-local observation scope. Validated
endpoint handlers mark entry using their already-normalized arguments.
This preserves rejection-before-handler exclusion without duplicating validation.
The middleware finishes the observation from ToolResult or a propagated exception.
execution retains _invoke normalization and the historical observe_call benchmark
entry point, but production discover/dispatch have no Measurement dependency.

Constraints: no schema/writer/sqlite_utils/config.toml changes; no controller
stash/commit/reset; preserve SDK 2.3.0/FastMCP 4.2.7, alias/run_id/bytes/drain.

1. Port MW01 probes from 470ac22, update adapter import and current reference index,
   run full baseline and commit tests.
2. RED: integration tests for recording failure isolation, normalized arguments,
   endpoints, validation/unknown exclusion, concurrency and cancellation. Update
   existing execution-observation tests to run the real FastMCP path.
   GREEN: middleware scope + normalized entry marker + pure execution functions.
   Run targeted/full tests, lint/format; commit atomic production cutover.
3. Add identical-boundary ASV benchmarks using actual server.call_tool (baseline
   and candidate), repeated samples and raw results; retain sqlite_writer imports.
4. Update measurement reference and evidence; final independent review, quality
   gates, safe local main integration and tests on merged tree.

Review focus: nested/concurrent contexts; record_call/response/clock exceptions;
BaseException propagation; post-validation defaults/extra arguments; returned
is_error vs raised errors. Existing writer/schema tests retain queue/drain coverage.

Ruling: latest user approval authorizes implementation and local main integration;
do not re-request a workflow choice. Cost if wrong: the original MW contract is
retained rather than implementing the separate proposed redesign.

Ruling: use -c core.filemode=false for Git operations on /mnt/c worktrees; do not
change shared config. This mount cannot represent executable bits consistently.