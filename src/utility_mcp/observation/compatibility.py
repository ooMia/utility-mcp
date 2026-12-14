"""Read-only compatibility for existing SQL consumers of a live v3 database."""

import sqlite3

from utility_mcp.measurement import SCHEMA

# Keep the original name registry and historical bindings. Only the last two
# legacy statements create the old request/response writer tables.
IDENTITIES = SCHEMA[:-2]
CONTEXT = """CREATE TABLE call_context (
    id BLOB PRIMARY KEY REFERENCES observations(id),
    session_id TEXT NOT NULL, run_id TEXT,
    target_known INTEGER NOT NULL CHECK (target_known IN (0,1)),
    generation INTEGER, content_sha256 TEXT,
    CHECK ((generation IS NULL) = (content_sha256 IS NULL))
) STRICT"""
CALLS = """CREATE VIEW calls AS
SELECT o.rowid AS rowid, lower(hex(o.id)) AS call_id,
       COALESCE(c.session_id, CAST(o.server_instance_id AS TEXT)) AS session_id,
       c.run_id, n.tool_id, t.tool_id AS target_id, o.endpoint AS tool, o.tid,
       strftime('%Y-%m-%dT%H:%M:%S',o.started_at/1000000,'unixepoch')
           || printf('.%06d+00:00',o.started_at%1000000) AS started_at,
       o.request_bytes
FROM observations o LEFT JOIN call_context c ON c.id=o.id
LEFT JOIN tool_names n ON n.name=o.endpoint
LEFT JOIN tool_names t ON t.name=o.tid AND c.target_known=1"""
RESPONSES = """CREATE VIEW responses AS
SELECT lower(hex(id)) AS call_id,
       strftime('%Y-%m-%dT%H:%M:%S',(started_at+duration_ns/1000)/1000000,'unixepoch')
           || printf('.%06d+00:00',(started_at+duration_ns/1000)%1000000) AS finished_at,
       duration_ns, response_bytes,
       CASE WHEN error_code IS NULL THEN 'success' ELSE 'error' END AS outcome,
       error_code
FROM observations"""
CATALOG = """CREATE VIEW catalog_calls AS
SELECT lower(hex(id)) AS call_id, generation, content_sha256
FROM call_context WHERE generation IS NOT NULL"""


def views(*, legacy: bool, revisions: bool, old_revisions: bool) -> dict[str, str]:
    """Preserve original IDs and unfinished calls without counting imports twice."""
    calls, responses = CALLS, RESPONSES
    if legacy:
        calls += """
WHERE o.request_capture_status <> 'legacy_unavailable'
UNION ALL SELECT rowid - (SELECT max(rowid) FROM legacy_calls), * FROM legacy_calls"""
        responses += """
WHERE request_capture_status <> 'legacy_unavailable'
UNION ALL SELECT * FROM legacy_responses"""
    result = {"calls": calls, "responses": responses}
    if revisions:
        result["catalog_calls"] = CATALOG
        if old_revisions:
            result["catalog_calls"] += " UNION ALL SELECT * FROM legacy_catalog_calls"
    return result


def validate_live_schema(extra: dict[str, str]) -> bool:
    """Allow exactly the server's name tables, context and compatibility views."""
    legacy = "legacy_calls" in extra
    old_revisions = "legacy_catalog_calls" in extra
    expected = views(
        legacy=legacy,
        revisions="catalog_calls" in extra,
        old_revisions=old_revisions,
    )
    expected["call_context"] = CONTEXT
    for sql in IDENTITIES:
        expected[sql.split()[2]] = sql.strip()
    if legacy:
        for table in ("legacy_calls", "legacy_responses"):
            if not extra.get(table, "").startswith(f'CREATE TABLE "{table}"'):
                return False
            expected[table] = extra[table]
        if old_revisions and "catalog_calls" in expected:
            expected["legacy_catalog_calls"] = extra["legacy_catalog_calls"]
    # V1 used an inline primary key declaration for this single column.
    inline = "CREATE TABLE tool_identities (id TEXT PRIMARY KEY NOT NULL)"
    if extra.get("tool_identities") == inline:
        expected["tool_identities"] = inline
    return expected.keys() == extra.keys() and all(
        sql.split() == extra[name].split() for name, sql in expected.items()
    )


def install_views(db: sqlite3.Connection, *, revisions: bool) -> None:
    """Install once, inside the same transaction as the v3 schema."""
    tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema")}
    for sql in views(
        legacy="legacy_calls" in tables,
        revisions=revisions or "legacy_catalog_calls" in tables,
        old_revisions="legacy_catalog_calls" in tables,
    ).values():
        db.execute(sql)
