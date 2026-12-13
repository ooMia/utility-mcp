"""Read committed Utility MCP usage without importing its runtime or writing its DB."""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from threading import Lock

MAX_REPORT_BYTES = 4 * 1024 * 1024
MAX_GROUPS = 100
TIMEOUT_SECONDS = 10
_QUERY_LOCK = Lock()
_FIELDS = (
    "scope", "endpoint", "tid", "calls", "success", "error", "incomplete",
    "first_utc", "last_utc", "active_utc_days", "request_bodies_present",
    "response_bodies_present",
)
_PROVENANCE = ("rule", "schema_version", "scope", "legacy_schema_version")


class UsageUnavailable(Exception):
    """The explicitly configured read-only statistics source is unavailable."""


def summarize(report):
    """Project only aggregate fields; never forward an arbitrary CLI document."""
    usage, metrics = report["usage"], report["metrics"]
    groups = {}
    for item in metrics:
        if item["metric"] not in ("duration_ns", "request_bytes", "response_bytes"):
            continue
        key = item["scope"], item["endpoint"], item["tid"]
        groups.setdefault(key, {})[item["metric"]] = {
            name: item[name] for name in ("samples", "min", "max", "p50", "p95")
        }

    def project(row):
        key = row["scope"], row["endpoint"], row["tid"]
        return {**{name: row.get(name) for name in _FIELDS},
                "metrics": groups.get(key, {})}

    total = next((row for row in usage if row["scope"] == "total"), None)
    endpoints = sorted(
        (row for row in usage if row["scope"] == "endpoint"),
        key=lambda row: (-row["calls"], row["endpoint"] or ""),
    )
    tids = sorted(
        (row for row in usage if row["scope"] == "endpoint_tid"),
        key=lambda row: (-row["calls"], row["endpoint"] or "", row["tid"] or ""),
    )
    return {
        "source": "utility-mcp",
        "provenance": {key: report["provenance"][key] for key in _PROVENANCE
                       if key in report["provenance"]},
        "total": project(total) if total is not None else None,
        "endpoints": [project(row) for row in endpoints[:MAX_GROUPS]],
        "tids": [project(row) for row in tids[:MAX_GROUPS]],
        "truncated": {
            "endpoints": len(endpoints) > MAX_GROUPS,
            "tids": len(tids) > MAX_GROUPS,
        },
    }


def _absolute_path(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise UsageUnavailable("invalid_configuration")
    return path


def read_usage():
    """Invoke the existing CLI in its own locked environment, not through MCP.

    No path, executable, or arguments originate from HTTP input. By default
    only the explicitly configured current database is queried.
    """
    database = os.environ.get("NODEPULSE_MEASUREMENT_DB")
    if not database:
        return {"status": "disabled", "data": None}
    if not _QUERY_LOCK.acquire(blocking=False):
        raise UsageUnavailable("query_busy")
    try:
        cli = os.environ.get("NODEPULSE_USAGE_EXECUTABLE")
        if cli is None:
            cli = str(Path(__file__).resolve().parents[3] / ".venv/bin/utility-mcp-usage")
        executable = _absolute_path(cli)
        db = _absolute_path(database)
        argv = [str(executable), "--database", str(db), "--format", "json"]
        archive = os.environ.get("NODEPULSE_LEGACY_ARCHIVE")
        if archive:
            argv.extend(("--legacy-archive", str(_absolute_path(archive))))
        else:
            argv.append("--current-only")
        # Avoid collecting an arbitrarily large report in memory. The CLI
        # has its own SQLite read deadline; the outer timeout bounds execution.
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                argv, stdout=output, stderr=subprocess.DEVNULL,
                timeout=TIMEOUT_SECONDS, check=False, shell=False,
            )
            if result.returncode != 0:
                raise UsageUnavailable("query_failed")
            if output.tell() > MAX_REPORT_BYTES:
                raise UsageUnavailable("report_too_large")
            output.seek(0)
            report = json.load(output)
        return {"status": "available", "data": summarize(report)}
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        raise UsageUnavailable("query_failed") from exc
    finally:
        _QUERY_LOCK.release()
