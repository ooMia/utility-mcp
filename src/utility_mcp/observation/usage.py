"""Build aggregate usage reports from an offline SQLite snapshot."""

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from hashlib import file_digest, sha256
from pathlib import Path

from utility_mcp.observation import analytics
from utility_mcp.observation.migration import legacy_uuid_v7

_COMPLETED_SCHEMA_VERSION = 3
_LEGACY = """
SELECT c.tool AS endpoint, c.tid AS tid,
       julianday(c.started_at) AS started, c.run_id IS NOT NULL AS labeled,
       COALESCE(r.outcome, 'incomplete') AS outcome, r.error_code,
       r.duration_ns, c.request_bytes, r.response_bytes,
       0 AS request_body, 0 AS response_body,
       'legacy_unavailable' AS capture_status, c.started_at AS start_value
FROM {schema}.calls c LEFT JOIN {schema}.responses r USING (call_id)
"""
_V3 = """
SELECT o.endpoint, o.tid, julianday(o.started_at / 1000000.0, 'unixepoch')
           AS started,
       NULL AS labeled,
       CASE WHEN o.error_code IS NULL THEN 'success' ELSE 'error' END AS outcome,
       o.error_code, o.duration_ns, o.request_bytes, o.response_bytes,
       p.data IS NOT NULL AS request_body, 0 AS response_body,
       o.request_capture_status AS capture_status, o.started_at AS start_value
FROM main.observations o LEFT JOIN main.request_payloads p
    ON p.id = o.request_payload_id
"""
_VIEWS = """
CREATE TEMP VIEW usage_groups AS
SELECT scope, endpoint, tid, count(*) AS calls,
       strftime('%Y-%m-%dT%H:%M:%fZ', min(started)) AS first_utc,
       strftime('%Y-%m-%dT%H:%M:%fZ', max(started)) AS last_utc,
       count(DISTINCT date(started)) AS active_utc_days,
       count(*) FILTER (WHERE started IS NULL) AS invalid_timestamps,
       count(*) FILTER (WHERE outcome = 'success') AS success,
       count(*) FILTER (WHERE outcome = 'error') AS error,
       count(*) FILTER (WHERE outcome = 'incomplete') AS incomplete,
       sum(labeled) AS labeled_calls,
       sum(request_body) AS request_bodies_present,
       sum(response_body) AS response_bodies_present
FROM (
    SELECT 'total' AS scope, NULL AS endpoint, NULL AS tid,
           started, labeled, outcome, request_body, response_body FROM usage_calls
    UNION ALL
    SELECT 'endpoint', endpoint, NULL,
           started, labeled, outcome, request_body, response_body FROM usage_calls
    UNION ALL
    SELECT 'endpoint_tid', endpoint, tid,
           started, labeled, outcome, request_body, response_body FROM usage_calls
)
GROUP BY scope, endpoint, tid;
CREATE TEMP VIEW usage_errors AS
SELECT endpoint, tid, error_code, count(*) AS calls FROM usage_calls
WHERE outcome = 'error'
GROUP BY endpoint, tid, error_code;
CREATE TEMP VIEW usage_captures AS
SELECT capture_status, request_body, count(*) AS calls FROM usage_calls
GROUP BY capture_status, request_body;
CREATE TEMP VIEW usage_metrics AS
WITH expanded AS (
    SELECT 'total' AS scope, NULL AS endpoint, NULL AS tid,
           duration_ns, request_bytes, response_bytes FROM usage_calls
    UNION ALL
    SELECT 'endpoint', endpoint, NULL,
           duration_ns, request_bytes, response_bytes FROM usage_calls
    UNION ALL
    SELECT 'endpoint_tid', endpoint, tid,
           duration_ns, request_bytes, response_bytes FROM usage_calls
), values_by_scope AS (
    SELECT scope, endpoint, tid, 'duration_ns' AS metric, duration_ns AS value
    FROM expanded
    UNION ALL
    SELECT scope, endpoint, tid, 'request_bytes', request_bytes FROM expanded
    UNION ALL
    SELECT scope, endpoint, tid, 'response_bytes', response_bytes FROM expanded
), ranked AS (
    SELECT *, row_number() OVER w AS rank,
              count(*) OVER (PARTITION BY scope, endpoint, tid, metric) AS n
    FROM values_by_scope WHERE value IS NOT NULL
    WINDOW w AS (PARTITION BY scope, endpoint, tid, metric ORDER BY value)
)
SELECT scope, endpoint, tid, metric, count(*) AS samples,
       min(value) AS min, max(value) AS max,
       max(value) FILTER (WHERE rank = (n + 1) / 2) AS p50,
       max(value) FILTER (WHERE rank = (19 * n + 19) / 20) AS p95
FROM ranked GROUP BY scope, endpoint, tid, metric;
"""
_QUERIES = {
    "usage": "SELECT * FROM usage_groups ORDER BY scope, endpoint, tid",
    "errors": "SELECT * FROM usage_errors ORDER BY endpoint, tid, error_code",
    "capture": "SELECT * FROM usage_captures ORDER BY capture_status, request_body",
    "metrics": "SELECT * FROM usage_metrics ORDER BY scope, endpoint, tid, metric",
}


def aggregate(
    connection: sqlite3.Connection, version: int, *, analysis: dict | None = None
) -> dict:
    """Query versioned application metadata through connection-local views."""
    if version not in (1, 2, _COMPLETED_SCHEMA_VERSION):
        raise ValueError(f"Unsupported observation database version {version}")
    calls = (
        _V3 if version == _COMPLETED_SCHEMA_VERSION else _LEGACY.format(schema="main")
    )
    if analysis is not None:
        connection.row_factory = sqlite3.Row
        connection.execute("CREATE TEMP VIEW source_calls AS " + calls)
        analytics.prepare(connection, analysis)
        if analysis["view"] != "summary":
            return analytics.analyze(connection, analysis)
        calls = "SELECT * FROM selected"
    connection.executescript(_VIEWS)
    return _aggregate_calls(connection, calls)


def _aggregate_calls(connection: sqlite3.Connection, calls: str) -> dict:
    connection.row_factory = sqlite3.Row
    connection.execute("DROP VIEW IF EXISTS temp.usage_calls")
    connection.execute(f"CREATE TEMP VIEW usage_calls AS {calls}")
    return {
        name: [dict(row) for row in connection.execute(query)]
        for name, query in _QUERIES.items()
    }


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _snapshot_digest(path: Path) -> str:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise ValueError("Use an offline snapshot without SQLite sidecars")
    return _digest(path)


def _lifecycle(report: dict, inventory: dict) -> list[dict]:
    by_name = {}
    for entry in inventory["tools"]:
        for name in (entry["tid"], *entry.get("aliases", [])):
            if name in by_name:
                raise ValueError(f"Duplicate inventory name {name!r}")
            by_name[name] = entry
    observed = {
        row["tid"]
        for row in report["usage"]
        if row["scope"] == "endpoint_tid" and row["tid"] is not None
    }
    observed.update(entry["tid"] for entry in inventory["tools"])
    rows = []
    for name in sorted(observed):
        entry = by_name.get(name)
        rows.append(
            {
                "observed_tid": name,
                "canonical_tid": entry["tid"] if entry else None,
                "classification": (
                    "unlisted"
                    if entry is None
                    else "canonical"
                    if entry["tid"] == name
                    else "alias"
                ),
                "listed": entry is not None,
                "replacement_tid": inventory.get("replacements", {}).get(name),
            }
        )
    return rows


def _offline_uri(path: Path) -> str:
    return path.as_uri() + "?mode=ro&immutable=1"


def _check_input(connection: sqlite3.Connection, schema: str = "main") -> int:
    if connection.execute(f"PRAGMA {schema}.quick_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite quick_check failed")
    if connection.execute(f"PRAGMA {schema}.foreign_key_check").fetchone() is not None:
        raise ValueError("SQLite foreign_key_check failed")
    return connection.execute(f"PRAGMA {schema}.user_version").fetchone()[0]


def _check_imports(connection: sqlite3.Connection) -> None:
    imported = """
        SELECT id FROM main.observations
        WHERE request_capture_status = 'legacy_unavailable'
    """
    if connection.execute(imported + " LIMIT 1").fetchone() is None:
        return

    def converted_id(call_id: str, started_at: str) -> bytes:
        return legacy_uuid_v7(call_id, started_at).bytes

    connection.create_function("converted_id", 2, converted_id, deterministic=True)
    unmatched = connection.execute(
        imported  # noqa: S608 -- both query fragments are fixed SQL.
        + """
        EXCEPT
        SELECT converted_id(c.call_id, c.started_at)
        FROM legacy.calls c JOIN legacy.responses r USING (call_id)
        """
    )
    if unmatched.fetchone() is not None:
        raise ValueError("Legacy archive does not cover all imported v3 calls")


def _summarize_history(
    connection: sqlite3.Connection, legacy_path: Path, version: int
) -> tuple[dict, int]:
    if version != _COMPLETED_SCHEMA_VERSION:
        raise ValueError("Combined history requires a v3 snapshot")
    connection.execute("ATTACH DATABASE ? AS legacy", (_offline_uri(legacy_path),))
    legacy_version = _check_input(connection, "legacy")
    if legacy_version not in (1, 2):
        raise ValueError("Legacy archive must use schema v1 or v2")
    _check_imports(connection)
    legacy_calls = _LEGACY.format(schema="legacy")
    native_calls = _V3 + "WHERE o.request_capture_status <> 'legacy_unavailable'"
    connection.executescript(_VIEWS)
    report = _aggregate_calls(connection, legacy_calls + " UNION ALL " + native_calls)
    report["cohorts"] = {
        f"legacy_v{legacy_version}": _aggregate_calls(connection, legacy_calls),
        "native_v3": _aggregate_calls(connection, native_calls),
    }
    return report, legacy_version


def read_snapshot(
    path: Path, inventory: Path | None = None, *, legacy_archive: Path | None = None
) -> dict:
    """Summarize an offline snapshot, optionally with its authoritative legacy archive."""
    path = path.resolve(strict=True)
    before = _snapshot_digest(path)
    legacy_path = legacy_archive.resolve(strict=True) if legacy_archive else None
    legacy_digest = _snapshot_digest(legacy_path) if legacy_path else None
    with closing(sqlite3.connect(_offline_uri(path), uri=True)) as connection:
        version = _check_input(connection)
        if legacy_path is None:
            report = aggregate(connection, version)
            legacy_version = None
        else:
            report, legacy_version = _summarize_history(
                connection, legacy_path, version
            )
    if _snapshot_digest(path) != before or (
        legacy_path is not None and _snapshot_digest(legacy_path) != legacy_digest
    ):
        raise ValueError("Snapshot changed during analysis")
    report["provenance"] = {
        "rule": "observation-usage/v2",
        "scope": "all_recorded_history" if legacy_path else "offline_snapshot",
        "snapshot_sha256": before,
        "schema_version": version,
        "sqlite_version": sqlite3.sqlite_version,
        "inventory_sha256": None,
    }
    if legacy_path is not None:
        report["provenance"]["legacy_archive_sha256"] = legacy_digest
        report["provenance"]["legacy_schema_version"] = legacy_version
    report["lifecycle"] = []
    if inventory is not None:
        data = inventory.read_bytes()
        report["provenance"]["inventory_sha256"] = sha256(data).hexdigest()
        report["lifecycle"] = _lifecycle(report, json.loads(data))
    return report


def _cell(value: object) -> str:
    if value is None:
        return "—"
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace("|", "&#124;")
        .replace("[", "&#91;")
        .replace("@", "&#64;")
        .replace("`", "&#96;")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def _table(columns: tuple[str, ...], rows: list[dict]) -> list[str]:
    return [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
        *("| " + " | ".join(_cell(row[key]) for key in columns) + " |" for row in rows),
    ]


def markdown(report: dict) -> str:
    """Format deterministic GitHub tables and evidence-bound observations."""
    lines = ["# Utility-MCP 호출 통계", "", "## 출처", ""]
    lines += _table(
        ("key", "value"),
        [{"key": key, "value": value} for key, value in report["provenance"].items()],
    )
    lines += _markdown_sections(report, "##")
    for name, cohort in report.get("cohorts", {}).items():
        lines += ["", f"## {name}"]
        lines += _markdown_sections(cohort, "###")
    return "\n".join(lines)


def _markdown_sections(report: dict, heading: str) -> list[str]:
    usage = report["usage"]
    totals = next((row for row in usage if row["scope"] == "total"), None)
    lines = ["", f"{heading} 호출 · 결과 · 데이터 커버리지", ""]
    lines += _table(
        (
            "scope",
            "endpoint",
            "tid",
            "calls",
            "first_utc",
            "last_utc",
            "active_utc_days",
            "success",
            "error",
            "incomplete",
            "labeled_calls",
            "invalid_timestamps",
            "request_bodies_present",
            "response_bodies_present",
        ),
        usage,
    )
    for title, key, cols in (
        (
            "분포 · nearest-rank",
            "metrics",
            (
                "scope",
                "endpoint",
                "tid",
                "metric",
                "samples",
                "min",
                "p50",
                "p95",
                "max",
            ),
        ),
        ("오류 코드", "errors", ("endpoint", "tid", "error_code", "calls")),
        ("요청 capture", "capture", ("capture_status", "request_body", "calls")),
        (
            "현재 목록과 대조",
            "lifecycle",
            (
                "observed_tid",
                "canonical_tid",
                "classification",
                "listed",
                "replacement_tid",
            ),
        ),
    ):
        if key in report:
            lines += ["", f"{heading} {title}", "", *_table(cols, report[key])]
    lines += ["", f"{heading} 인사이트", ""]
    if totals is None:
        return [*lines, "- 기록된 호출이 없습니다.", ""]
    done = totals["success"] + totals["error"]
    lines += [
        (
            f"- 기록 {totals['calls']:,}건 가운데 결과가 있는 호출은 {done:,}건, "
            f"legacy에서 미완료로 기록된 호출은 {totals['incomplete']:,}건입니다."
        ),
    ]
    if done:
        rate = totals["error"] / done
        lines.append(
            f"- 응답이 기록된 호출의 오류 비율은 {totals['error']:,}/{done:,} ({rate:.1%})입니다."
        )
    endpoints = [row for row in usage if row["scope"] == "endpoint"]
    dominant = max(endpoints, key=lambda row: row["calls"])
    lines.append(
        f"- 최대 호출 endpoint는 {_cell(dominant['endpoint'])}이며 "
        f"{dominant['calls']:,}/{totals['calls']:,}건을 차지합니다.",
    )
    aliases = {
        r["observed_tid"]
        for r in report.get("lifecycle", [])
        if r["classification"] == "alias"
    }
    if report.get("lifecycle"):
        alias_calls = sum(
            r["calls"]
            for r in usage
            if r["scope"] == "endpoint_tid" and r["tid"] in aliases
        )
        lines.append(
            f"- 제공한 현재 목록의 alias 문자열로 기록된 호출은 {alias_calls:,}건입니다."
        )
    lines += [
        "- 호출량은 Provider 대체 후보를 좁히는 근거입니다. 제거에는 기능과 소비자 대조가 필요합니다.",
        "",
    ]
    return lines


def main() -> None:
    """Render a reproducible Markdown or JSON report to standard output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--legacy-archive", type=Path)
    history.add_argument("--snapshot-only", action="store_true")
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    try:
        report = read_snapshot(
            args.snapshot, args.inventory, legacy_archive=args.legacy_archive
        )
        if (
            report["provenance"]["schema_version"] == _COMPLETED_SCHEMA_VERSION
            and args.legacy_archive is None
            and not args.snapshot_only
        ):
            parser.error(
                "Provide --legacy-archive for full history or use --snapshot-only"
            )
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError) as exc:
        parser.exit(2, f"usage report: {exc}\n")
    if args.format == "json":
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(markdown(report))


if __name__ == "__main__":
    main()
