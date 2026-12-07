# Independent Read/Write provider contracts

> Current implementation at `a44d945`. For proposed endpoint changes, see [ADR 0002](../adr/0002-behavior-endpoints-and-public-errors.md). Historical setup, measurements and adoption evidence are preserved in the [dispatch report](../../lab/performance/reports/2026-12-06-dispatch-scheduling.md).

## Scope

The four candidates are deliberately separate: Native physical lines, Trail graph IDs/inclusive spans, ast-grep CLI byte nodes/rewrite candidates, and ast-grep Python immutable CST nodes/character edits. Shared code handles only constrained file snapshots and byte writes. There is no common Symbol Graph or public unified edit schema.

## Operator setup

Enable Native operations on an explicitly selected workspace:

```sh
UTILITY_MCP_RW_ROOT="$PWD" uv run --locked utility-mcp
```

Set `UTILITY_MCP_TRAIL` or `UTILITY_MCP_AST_GREP` to a trusted installed executable to enable that optional provider. Set `UTILITY_MCP_SG_PY=1` only when the ast-grep Python binding is installed in the server's interpreter environment. Executable and extension paths are operator configuration, never caller-supplied arguments. Omit optional variables to disable their providers. `UTILITY_MCP_SYMBOL_ROOT` independently enables PythonSymbols. If an activation allowlist is configured, add the desired tids explicitly. `config.toml` configures the local development connector, not the utility-mcp runtime.

Use `list_tools(query="read-write")` to discover canonical tids, aliases, schemas and examples. The short names below are compatibility aliases supported by the current implementation; new callers can use the advertised canonical names. Call reads through `exec_read_tool`, writes through `exec_write_tool`, or the currently supported generic `exec_tool`. Returned references are opaque, instance-local and expire on server restart. Reference retention currently has no general LRU/TTL bound.

## Native contract

- `native_discover {}`: accessible non-hidden files, no symlink traversal; at 1000 files returns `complete:false`.
- `native_literal_search {"path":"sample.py","text":"target"}`: literal physical-line matches, source digest.
- `native_read_lines {"path":"sample.py","start":3,"end":5}`: inclusive physical lines, exact `source`, digest and `read_ref`; end=0 means EOF. An empty file can be observed and filled.
- `native_replace_lines {"read_ref":"<observed>","replacement":"def target(x):\r\n    return x + 2\r\n"}`: exact observed range only. The caller owns newline bytes; no normalization or implicit indentation.

Existing `search`, `inspect`, `edit`, `inspect_change` remain PythonSymbols' stdlib ast/tokenize top-level-function baseline. Methods and nested functions are not added to that legacy contract. Generic Native line tools work for Python, Markdown, TOML and other existing UTF-8 text files. TOML edits are line edits, not structural config semantics.

## Trail contract

- `trail_build_scope {"paths":["callee.py","caller.py"]}`: explicit Python file scope, max 100 files. Copies snapshots to a private temporary directory and executes upstream structural `trail build --strict --no-gitignore --no-ignore`; no deep/LLM pass. Returns upstream nodes and typed edges with confidence, graph scope, build duration, and generated-file inventory. Graph files are removed after loading into memory. Full scope rebuild is the update operation; this adapter does not retain upstream incremental extraction caches.
- `trail_related {"symbol_id":"callee.py#target","direction":"in"}`: raw typed graph edges and confidence. File-level contains/imports and call edges remain distinct. Edges do not guarantee individual call-site offsets.
- `trail_inspect_span {"symbol_id":"callee.py#target"}`: original file source at the graph's inclusive span, signature/node metadata, and `span_ref`. Optional start/end select lines within that span. Source is never reconstructed from normalized/truncated `body_text`.
- `trail_replace_span {"span_ref":"<observed>","replacement":"def target(x): return x + 2\n"}`: adapter-owned line replacement, not an upstream Trail write API. Any changed scope file invalidates subsequent graph operations until rebuild.

Freshness hashes every explicit scope file, including same-size edits; files not in scope are not claimed indexed. Duplicate graph IDs are rejected at inspection/traversal rather than choosing a first match. Scope copying excludes project packaging/ignored-file discovery; large-repository indexing behavior is not benchmarked here. Build writes generated cards/cache only in temporary scope copies; reported inventory and byte sizes make that cost visible. Trail may have global telemetry behavior; the adapter sets GRAFT_TELEMETRY=0 for its subprocess, which is not an OS network boundary.

## ast-grep CLI contract

- `sg_outline {"path":"sample.py","language":"python"}`: raw upstream outline JSON; this is an outline, not complete CST traversal.
- `sg_query {"path":"sample.py","pattern":"f($A)","rewrite":"g($A)"}`: run JSON over stdin; exact match `text`, UTF-8 `range.byteOffset`, `replacementOffsets`, node refs and `candidate_ref`. `kind` can select CST kinds such as `function_definition`, `atx_heading`, `section`; it takes precedence over pattern. Omit rewrite for read-only query; empty rewrite is deletion.
- `sg_scan {"path":"sample.py","rule":{"kind":"block","inside":{"kind":"function_definition","field":"body"}}}`: inline structural rule JSON, upstream scan results. Optional fix creates a candidate. The example selects body blocks via the CLI relational rule contract, not Python field traversal.
- `sg_replace_node {"node_ref":"<observed>","replacement":"return x + 2"}`: literal node replacement.
- `sg_apply_candidate {"candidate_ref":"<observed>"}`: applies every candidate replacement offset, rejects overlap (including nested matches), never silently selects one identical match.

Only original source goes over stdin. CLI processes run in temporary directories, never receive update-all/interactive flags or workspace config paths, and cannot directly rewrite product files. CLI output byte ranges are checked against actual source bytes before creating references. Search/rewrite uses upstream semantics; syntax validation of final Python uses stdlib ast.

## ast-grep Python binding contract

- `sgpy_query {"path":"sample.py","rule":{"kind":"function_definition"}}`: native root search. Returns root ref and nodes with kind/text, character range, corresponding byte range, parent kind and concrete children. Optional scope_ref searches an observed subtree while coordinates remain file-relative.
- `sgpy_inspect_node {"node_ref":"<observed>","field":"body"}`: field traversal; alternatively relation=parent or child with child_index. Named field and relation together are rejected.
- `sgpy_replace_nodes {"node_refs":["<observed>"],"replacements":["return x + 2"]}`: literal replacements generated with SgNode.replace, committed on the retained root with commit_edits, checked against independently spliced expected bytes, then guarded file application. No CLI metavariable interpolation.

Observed 0.51.3 behavior: indices count Unicode characters; commit_edits on a subtree returns subtree text; overlapping root edits silently skip later covered edits. The adapter rejects overlaps first. Even root.text can exclude leading blank lines (root range starts above zero); root output is explicitly spliced into the full original source, preserving outside-root bytes. Tests include leading blank lines, CRLF, Korean/emoji and EOF without newline.

## Safety and limits

All writes require an observed ref/candidate plus the whole original-file SHA-256. Existing regular UTF-8 files only, max 8 MiB; path escapes, symlink components and protected dot paths are rejected. Full updated content is checked for NUL/size before mutation; Python result is parsed before writing. Edits must not overlap; unrelated bytes are retained by construction and fixture byte oracles.

A same-directory temporary file is flushed and fsynced, mode preserved, version rechecked, then atomically renamed. Every response includes diff, versions, exact read-back source, receipt ID, changed/verified and outcome. `applied_unverified` distinguishes a post-write read-back mismatch. This is not an OS compare-and-swap with external writers: a trusted workspace is required, external rename/write races remain possible after the last check, and directory fsync/crash durability is not claimed. Receipt replay/idempotency is provided only by the existing PythonSymbols contract; independent refs reject stale retries. Symlink checks are not a hostile-filesystem sandbox.

Custom native grammars are not accepted from caller requests. No reviewed/allowlisted Markdown/TOML custom grammar binary exists in this workspace. CLI 0.51.3 supports built-in Markdown outline/heading/section and rejects `--lang toml`. Therefore Markdown built-in tasks are tested, while custom Markdown/TOML grammar loading, ABI compatibility and custom outline rules are blocked pending reviewed binary assets. They are not relabeled as successful custom-grammar coverage. JSON/YAML are outside this experiment's added scope.

## Source provenance (2026-12-06)

These sources and installed-tool observations supported the original implementation. Their versions and experiment conditions are historical; this documentation cleanup did not re-run optional engines.

- Context7 `/trailhq/trail-code` and `/ast-grep/ast-grep.github.io` (current docs; no indexed ast-grep 0.51.3 docs).
- https://ast-grep.github.io/guide/api-usage/py-api
- https://ast-grep.github.io/guide/tools/json
- https://ast-grep.github.io/reference/cli/run
- https://ast-grep.github.io/reference/cli/outline
- https://ast-grep.github.io/advanced/custom-language.html
- Installed CLI help and execution are the version-specific authority. Actual node/edge JSON, Unicode offsets, root/subtree commit behavior and overlap skip were executed locally.

## Dispatch authority and reference lifetime

The catalog validates the registered effect and world before serving requests. A constrained dispatch checks both before validating arguments or invoking the handler. A Trail rebuild replaces queryable graph state and requires write access. Filesystem observations may retain process-local references. Telemetry records calls asynchronously. Both are internal side effects of read operations. References belong to a provider instance and Trail span references expire on rebuild. Reference stores currently lack a general size bound. Production handlers run inline; threaded experiments must isolate or synchronize compound reference and graph operations. Workspace replacement serializes writes through one workspace instance. Independent processes and external writers do not share that lock.

## MCP migration contract

Discover canonical tids, legacy aliases, input schemas and access through `list_tools`. Submit `{tid, args}` to `exec_read_tool` for closed-world reads or `exec_write_tool` for closed-world writes. A mismatched access mode returns `access_denied` before invoking the provider. The operator allowlist still applies to every endpoint. Existing clients may continue calling `exec_tool` with either name. It exposes a mutable interface and records its original measurement name. The split endpoints record their own invocation names. Historical and canonical provider names resolve to the same measurement identity.

The future behavioral endpoint and canonical-only contract is specified in [ADR 0002](../adr/0002-behavior-endpoints-and-public-errors.md). It is not active in this baseline.
