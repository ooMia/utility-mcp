# Independent Read/Write implementation and measurements

Approved scope: user's DES-02 request, 2026-12-06. No commits, runtime switches, broad refactor or shared Symbol API.

1. Preserve five dirty baseline paths; add independent modules and tests. Native line observations use explicit references; existing PythonSymbols remains unchanged.
2. Test stale/path/overlap/Unicode/CRLF/EOF preservation first. Share only file snapshots and guarded byte application, not provider semantics.
3. Native: discover, literal search, line read/replace. Trail: explicit isolated Python scope snapshot, upstream graph nodes/edges, source-span inspection and adapter line replacement. Never edit from body_text. ast-grep CLI: stdin outline/run/scan; JSON match offsets, observed node replacement and candidate rewrite application. External CLI never gets workspace write flags.
4. Opt-in catalog via UTILITY_MCP_RW_ROOT and operator CLI paths; existing transport unchanged.
5. Test actual installed CLIs and production stdio on temporary fixtures. Python binding wheel compatibility is checked on 3.15; no runtime downgrade.
6. Add ASV benchmark over identical fixtures, unique results/config location and dirty snapshot provenance. Separate graph build from warm read/edit. Record unsupported tasks as N/A.
7. Run locked lint/format, pytest, ASV check/run; report exact failures and partial support. Review diff and preserve dirty baseline.
