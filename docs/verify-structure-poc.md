# Version-bound Structural Verification PoC
Decisions before implementation, 2026-12-07.

Native Python compiles fixed bytes (dont_inherit=True, optimize=0), then parses the same bytes. Never execute source. Count syntactic ast.Call.func ast.Name across all scopes, decorators and dead branches, without binding resolution.

Strict inputs: existing .py under Workspace policy; lowercase SHA256; 2..16 checks; exactly one python.compiles expected true and at least one python.direct_call_count with integer expected 0..200000. Unique NFKC identifier IDs and unique NFKC non-keyword callees (max 128 characters). Bool is not an integer. Global evidence limit 0..10 default 3.

Error precedence: malformed input uses InvalidToolArgumentsError, then Workspace policy/initial I/O errors propagate. Initial stale, unsupported encoding, NUL, resource limits yield UNKNOWN. Compile failure yields compiles FAIL and calls UNKNOWN. Final digest mismatch or final read failure overrides all checks to UNKNOWN, clears actual and evidence. Unexpected internal errors propagate through the existing error contract.

UTF8 BOM rejected. tokenize encoding detection must resolve via codecs.lookup to utf-8; aliases allowed. 1 MiB file budget, 200000 AST nodes; MemoryError/RecursionError UNKNOWN. Workspace >8 MiB policy error takes precedence. No process isolation or wall-clock bound; CPython limits and trusted Workspace apply. Final observation always attempted following initial snapshot unless an internal error interrupts. Cannot detect ABA or changes after final observation.

Canonical checks_digest: SHA256 of ASCII json.dumps(checks,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False). Array order significant. Output checks input order; evidence assigned failing conditions first, then input order; each condition source order. Half-open UTF8 offsets use original bytes and physical CRLF/CR/LF lines. Columns are zero-based UTF8 bytes, lines one-based. Evidence has coordinates, no source snippets. Whole AST evaluated before evidence limit. evaluation_complete means every condition evaluated on stable supported bytes.

Implementation plan: direct unit literal-oracle tests then evaluator; provider/schema/allowlist/runtime boundary; B01/B02/B03 and ASV; full pytest/Ruff. Preserve raw provenance. No merge/push or required commit. Product adoption is separate.
