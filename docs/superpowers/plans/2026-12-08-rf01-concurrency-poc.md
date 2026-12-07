# RF-01-CONC-P01 Implementation Plan

> For agentic workers: use superpowers:executing-plans for inline implementation, then independent review. User explicitly authorized spike execution and Draft PR; no additional approval gate for this bounded scope.

**Goal:** Test the preregistered concurrency hypotheses without changing adopted runtime behavior.
**Architecture:** Lab-only admission and async server reuse real Catalog, dispatch, middleware and providers. B0/B1/B2 share workload and evidence collector. Standard AnyIO and asyncio primitives only.
**Tech Stack:** locked CPython 3.15 free-threaded, FastMCP 4.2.7, AnyIO 4.16.0, ASV 0.6.6; verify installed versions.
**Spec:** ../specs/2026-12-08-rf01-concurrency-poc-design.md

## Global constraints
Immutable dirty controller and main; all mutable runtime resources isolated. No operational DB/config/server changes. Unknown providers NOT_VERIFIED. Calendar inline; Symbols and measurement domains exclusive. Correctness gates precede performance interpretation. No gate changes after measurement.

## Review focus
Native task cancellation bypassing structured cancellation; revalidation after admission; endpoint/alias bypass; worker completion versus caller cancellation/timeout; observation ContextVar and serialization failures.

### Task 1: Baseline and environment
- [ ] Record controller status/index/content fingerprint and main ref, baseline tree, fixture/runtime/FS inventory.
- [ ] Read owning ADRs, W01–W07, R06/R07, runner profiles and test policy; record contradictions and exact current registration.
- [ ] Create isolated HOME/cache/DB/fixtures/venv without copying credentials. Verify lock and actual installed source against exact upstream tags; preserve Context7 fallback disclosure.
- [ ] Run full baseline pytest and quality commands; preserve raw exit codes.

### Task 2: Admission correctness (lab/performance/rf01/)
- [ ] Add tests in lab/performance/rf01/test_admission.py using real Catalog/dispatch and Event controlled actual handlers. API Admission(catalog, domains, cap, queue_limit), async execute(tid,args,access).
- [ ] Observe RED: independent overlap, exclusive domain, global cap, access/schema/alias/legacy parity, queued disable, native/AnyIO cancellation, timeout, result bytes. Bound every wait.
- [ ] Implement smallest lab adapter in admission.py, retaining tokens until worker really exits, including repeated native task cancellation. Reuse production dispatch for normalization.
- [ ] GREEN, then add real server/middleware observation and actual PythonSymbols bytes/digest/replay verification. Run negative controls separately.
- [ ] Commit exact reviewed paths only.

### Task 3: Equivalent measurement harness
- [ ] Implement lab/performance/rf01/server.py and matrix.py for isolated stdio B0/B1/B2. Keep discovery/schema/error surface parity. B1 only protected domains; unknown providers reject.
- [ ] Add bench discovery module under existing lab/performance/benchmarks for direct/catalog/dispatch/serialization/observation single-call costs and mode parameters.
- [ ] Test collectors reject zero calls, missing samples, incorrect oracle or wrong source. Verify smoke before formal runs.
- [ ] Run seed 6101 interleaved paired matrix >=5 trials/cell, >=256 calls/trial; caps 1/2/4/8, client concurrency 1/2/4/8; write structured raw phases/bytes/errors/CPU/RSS.
- [ ] Run mandatory ASV discovery, smoke and formal record-samples with exact config/source/runtime inventory. Never silently retarget existing profiles.

### Task 4: Analysis, verification and publication
- [ ] Compare per-trial paired ratios and bootstrap intervals against unchanged gates. Label unavailable cells NOT_VERIFIED/not-run.
- [ ] Write lab/performance/rf01/report.md and sanitized raw manifest/results; distinguish negative or inconclusive findings from failure to execute.
- [ ] Run lint, format, full pytest and independent review; fix correctness findings with RED/GREEN evidence.
- [ ] Verify controller/main unchanged (external concurrent changes separately stated).
- [ ] Commit/push only lab/rf01-concurrency-poc; create Draft PR to main with non-adoption purpose, baseline, reproduction, gates, tradeoffs, limits and adoption prerequisites.
