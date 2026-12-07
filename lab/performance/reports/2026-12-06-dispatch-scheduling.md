# Dispatch scheduling and provider measurements — 2026-12-06

Historical record of the dispatch and provider experiments; this consolidation did not rerun measurements. Versions, paths, commands, optional-engine availability and workload describe those runs. See the [current provider reference](../../../docs/reference/independent-read-write.md) and [benchmark guide](../benchmarks/README.md) for present use.

The experiment retained inline production dispatch.

## Direct MCP client

One MCP session per trial submitted four independent reads together, once to warm up and then in six measured batches. Each cell ran three times in seeded, shuffled order (3106). Each latency distribution contains 72 calls. Throughput is the median of the three per-trial rates. Timings include request submission, both MCP representations, response parsing and the match-count check. Catalog entry/exit timestamps use the same host monotonic clock. Instrumentation writes went to native Linux temporary storage and were copied to the ignored results directory after shutdown. The checkout is on a Windows mount.

| Cell | Exposed dispatch | Handler | Sparse p50 / p95 ms | Sparse calls/s | Dense p50 / p95 ms | Dense calls/s | Peak active sparse / dense |
|---|---|---|---:|---:|---:|---:|---:|
| C00 | mixed | inline | 18.49 / 19.82 | 202.8 | 31.36 / 39.31 | 109.6 | 1 / 1 |
| C01 | split | inline | 18.57 / 22.63 | 206.6 | 29.99 / 37.36 | 109.7 | 1 / 1 |
| C02 | mixed | thread pool | 8.60 / 10.07 | 411.0 | 31.34 / 37.88 | 111.5 | 4 / 2–3 |
| C03 | split | thread pool | 8.50 / 10.32 | 402.7 | 32.46 / 38.04 | 105.8 | 4 / 3 |

The sparse fixture returned one match from 32,769 lines. The dense fixture returned 2,048 matches from 4,096 lines. The two fixtures change both input length and output volume. Compare scheduling cells within each fixture. C01 and C03 sparse rates were 206.6, 208.6, 176.0 and 402.7, 386.7, 443.9 calls/s respectively. A preliminary run wrote timing records through the Windows mount and had materially higher latencies. Its raw files were recorded in `r06-matrix-01`.

The 24 sessions paired all 1,116 observed calls with responses, including intentional access and stale-reference errors. All 576 measured reads completed successfully. Each session checked a same-file two-writer race, concurrent separate-file writes, read/write overlap, stale span references and a Trail rebuild concurrent with a same-scope graph query. The split cells additionally verified denial of a write through the read endpoint before mutation. File oracles compared complete bytes.

A separate two-scope probe paused inspection after selecting a node in a.py, built a replacement scope containing b.py, then resumed the read. The provider raised `KeyError('a.py')` after consulting the replacement generation. Both files retained their bytes. This probe reproduces the correctness failure independently of timing luck. The production inline endpoint serializes those calls.

## Actual client and dependency observations

Codex CLI 0.172.0 ran with an ephemeral read-only session and a fixture-only MCP server. In C00 and C02, Codex reported that a mutable tool required approval and its noninteractive approval policy was never. Those calls never reached the server. C01 completed both reads with disjoint handler intervals. C03 submitted two reads before either completed and the handler intervals overlapped. This is one observed scheduling outcome per configuration, with corroborating earlier runs. The CLI selected its default model and did not identify the resolved model in the retained events. The connected ChatGPT utility app separately rejected its 2026-07-28 request envelope during this session. No ChatGPT scheduling measurement was obtained.

The runtime used CPython 3.15.2 with the GIL disabled, FastMCP 4.2.7, MCP 2.3.0, ASV 0.6.6 and Trail 0.30.5. The installed FastMCP FunctionTool implementation branches on `run_in_thread` when invoking synchronous tools. The lab selected this setting only on registered lab tools. The sparse/dense matrices used parent 0efb467775a5424c745b6251f1d68bf216fd7ee4 plus the then-uncommitted lab code. Their metadata records individual source hashes verified before and after each matrix. The final Codex probe also verified its executable and driver hashes. Upstream documents describe the scheduling capability and tool hints. [Codex read-only scheduling](https://github.com/openai/codex/pull/23750) · [Codex server opt-in](https://github.com/openai/codex/pull/17667) · [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

## Historical reproduction and artifacts

The recorded commands ran from the isolated checkout, with a fresh destination per matrix. That installation supplied uv in the WSL user bin directory and a native Linux package environment. The optional ast-grep executable and Python binding were absent. Their ASV cells report N/A. An initial ASV run failed because teardown assumed a fixture existed after a skipped setup. The final suite also verified discovery against source from base 0080981, where the new providers are absent.

```bash
export UV_PROJECT_ENVIRONMENT=/tmp/utility-r00-r08-venv
export UTILITY_MCP_TRAIL=/home/mia/.local/share/vite-plus/bin/trail
export UTILITY_LAB_CODEX=/home/mia/.local/bin/codex
uv run --locked --group benchmark python lab/performance/run_matrix.py lab/performance/runs/sparse-repro
UTILITY_LAB_DENSE=1 uv run --locked --group benchmark python lab/performance/run_matrix.py lab/performance/runs/dense-repro
uv run --locked --group benchmark python lab/performance/codex_matrix.py lab/performance/runs/codex-repro
uv run --locked --group benchmark python lab/performance/graph_interleaving.py lab/performance/runs/sparse-repro/graph.json
uv run --locked --group benchmark python lab/performance/measure_independent_rw.py
uv run --locked --group benchmark asv check --config lab/performance/asv.conf.jsonc -E existing
uv run --locked --group benchmark asv run --machine DES02-WSL-20261206 --config lab/performance/asv.conf.jsonc -E existing --dry-run --show-stderr --bench catalog_reads --bench independent_rw
uv run --locked --group dev pytest -q
```

All raw paths are relative to `lab/performance/runs/`. The runnable drivers and summary were tracked; raw outputs followed the local ignore policy. These paths and hashes identify historical artifacts, not files verified to exist in the current checkout.

- `r06-sparse-final/` and `r06-dense-01/` recorded individual latency samples, batch durations, handler intervals, fixture digests and environment data.
- `r06-codex-final/` recorded sanitized CLI events, actual handler intervals and version/source metadata. `r06-matrix-02/graph-interleaving.json` recorded the two-scope correctness result.
- `r06-sparse-final/asv-final.log`, `asv-base-discovery.txt` and `pytest-final.log` recorded the ASV timings, historical discovery and Trail-enabled suite. The project ran Ruff check and format check separately.
- `des02-20261206T092414Z/` recorded source snapshots, SHA-256 provenance, raw provider observations and a cold/warm breakdown. The 30 scripted edit sequences matched the expected bytes. The native sequence performs a search and then selects fixture-specific line numbers. Trail uses a prepared graph. Neither timing represents an unconstrained agent discovering an unknown target.

ASV measured 130 ± 3 μs for the known-line provider read and 169 ± 7 μs through the catalog. A cold Trail build took 458 ± 3 ms. The locked Trail-enabled test suite passed 121 tests, skipped seven optional cases and the ASV discovery check passed.

| Local artifact | SHA-256 |
|---|---|
| `r06-sparse-final/raw.json` | `5e7e175da9b5dc18cf3f9bc5c0b96b1c19e614ab9e241521ef1cf628300a3760` |
| `r06-dense-01/raw.json` | `51db9153760e0a46104f54c121ef9e8786639abeb433d42df9116ecfeb131070` |
| `r06-codex-final/metadata.json` | `27f4ef998012d5ad39c5a749454548360422aff6405884a4da5df4b2c0c75ec5` |
| `r06-matrix-02/graph-interleaving.json` | `8480042f87ac0eeebb3eb5b17489b521fb729bf19c98448a2487cd6d90a90c18` |
| `r06-sparse-final/asv-final.log` | `599657ba4a0672e865b58f6ef0b5806acfd33e7f3500e2212397d9c7fd945d91` |
| `des02-20261206T092414Z/raw.json` | `6bbb7833e4008710791c8105f07e66838d7cb15c99d0ad5851eb49211cf0d3d6` |

## Concurrency adoption decision

**Decision: production stayed inline.** The threaded candidate almost doubled sparse split-endpoint throughput, from 206.6 to 402.7 calls/s. Dense-result throughput fell from 109.7 to 105.8 calls/s. Across the same three trials per cell, dense p95 rose from 37.36 to 38.04 ms. A forced graph interleaving exposed a correctness failure independently of the timing results.

| Operation | Shared state or resource | Finding |
|---|---|---|
| Native literal search | Reads a file snapshot and materializes one result per matching line | Four independent sparse reads overlapped. Dense responses erased the throughput gain. Four workers limit the number of simultaneous allocations, while each response still scales with its match count. |
| Native observe and replace | Process-local reference map and workspace write lock | Same-file competing writes produced one verified receipt and one stale reference. Separate-file writes preserved both changes. The workspace lock serializes writes through that instance. |
| Trail inspect, query and rebuild | Scope versions, graph nodes and generation-specific span references | During a scope change, inspection can use a node from the previous graph with the replacement version map and raise KeyError. The threaded candidate fails the generation-consistency criterion. |
| Other opt-in providers | Retained parser nodes, candidates, edit references and replay receipts | Several stores lack explicit entry or byte limits. The absent ast-grep providers supplied no threaded safety evidence in this environment. |

A narrower candidate could admit a bounded number of native snapshot searches, serialize conflicting writes and graph publication, and cap in-flight response memory. Its acceptance experiment must measure that implementation on both result volumes and show that every graph read observes one complete generation. The adopted production registration kept synchronous execution inline; the mixed server retained its existing client scheduling configuration.

## Earlier provider experiment: operator setup

This was a separate environment from the dispatch matrix, where ast-grep was absent. Work began on dirty main at `008098142c220f287356225b7cfe10660ca75641`; README/server were modified and config.toml, python_symbols.py and test_python_symbols.py were untracked. The report recorded no commit, merge, runtime switch, product dependency/lock change or operational database modification at that boundary. The unchanged config.toml was LOCAL-DEV policy, not a new utility-mcp runtime configuration.

Python observed: CPython 3.15.2 free-threaded. Trail 0.30.5 was already installed. ast-grep CLI 0.51.3 was installed under `/tmp/utility-des02-tools` only. No ast-grep-py wheels were usable for this interpreter, but source build of 0.51.3 succeeded under `/tmp/utility-des02-py-binding`; Python was not changed.

```sh
npm install --prefix /tmp/utility-des02-tools @ast-grep/cli@0.51.3
uv pip install --python .venv/bin/python --target /tmp/utility-des02-py-binding ast-grep-py==0.51.3
PYTHONPATH=/tmp/utility-des02-py-binding \
UTILITY_MCP_RW_ROOT=/absolute/workspace \
UTILITY_MCP_AST_GREP=/tmp/utility-des02-tools/node_modules/.bin/ast-grep \
UTILITY_MCP_TRAIL=/home/mia/.local/share/vite-plus/bin/trail \
UTILITY_MCP_SG_PY=1 uv run --locked utility-mcp
```

The executable paths and extension installation are operator-trusted. Do not accept them as caller-controlled arguments. Omit optional variables to disable the respective candidates. `UTILITY_MCP_SYMBOL_ROOT` independently enables the pre-existing PythonSymbols. If an activation allowlist is configured, add the new tids explicitly. `/tmp` assets are ephemeral; deployment packaging is not changed by this experiment.

## Earlier provider experiment: measurement interpretation

`lab/performance/benchmarks/independent_rw.py` is discovered by existing ASV. Four candidates share identical Python fixture/expected bytes for function, body and expression tasks. The fixture has decorator, duplicate function name across class/top-level, CRLF, Korean/emoji, and EOF without newline. Native legacy duplicate top-level functions/decorator handling remains tested by test_python_symbols. Separate ASV tasks cover Markdown heading/section (Native/CLI), TOML key/value (Native only), and cross-file typed calls (Trail only). Unsupported provider/task combinations are N/A, not artificial fallbacks.

ASV existing environment is intentional because no uncommitted implementation was committed or assumed present in HEAD. Unique run configs/results and complete dirty source/lock digests bind results to the source snapshot. ASV's recorded HEAD is a provenance label only; metadata.json explicitly says dirty. ASV task time includes fixture reset I/O; companion raw task_ns starts after reset. Do not directly combine those definitions. ASV uses number=1/repeat=3 for exploratory timings; OS cache is uncontrolled. The companion runner records five observations (first new instance + four warm), setup/index costs separately, adapter call counts, actual JSON request/response payload bytes, and stage latencies. Bytes exclude MCP framing and the raw runner does not measure transport latency. Token estimates are bytes/4, explicitly approximate; no tokenizer is installed.

Trail warm tasks use the already returned graph and source-span refs; initial build payload/cost is separate. Warm timings do not include index rebuild. Each explicit rebuild is a full isolated upstream index build; incremental upstream index update timing is N/A in this adapter. Call graph traversal is not inferred for Native/ast-grep.

ASV removes PYTHONPATH from child environments. Set `UTILITY_MCP_AST_GREP_PY_PATH=/tmp/utility-des02-py-binding` for benchmark-only import preparation; this does not change the product adapter or product environment. The first four-candidate ASV attempt failed binding setup for this reason and is retained as an unsuccessful run. A later unique run records the corrected environment. A separate TrailRefresh ASV task measures source-change/full-scope rebuild and validates new source, without claiming incremental cache reuse.

Results and reproduction commands are recorded per run. No small-fixture timing establishes a universal winner or proves the library-first hypothesis for all tasks. Binding packaging/build cost, CLI startup, rich response size, graph scope/index cost and supported operations must all be considered.

### Sources checked during that experiment

- Context7 `/trailhq/trail-code` and `/ast-grep/ast-grep.github.io` (current docs; no indexed ast-grep 0.51.3 docs).
- https://ast-grep.github.io/guide/api-usage/py-api
- https://ast-grep.github.io/guide/tools/json
- https://ast-grep.github.io/reference/cli/run
- https://ast-grep.github.io/reference/cli/outline
- https://ast-grep.github.io/advanced/custom-language.html
- Installed CLI help and execution are the version-specific authority. Actual node/edge JSON, Unicode offsets, root/subtree commit behavior and overlap skip were executed locally.

## Source provenance

Recover the original sources from the committed snapshot:

```bash
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/implementation-evidence/R06.md
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/implementation-evidence/R07.md
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/independent-read-write.md
```
