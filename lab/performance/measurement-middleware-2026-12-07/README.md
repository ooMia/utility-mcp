# Measurement middleware implementation and ASV evidence

Date: 2026-12-07 (Asia/Seoul).

## Scope and implementation

Baseline main: df4f47ab73db555d22d23d7152626f0372cd12ac.
Performance candidate: fb8618f84ac3d664bf64a31882ebbb399eaab2d1.

- MW00: current committed execution/identity baseline established; controller work preserved.
- MW01: 470ac22 probes selectively ported; current adapter import and reference index used.
- MW02–03: middleware owns a request-local ContextVar scope; validated endpoint handlers
  start it with normalized arguments. discover/dispatch use _invoke without Measurement.
- MW04: real production path covers endpoints, identity/alias/run/session, byte counts,
  ordinary errors, cancellation, concurrency, nesting, validation exclusion, submission and
  clock failure isolation, full/blocked queue, SQLite IO failure and lifecycle/drain.
- MW05: identical-boundary ASV samples and saturation workload below.
- MW06: reference docs and independent whole-branch review completed.

Production source changes: middleware.py, execution.py, server.py.
measurement.py, sqlite_utils.py, writer/schema and config.toml are unchanged from main.
server.observe_call/result remain the historical ASV compatibility interface.

## Verification

Actual WSL commands used locked environments. Full suite: **211 passed, 6 skipped**
in 24.66s after review fixes; skips are existing optional engine/binding tests.
The initial current-main suite after probe port: 193 passed, 6 skipped.

- uv run --locked pytest -q --tb=short: pass.
- uv run --locked ruff check .: pass.
- uv run --locked ruff check src tests lab/performance/benchmarks/measurement_middleware.py: pass.
- uv run --locked ruff format --check src tests lab/performance/benchmarks/measurement_middleware.py: pass.
- Historical sqlite_writer ASV --quick --dry-run: completed with exit 0; compatibility smoke only, not performance evidence.
- uv run --locked pyright: cannot spawn; executable is not in the locked environment.
- uv run --locked ruff format --check .: baseline and candidate both fail on the same
  five unmodified Proposed W01–W05 Markdown code examples. Raw baseline/candidate logs
  are preserved. No formatting change to that separate plan was included.

Use UV_PROJECT_ENVIRONMENT=/tmp/utility-middleware-integration-venv for quality runs;
dependencies live on WSL, source stays in the isolated Windows worktree.

## Independent review and verification fixes

A fresh reviewer found no Critical/Important production defect. Two initially minor
validation findings were regraded Important because they could allow false evidence:
1. ASV previously accepted zero calls == zero responses. A regression test removed
   both tables' rows and failed against that gate (DID NOT RAISE). The fixed gate
   compares actual rows against successful priming + measured calls (or zero for
   disabled recording); the test then passed.
2. The nested test entered the parent before nesting. Parent entry is now after
   the inner call. A temporary source mutant omitting ContextVar.reset failed with
   only exec_tool recorded; real code passed with exec_tool then list_tools.

These fixes and the full 211-test green suite are in fb8618f. No deferred minors.
Reviewer did not independently assess performance or unavailable static typing;
ASV evidence below is the executor's actual measurement.

## ASV method

Benchmark: ../benchmarks/measurement_middleware.py. ASV raw JSON is in raw/.
Both revisions run exactly the same benchmark code and installed lockfile versions,
on the same Python/environment path and SQLite temporary filesystem. The baseline
snapshot was exported with git archive; uv run --locked --group benchmark --project
<snapshot-or-candidate> installs each revision in the same /tmp benchmark environment.
ASV uses -E existing:/tmp/utility-middleware-benchmark-venv/bin/python, --record-samples,
--set-commit-hash <observed-full-sha>, --no-pull, and --append-samples on the second
trial for each revision. The setup guard verifies the expected execution API.

Trials ran baseline–candidate–candidate–baseline, 7 repeats x 2 process rounds
per trial, number=1, warmup_time=0: 28 samples per timing case per revision.
A priming call is outside timing. Each sample times 32 actual FastMCP calls;
setup, close/drain and wire transfer are outside timing. Concurrent calls retain
the existing inline runtime. Enabled teardown checks every successful call has a
request and response, zero drops and zero write failures. Disabled controls use
the same server with record_call returning None, isolating submission cost.

Initial PYTHONPATH-based attempts were discarded: ASV isolates PYTHONPATH and
the source guard detected a wrong revision. Only the four successful,
source-verified final logs/results copied here support the table.

| Workload / endpoint / recording | Baseline ms [Q25,Q75] | Candidate ms [Q25,Q75] | Change | n each |
| --- | --- | --- | --- | --- |
| concurrent32 / list_tools / enabled | 11.372 [10.971,12.425] | 11.628 [11.078,12.017] | +2.25% | 28 |
| concurrent32 / list_tools / disabled | 7.741 [7.211,8.548] | 8.059 [7.621,8.404] | +4.11% | 28 |
| concurrent32 / exec_tool / enabled | 10.896 [10.371,11.348] | 10.861 [10.569,11.612] | -0.32% | 28 |
| concurrent32 / exec_tool / disabled | 7.417 [7.354,8.356] | 7.862 [7.756,8.361] | +6.00% | 28 |
| sequential32 / list_tools / enabled | 15.390 [14.909,16.179] | 15.686 [14.999,16.345] | +1.92% | 28 |
| sequential32 / list_tools / disabled | 10.456 [10.038,11.256] | 10.899 [10.665,11.393] | +4.24% | 28 |
| sequential32 / exec_tool / enabled | 14.863 [14.350,15.152] | 15.018 [14.005,15.608] | +1.05% | 28 |
| sequential32 / exec_tool / disabled | 10.996 [10.672,11.660] | 11.046 [10.050,11.378] | +0.45% | 28 |

Values are batch milliseconds, median and inclusive sample quartiles. Throughput
and exact samples are also available in summary.json and raw ASV files.
Enabled medians changed -0.32% to +2.25%; disabled controls changed +0.45% to +6.00%.
All candidate medians fall within the corresponding baseline IQR. This is a
descriptive variability check, not a preregistered performance budget or proof
of statistical equivalence, and no speedup is claimed. Other host workloads were
not excluded. Do not compare stored duration_ns across the changed observation boundary.

The paused-writer saturation workload successfully returned all 1200 tool calls.
Both revisions persisted 512 completed pairs and missed 688, with zero writer
failures. This deliberately overfills the unchanged queue; it is not a lossless
workload claim. Ordinary latency cases had no missing observations.

## Decisions and remaining limitations

- Ruling: original MW contracts remain binding; Proposed observation/schema/endpoint
  redesign is separate. Cost: that future project may replace this layer.
- Ruling: preserve post-validation exclusion using handler entry rather than replicate
  FastMCP validation. Cost: future new endpoints must explicitly mark normalized entry.
- Ruling: use per-command core.filemode=false on /mnt/c; no shared Git config change.
  Content is clean, but raw WSL Git reports Windows mount executable-mode artifacts.
- Ruling: keep the five baseline Markdown format failures and missing pyright visible,
  without broadening this task to change unrelated plans or dependency/config policy.
- Review validation gaps above were fixed; no production findings were deferred.

Local main integration is authorized and follows evidence commit creation. Main
must still equal the observed baseline, candidate content must be clean, and the
controller branch/files/index must be unchanged across the integration operation.
No remote push or operational DB migration is part of this work.
