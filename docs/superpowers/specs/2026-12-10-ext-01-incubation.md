# EXT-01 — Trail query, HMR, and remote execution incubation

## Trail Query and Trail-docs

Reuse the existing Trail index, Workspace reader and generation contract.
The query entry point returns symbol or document metadata from one
captured generation. Original content is fetched via a bounded local
reader and carries its source version. The result contract includes
source-relative path, range, version, completeness and continuation.
The query can return an explicit stale or unavailable outcome with the
observed generation. A generation identifier denotes an activation
event. A source digest describes content.

| Consumer need | Proposed behavior | Acceptance witness |
| --- | --- | --- |
| Locate a symbol or document | Scope and narrow filters before projection. Stable path and range order for paging | An independent fixture oracle finds each result once |
| Read evidence behind a match | Read only returned spans in approved workspace paths. Bind detail reads to path, source version and range | Concurrent content change yields stale. Unicode and CRLF offsets round-trip |
| Keep results bounded | Start with 20 rows by default, 100 maximum and an actual serialized envelope budget of 16 KiB, pending fixture measurements. Exercise an oversized item as a negative control | Pagination completes with exactly the expected paths. Oversize item receives an explicit bounded outcome |
| Keep a valid previous generation available | Validate a candidate before publication. A request pins graph, versions and reference owner together | Disjoint A/B rebuild during an old read and failed B publication both pass |
| Qualify empty results | Distinguish a complete empty query from an incomplete scope, stale index, unsupported document format or inactive provider | Tests exercise each outcome and a recovery build |

Trail-docs begins with Markdown headings and explicit line spans, using
the same detail-read contract where practical. Preserve headings, link
labels, aliases and document paths as source data. Initial document
discovery stays on allowlisted workspace paths. Decide text index
format and coverage from representative repo fixtures. Evaluate optional
formats after the Markdown fixture and version semantics are proven.
Python repomap, existing span mutation and workspace catalog remain
separate consumers of this contract. A broad research result does not
by itself justify adding a new runtime dependency.

## Hot module replacement

The current startup observation describes one server start. HMR needs
an activation boundary with a stable generation for each admitted
invocation. Stage configuration, tool registry and external provider
changes as one candidate. Validate manifest and policy, publish once,
and release the previous generation when its last admitted call ends.
Treat an A→B→A activation sequence as three generations. Route late
observations to the generation captured when the call was admitted.

Before proposing runtime adoption, prove last-known-good retention on
load or validation failure, inline execution compatibility, stale
reference handling, and resource ownership through cancel and drain.
Try changes first on a disposable stdio process with fault and restart
fixtures. Inspect the installed FastMCP version for subprocess,
cancellation and reload behavior relevant to the chosen design.
See [FastMCP tools](https://gofastmcp.com/docs/servers/tools) and
[ADR 0003](../../adr/0003-completed-observations-and-legacy-archive.md).

## Remote recipe execution

Use the existing validated project recipes as the command authority.
The caller specifies a workspace, recipe and idempotency identifier.
The execution host validates its policy snapshot and returns a job
receipt with the accepted source identity, start, stop, and an explicit
outcome. Retrieve bounded diagnostics through a separate job-query
operation. Treat caller disconnect, local cancellation request and
confirmed process termination as distinct events. Give tools a stable
mutation scope and preserve the local execution policy when adding a
transport adapter.

| Gate | Evidence needed |
| --- | --- |
| Execution permission | A permitted read runs. A prohibited write or unknown recipe reaches no child process. Workspace and policy identity appear in the receipt |
| Replay and connection loss | Repeating the same request ID recovers the same job state. Reuse of the ID with different parameters yields a conflict |
| Ownership | Same mutation scope serializes. Receipt records the workspace and execution generation. Cancel or timeout releases resources after actual termination |
| Observation | Start and terminal outcomes are correlated. Store failure leaves the primary result available. Diagnostics use the normal bounds |
| Transport selection | Compare local stdio, already supported remote transport, authentication and operating cost on the same synthetic workload before adoption |

An authenticated remote adapter depends on RF/W01 permission and
lifecycle contracts and OBS completion semantics. Keep the initial
experiment behind a disposable fixture and a separate approval for any
real remote service. Reference the [versioned MCP transport spec](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http).

## Incubation status

This specification records acceptance witnesses and provisional
projections. The Trail generation fixes can support the first prototype
after an actual Trail exchange is run with its configured executable.
HMR and remote runtime implementation follow the execution and
observation gates in the [portfolio plan](../plans/2026-12-09-local-development-priority.md).
