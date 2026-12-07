# pygit2 Git operations

## Enable and use

`UTILITY_MCP_GIT_ROOT=/absolute/checkout uv run --locked utility-mcp` authorizes
exactly that checkout (also `build_server(git_root=Path(...))`). No client-supplied
repository path and no repository discovery above the authorized root. The four
catalog tids are `git.status.pygit2`, `git.diff.pygit2`,
`git.inspect_hunk.pygit2`, `git.stage_hunks.pygit2`. Discover their schemas with
`list_tools("git")`. Existing four MCP endpoints remain unchanged.

1. `status({paths?, limit?, cursor?})`: staged/unstaged/untracked/conflicted flags.
2. `diff({staged?: false, paths?, limit?, cursor?})`: file change and stageability,
   Hunk coordinates and opaque refs, no line content. Staged diff is read-only.
3. `inspect_hunk({ref})`: coordinates, +/-/context and EOF marker lines;
   `raw_base64` is exact bytes, not a lossy Unicode decoding. `complete=true`
   means the entire Hunk was returned, and the returned **new** ref authorizes
   staging. Diff refs alone cannot authorize staging.
4. `stage_hunks({refs: [inspected_ref, ...]})`: one or several complete Hunks,
   including multiple Hunks in a file. Returns applied paths and read-back flags.

Use `exec_read_tool` for the first three and `exec_write_tool` for staging;
legacy `exec_tool` continues to work. Every read/write operation uses the same
checkout-index keyed process RLock. Repository/Index/patch objects are call-local.
There is no existing registry concurrency primitive to reuse: registry execution
is inline; this provider supplies locking rather than changing all providers.

## Decisions and evidence (2026-12-07)

### Dependency and ABI

Context: project requires Python >=3.15,<3.16 and `.python-version` selects
3.15 free-threaded. Select **pygit2==1.21.0**, recorded in pyproject and uv.lock;
do not downgrade/change Python. Installed Linux cp315t wheel works on CPython
3.15.2 free-threaded, libgit2 1.9.7. Official [1.21.0 changelog](https://github.com/libgit2/pygit2/blob/master/CHANGELOG.md)
explicitly adds Python 3.15 support; threaded support is still described as
experimental in the earlier 1.19.0 entry. Wheel availability is verified for this
WSL x86_64 environment, not every platform. Pygit2 uses GPLv2 with linking
exception; libgit2 GPLv2 with linking exception (inspect installed wheel COPYING
and bundled-library notices before redistribution). Exact license inventory and
wheel hashes are recorded with the run. Reevaluate pin for security fixes,
ABI/library upgrades or distribution to another platform.

### Partial staging algorithm

Context: preservation of unrelated staged edits and working bytes is the core
contract. Select **raw Hunk line splice + blob/IndexEntry**, not a Git subprocess.
[Diff API](https://www.pygit2.org/diff.html) exposes raw patch/line bytes;
[Index API](https://www.pygit2.org/index_file.html) exposes IndexEntry and index
read/write. LF alone defines line boundaries, preserving CRLF and EOF bytes.
The original source slice must exactly match Hunk context/deletions. Selected
Hunks are applied in descending original coordinates; duplicates and overlap
are refused. Existing staged same-file bytes are the source, not HEAD.

Alternative: `Diff.parse_diff(selected_patch)`, `repo.applies(..., INDEX)`,
`repo.apply(..., INDEX)`. Installed public signatures were inspected; there is
no assumed public per-Hunk selection callback. It adds patch-header/coordinate
reconstruction and does not itself supply the expected full Index read-back.
`applies` is a check, not a concurrency transaction. The selected approach
avoids reparsing text headers and lets us validate exact resulting blobs. Tests
use Git CLI `show :path`, diff/cached/status as independent oracles. Reevaluate
for supported new/deleted files or measured overhead that justifies another
algorithm. No claim that either approach supports arbitrary filters.

### Index transaction and freshness

Refs are stateless HMAC-authenticated JSON, include checkout identity, HEAD,
entire raw Index digest, target working-byte digest, patch digest, Hunk ordinal,
staged flag, inspection kind, and expiry. Fixed diff options: normal flags,
context=3, interhunk=0, no similarity transform. Signing key is instance-local:
refs do not survive restart/another server/provider. TTL 1800 seconds, no patch
cache or eviction; expiry/restart errors are explicit. No eviction test is needed
because no retained-reference cache exists. Reevaluate if ref bytes dominate cost.

Stage validates before writing, acquires `index.lock` with exclusive creation,
revalidates, copies the complete index to a private temporary index, adds only
expected blob entries and serializes that index. It rechecks original Index,
HEAD and selected working bytes, fsyncs the prepared lock file and atomically
replaces Index. The lock is removed only if this invocation created it. No working
file is written. Read-back verifies every index path/OID/mode and target blob,
selected working bytes and HEAD. Existing extensions can be rewritten by libgit2;
this preserves entry semantics, not byte-identical Index serialization after stage.
Blob creation can leave unreachable ODB objects on a pre-publication failure;
Index and working tree remain unchanged. We do not roll back external changes.

This is cooperative locking with Git-compatible writers during stage, **not**
a filesystem CAS or protection against an actor that ignores/unlinks locks.
Other servers' reads and external file/HEAD writers can race; postchecks detect
many races but do not make a global transaction. RLock gives consistency among
provider instances in this process with the same resolved Index path. Reads do
not obtain an OS index.lock and can race external writes. External activity
requires ref reacquisition. Applied-but-failed verification returns
`outcome=applied_unverified`; prepublication failures are explicit errors. A process
crash can leave private temporary/lock files; no automatic cleanup of foreign locks.
No power-loss durability claim (no parent-directory fsync).

### Authority and supported changes

Root must equal an actual non-bare repository workdir. Reject absolute/escaping
paths, symlink traversal, metadata/private components, control/surrogate paths.
Stage only ordinary tracked non-executable text modifications, same mode,
nonconflicted entire index. Binary, renamed, mode-only, new/deleted and unmerged
changes cannot be staged. Read-only diff labels unsupported changes rather than
pretending they can stage. Untracked entries are in status, not ordinary diff.
No rename detection is enabled: a rename may appear as deletion/addition; both
are nonstageable. Staged observations are never stageable.

Any ancestor `.gitattributes`, repository info attributes, configured filters,
global attribute file and detected text/eol/encoding/ident/diff attributes reject
staging conservatively. Even inert attributes can be refused. This deliberately
avoids silently applying clean/smudge/encoding transformations. LF/CRLF/EOF tests
run with core.autocrlf=false; there is no general .gitattributes compatibility
claim. Reevaluate only with explicit conversion semantics and independent fixtures.

### Effects, annotations and output budget

Catalog entries carry READ/closed or MUTATE/closed and per-tid MCP-style hints.
Read entries set readOnlyHint=true/openWorldHint=false and omit destructive and
idempotent hints (meaningless for reads). Stage uses false/true/false/false for
readOnly/destructive/idempotent/openWorld. Top-level endpoint aggregation remains
in existing mcp_adapter; it does not inherit one selected tid's hints.

Choose a **32 KiB complete CallToolResult serialized UTF-8 budget**, including
both text and structured representations, not 16 KiB or a global MCP limit.
This is provider-local; JSON-RPC framing/id and middleware metadata are outside
the bound. Budget is checked using the actual existing envelope serializer.
Pagination never truncates a file's Hunk metadata or a single inspected Hunk:
a single oversized item fails `oversize_response`. Status/diff limit defaults
100, max100. Continuations are signed and tied to scope, operation, observed
Index/HEAD and result fingerprint. Status fingerprint binds the status projection;
content-only edits with identical status do not change its rows. Diff fingerprints
bind patch bytes as well. Partial pages have complete=false and continuation;
inspect never returns a partial stageable ref. Maximum ref length4096, stage batch100.

Diff input preflight caps10000 tracked entries, 8 MiB per old/work file and64 MiB
combined old+working bytes before materializing patches. Index bytes cap8 MiB. Staged preflight scans HEAD and Index, including deletions.
Gitlinks are skipped in blob-size lookup; they remain nonstageable.
A fresh unborn checkout without an Index is unsupported by this MVP.
Status still uses libgit2's complete status scan; untracked directory traversal
and transient native allocation are not a strict streaming-memory guarantee.
No patch/reference cache is retained. Limits are conservative initial choices:
measure coverage, response bytes and error rates before changing them. Long single
Hunks are refused rather than silently staged. The benchmark makes the cost of
full scans, HMAC refs, page regeneration and envelope checks visible.

## Validation and performance

See [execution ledger](../git-operations-plan.md), the Git fixture tests and
[ASV report](../../lab/performance/reports/2026-12-07-git-operations.md).
Synthetic workload git-text-v1 scales changed files1/16/64, three separated Hunks
per256-line file, deterministic seed20261207. Existing pre-staged file is always
preserved. CLI and pygit2 semantic projections are compared before measurement;
CLI read-back independently checks index blobs after stage. Microtimings exclude
fixture construction/oracle, include semantic projection and JSON serialization,
and include repo opening/security/refs in product operations. Stage additionally
includes index-byte reset on **every** timed invocation. E2E includes reset and
independent verification. CLI has no MCP ref security protocol: these compare
completed equivalent fixture tasks, not equal internal instructions or a claim
of equal authority guarantees. Real transport is tested separately, not timed
as an ASV stdio benchmark. Extend workload IDs/contracts deliberately; do not
compare across changed fixture or timing definitions as a regression.

## Backend selection and scoped queries (2026-12-07)

The user-approved comparison selected pygit2 1.21.0 rather than a predetermined
Dulwich migration. Canonical TIDs remain git.*.pygit2; no aliases or Measurement
identity migration was necessary. Dulwich1.2.22 is only in the optional
git-experimental dependency group and laboratory code, with no product selector
or automatic fallback. See the new Git backend selection performance report.

Diff now preflights selected scope, enumerates status metadata, and materializes
only returned file patches plus at most one budget lookahead. Inspection resolves
one file; stage resolves each unique selected file once under the index lock.
Patch buffers retain their owner bytes through native hunk use. Scoped HEAD-side
deletion budgets remain enforced. Input fingerprinting reads scoped changed-file
bytes twice for consistency, but never makes a second content diff. This is
stateless cursor regeneration, not a retained patch cache.

Diff page byte accounting uses additive singleton envelope costs with one final
actual complete-envelope check; status uses bounded prefix search. Limits remain
32768 complete UTF-8 bytes,100 rows/refs,8MiB input/index and64MiB scoped diff input.
Cursor input changes can conservatively invalidate a page even if its projected
metadata would be unchanged. References explicitly bind backend pygit2/protocol2;
all references require reacquisition after restart or changed implementation.

core.filemode=false is honored for content changes on executable host files.
Configured filters/attributes remain nonstageable; no external filter command is
executed by these read paths. Unknown mandatory/split index extensions are refused
as unsupported_index_format. Optional extensions may be rewritten while entries
remain equivalent; no byte-identical post-stage index serialization claim.
A fresh unborn repository without index returns unsupported_unborn_index.
Selected working bytes are captured from the validated patch and checked before
publication, preventing a mid-resolution external edit from becoming a new baseline.

No main/remote/operational Measurement DB migration accompanies this backend choice.
Rollback uses the prior reviewed artifact/environment with fresh refs, never
rewinds a user checkout's HEAD/index and never enables an automatic backend fallback.
