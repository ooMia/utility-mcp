"""Bounded, metadata-only analysis of a single instance's committed calls."""

import re
import sqlite3
from datetime import UTC, datetime, timedelta

from utility_mcp.registry import InvalidToolArgumentsError, Object

SORTS = ("calls", "errors", "failure_rate", "p50", "p95", "total_duration")
PROPERTIES = {
    "current_only": {
        "type": "boolean",
        "description": "Compatibility option. MCP always reads only this instance.",
    },
    "view": {"enum": ["summary", "tools", "detail", "errors", "trend"]},
    "tid": {"type": "string", "minLength": 1, "maxLength": 256},
    "since": {"type": "string"},
    "until": {"type": "string"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
    "min_calls": {"type": "integer", "minimum": 1, "maximum": 9223372036854775807},
    "sort_by": {"enum": list(SORTS)},
}


def _utc(value: str) -> datetime:
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise InvalidToolArgumentsError from exc
    if stamp.utcoffset() != timedelta(0) or "T" not in value:
        raise InvalidToolArgumentsError
    return stamp


def parameters(args: Object) -> Object:
    """Normalize explicit UTC bounds and enforce view-specific arguments."""
    view = args.get("view", "summary")
    if view == "detail" and not args.get("tid"):
        raise InvalidToolArgumentsError
    if ("sort_by" in args and view != "tools") or (
        view == "summary" and {"limit", "min_calls"} & args.keys()
    ):
        raise InvalidToolArgumentsError
    since = _utc(args["since"]) if "since" in args else None
    until = _utc(args["until"]) if "until" in args else datetime.now(UTC)
    if since and since >= until:
        raise InvalidToolArgumentsError
    return {
        "view": view,
        "tid": args.get("tid"),
        "since": since.isoformat(timespec="microseconds") if since else None,
        "until": until.isoformat(timespec="microseconds"),
        "sort_by": args.get("sort_by", "calls"),
        "limit": args.get("limit", 10),
        "min_calls": args.get("min_calls", 1),
    }


def _code(value: str | None) -> str:
    return value if value and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value) else "other"


def _start_utc(value: str | int | None) -> str | None:
    """Preserve microseconds across UTC day and exclusive interval boundaries."""
    if value is None:
        return None
    try:
        if isinstance(value, int):
            stamp = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=value)
        else:
            stamp = datetime.fromisoformat(value)
            stamp = stamp.astimezone(UTC) if stamp.tzinfo else stamp.replace(tzinfo=UTC)
    except ValueError, OverflowError:
        return None
    return stamp.isoformat(timespec="microseconds")


def prepare(db: sqlite3.Connection, params: Object) -> None:
    """Materialize metadata once on the read-only connection's temporary store."""
    db.create_function("public_code", 1, _code, deterministic=True)
    db.create_function("start_utc", 1, _start_utc, deterministic=True)
    db.execute(
        """CREATE TEMP TABLE period AS
        WITH normalized AS MATERIALIZED (
            SELECT *, start_utc(start_value) AS instant FROM source_calls
        )
        SELECT * FROM normalized WHERE (:since IS NULL OR instant>=:since)
        AND (instant<:until OR (instant IS NULL AND :since IS NULL))""",
        params,
    )
    db.execute("CREATE TEMP TABLE filters(target TEXT)")
    db.execute("INSERT INTO filters VALUES (:tid)", params)
    db.execute("""CREATE TEMP VIEW selected AS SELECT p.* FROM period p,filters
        WHERE target IS NULL OR tid=target""")


_GROUPS = """
WITH grouped AS (
 SELECT *, CASE :group_by WHEN 'day' THEN substr(instant,1,10)
              WHEN 'endpoint' THEN endpoint ELSE tid END AS label
 FROM selected WHERE tid IS NOT NULL
), ranked AS (
 SELECT *, row_number() OVER (PARTITION BY label ORDER BY duration_ns IS NULL,duration_ns) AS pos,
 count(duration_ns) OVER (PARTITION BY label) AS n FROM grouped WHERE label IS NOT NULL
), metrics AS (
 SELECT label,count(*) AS calls,sum(outcome='success') AS success,
 sum(outcome='error') AS errors,sum(outcome='incomplete') AS incomplete,
 1.0*sum(outcome='error')/sum(outcome IN ('success','error')) AS failure_rate,
 1.0*count(*)/(SELECT count(tid) FROM period) AS usage_share,
 count(duration_ns) AS latency_samples,
 max(duration_ns) FILTER (WHERE pos=(n+1)/2)/1e6 AS p50_ms,
 max(duration_ns) FILTER (WHERE pos=(19*n+19)/20)/1e6 AS p95_ms,
 max(duration_ns)/1e6 AS max_ms,sum(duration_ns/1e6) AS total_duration_ms,
 min(instant) AS first_seen,
 max(instant) AS last_seen
 FROM ranked GROUP BY label HAVING count(*)>=:min_calls
)
SELECT *,count(*) OVER () AS matched FROM metrics
ORDER BY CASE WHEN :group_by='day' THEN label END DESC,
 CASE :sort_by WHEN 'calls' THEN calls WHEN 'errors' THEN errors
 WHEN 'failure_rate' THEN failure_rate WHEN 'p50' THEN p50_ms
 WHEN 'p95' THEN p95_ms WHEN 'total_duration' THEN total_duration_ms END DESC,
 label LIMIT :limit
"""
_ERRORS = """
SELECT public_code(error_code) AS code,count(*) AS errors,count(*) OVER () AS matched
FROM selected WHERE outcome='error' AND tid IS NOT NULL
GROUP BY code HAVING count(*)>=:min_calls ORDER BY errors DESC,code LIMIT :limit
"""


def _rows(
    db: sqlite3.Connection, params: Object, group: str
) -> tuple[list[Object], int]:
    error_view = group == "errors"
    rows = [
        dict(row)
        for row in db.execute(
            _ERRORS if error_view else _GROUPS, {**params, "group_by": group}
        )
    ]
    matched = 0
    for row in rows:
        matched = row.pop("matched")
        if not error_view:
            row[group] = _code(row.pop("label"))
    return rows, matched


def analyze(db: sqlite3.Connection, params: Object) -> Object:
    """Rank observed TIDs before limiting and retain the full period denominator."""
    view = params["view"]
    group = {"trend": "day", "errors": "errors"}.get(view, "tid")
    rows, count = _rows(db, params, group)
    result: Object = {
        "view": view,
        "total_calls": db.execute("SELECT count(tid) FROM period").fetchone()[0],
        "matched": count,
        "returned": len(rows),
        "truncated": count > len(rows),
    }
    if view == "detail":
        result["tool"] = rows[0] if rows else None
        if rows:
            options = {**params, "min_calls": 1}
            for key, field in (("endpoint", "endpoints"), ("errors", "errors")):
                items, size = _rows(db, options, key)
                result[field] = items
                result["truncated"] |= size > len(items)
    else:
        result[view] = rows
    return result
