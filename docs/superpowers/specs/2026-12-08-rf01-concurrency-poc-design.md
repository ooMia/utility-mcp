# RF-01-CONC-P01 — Tool-aware Concurrency PoC
Status: approved spike scope supplied by user; non-adoption experiment. Preregistered before candidate implementation or measurements, 2026-12-08 Asia/Seoul.

## Intent and baseline
Support, refute or leave unresolved the value of tool-aware admission with reproducible data. No production adoption, main integration, operating configuration/DB/server change, custom executor or scheduler.
Baseline remote main 63bdcfc761742158a639a64d79a66b4cf5a3ac1c; tree cad88361e0b7f7e286c8ffd992dded102c7484a2.
Controller lab/git-best-01 at 00a2b182ca6dab4e3af561fbc4d87656a2e46c36 is dirty and immutable.
Local main 440ab6bacd8079acaea49cf48c3b136c7cfb79ac stays unchanged.
Worktree C:/Users/user/.codex/worktrees/rf01/utility-mcp, branch lab/rf01-concurrency-poc.
Codex native worktree/attachment/summary tools are not exposed; manual linked worktree used.
Windows mount requires per-command core.filemode=false; never alter shared Git configuration.

## Approaches
B0: unchanged production synchronous inline control.
B1: native FastMCP run_in_thread=True control, limited to explicitly protected fixture domains. No unclassified provider execution.
B2: lab-only async endpoints; canonical resolution, active/access/world/schema validation; domain admission; bounded AnyIO offload; revalidation after queue wait. Calendar remains short inline; PythonSymbols exclusive 1 and existing Lock retained; measurement query exclusive 1. Global worker caps 1,2,4,8.
B3 middleware-only is omitted unless B2 evidence makes it necessary.
All legacy/read/write endpoints and aliases enter the same admission. Discovery remains inline. Unsupported provider is NOT_VERIFIED, never implicitly parallelized.
Minimal lab implementation may reuse real Catalog with a lab subclass, preserving public errors through existing dispatch. Product source remains unchanged unless a separately justified default-preserving seam is essential.
AnyIO cancellation and native asyncio Task.cancel must both preserve tokens until actual worker completion. Cancellation/timeout cannot imply rollback. Prefer standard shielding and retained task ownership; queued cancellation may abort before execution.

## Predeclared correctness gates
Zero violations: independent actual handler overlap; same domain peak <=1; worker peak <=cap; alias/canonical/legacy policy parity; access denial before invocation with allowed positive control; queued activation revalidation; cancelled/timed-out running worker retains admission until completion; actual bytes/digest/replay receipt; unique observation identities and completion/loss counts; exception/serialization/observation failure isolation; normal drain; bounded queue overload.
Use Events/barriers and bounded deadlines, never sleep as race oracle. Tests must fail meaningfully before implementation.
Trail two-scope KeyError and failed publication are negative controls only; unsafe provider stays NOT_VERIFIED.

## Preregistered experimental decision rules
Correctness failure invalidates adoption regardless of speed. Practical-effect candidate: independent mixed throughput ratio >=1.15 OR paired p95 ratio <=0.85; serial p95 ratio <=1.05; dense throughput ratio >=0.95; peak RSS ratio <=1.20 or documented absolute budget before measurement.
Use >=5 paired/interleaved trials/cell, fixed seed 6101, same Python/dependencies/FS/fixture/observation, caps and client concurrency 1/2/4/8. Warmup 16 calls then >=256 measured calls/trial; nearest-rank p50/p95/p99, explicitly 256 tail samples/trial (p99 only ~3 observations; descriptive, not a reliable tail guarantee). Preserve per-call raw samples and per-trial ratios, median/IQR, paired bootstrap 95% intervals (seed 6101, 10000 resamples); small n limits inference. No post-hoc gate changes.
Real stdio matrix: short compute, actual PythonSymbols search/inspect read-only, independent mixed domains, read/write correctness, small/large measurement limits. Native sparse/dense opt-in fixture cells separate. Setup/prime/drain outside timed wall boundary; trace phases/response bytes and process CPU/RSS peak. Benchmark instrumentation identical across controls; peak RSS sampling limits stated.
ASV is mandatory, distinct from stdio: direct/catalog/dispatch/serialization/observation single-call boundaries. Respect benchmark-only discovery and existing runner conventions; use same locked existing interpreter and same lab suite across modes; preserve formal recorded samples, config and commands. Discovery/smoke aren't formal results.
Supported/refuted/insufficient/not-run must be reported separately. Historical 206.6→402.7 and 109.7→105.8 are not new data.

## Isolation and provenance
Fresh /tmp/rf01-concurrency-p01-20261208 owns HOME, XDG state/config/cache, uv cache, venv, TMPDIR, fixtures, observation DB and transient ASV writes. Read installed interpreter only. Both controls run from same worktree and runtime; B0 source hash verified.
Track sanitized structured raw JSON/manifest, not private source payloads, operating DB or secrets. Record baseline/candidate commit and tree/diff hashes, commands/exit, seed, dependency/source digests, Python GIL state, CPU/FS, fixture hashes, timestamps, sample dispersion, limitations and unexecuted gates.
Read current ADRs/W01–W07/test boundary policy and archived R06/R07 before coding; preserve inline mainline decision.
Run lint, format, full pytest, ASV discovery/smoke/formal, independent review; publish only this branch and Draft PR to main. No merge or ready transition.

## Stop conditions
If isolation cannot be established, stop; never use controller as fallback. If tooling or dependency environment blocks valid execution, retain diagnostics and report unexecuted work without fabricated results. No additional product changes without approval.

## Pre-measurement clarification from independent review
No performance data were collected before this addendum.
Primary inference cell: mixed domains, cap=2, client concurrency=4. Cap scan 1/2/4/8 at all client widths is exploratory and cannot substitute a favorable cell for the primary. Other workloads use cap=2 at widths 1/2/4/8.
Support requires bootstrap lower throughput-ratio bound >=1.15 OR upper p95-ratio bound <=0.85 for primary, and all budget interval bounds pass (Calendar serial p95 <=1.05; Native dense throughput >=0.95; primary peak RSS <=1.20). Refute practical-effect hypothesis if upper throughput bound <1.15 AND lower p95 bound >0.85, or guardrail interval proves regression. Crossed thresholds/insufficient data => insufficient. Correctness violations independently refute safety of that implementation, never of every possible concurrency policy.
B1 uses the same per-domain threading.Lock protected actual handler wrappers as B0/B2, and native AnyIO default thread limiter cap. It admits domain-lock waiters into workers, unlike B2. B1 native cancellation/token behavior remains a negative characterization, not a safety assertion.
All modes collect identical protected handler intervals/thread CPU; full server lifetime RSS/CPU includes startup and warmup; client wall includes protocol serialization and response bytes.
Admission has total outstanding bound cap+64 (includes running, waiting and queued); overload returns lab-only resource_exhausted; queued cancellation never invokes handler. Graceful test/harness deadlines 5s worker fixture waits, 30s normal server EOF exit; a hung handler is outside bounded shutdown guarantee and makes adoption NOT_VERIFIED, never terminated as success.
Per trial create new temporary fixture, HOME/config/cache and DB under the experiment-owned root; preexisting base is reusable only with this experiment's marker. Immutable dependency installation is shared, not operating caches.
Actual DB override UTILITY_MCP_MEASUREMENT_FILE and RUN_ID explicitly point to experiment-owned paths. Unset all inherited UTILITY_MCP_* before activation. No test/server ran with the old incorrect UTILITY_MCP_DB unset alone.

## Verified latest-main registration
Locked and installed: FastMCP 4.2.7, AnyIO 4.16.0, MCP 2.3.0, ASV 0.6.6; CPython 3.15.2 free-threaded and runtime GIL disabled.
Default factory registers Calendar+Measurement (2), adding symbol_root registers 6:
- calendar.compute.nth_weekday_of_month / calendar.nth_weekday_of_month — inline
- fs.read.symbols.search / search — symbols exclusive
- fs.read.symbols.inspect / inspect — symbols exclusive
- fs.read.symbols.inspect_change / inspect_change — symbols exclusive
- fs.write.symbols.edit / edit — symbols exclusive, existing PythonSymbols Lock retained
- measurement.read.calls / measurement.query_calls — measurement exclusive
Native is opt-in rw_root and separately protected exclusive native domain for this experiment (no claim about parallel snapshot reads). Trail/CLI/binding excluded from threaded cells and NOT_VERIFIED. Git provider is absent from this main tree; work on lab/git-best-01 is not imported.

## Corrected-run infrastructure amendment (before replacement measurements)
The first formal attempt at candidate a4c4eca stopped during trial 0 at B0/cap1 before initialize completed.
It is invalid performance evidence in its entirety, including completed earlier sessions. No relative timing
analysis or hypothesis decision was performed on that partial run.
Root cause: changing AnyIO's default thread limiter also limits MCP stdio AsyncFile stdin/stdout I/O.
At cap=1, stdin's blocking read owns the only token and prevents a response write. Installed transport
source and the experiment child's anon_pipe_read wait corroborated this; only that verified fixture child
was terminated. Raw partial records, source manifest and exit 1 remain in evidence/.
Correction: B1 remains native FastMCP FunctionTool run_in_thread=True, but a lab CatalogFunctionTool.run
wrapper applies a separate standard CapacityLimiter to tool calls only. Transport retains the library
default limiter. B2 retains its explicit tool-worker limiter. All modes count actual worker-thread entry
by thread identity, including native domain-lock waiters. The corrected control adds one global admission
await to B1; it does not add canonical/domain admission. Native cancellation is still a negative control,
not a B1 safety claim.
All cap 1/2/4/8 stdio smoke cases must pass before rerun. Unchanged primary cell, thresholds, CI decision,
workloads, seed, fixture/oracle, warmup and trial/call counts. Replacement formal data live only under
evidence/corrected/. Historical first-attempt numbers must never be combined with corrected data.
