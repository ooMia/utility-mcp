"""Report committed usage from the configured observation database."""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from time import monotonic

from utility_mcp.measurement import Measurement
from utility_mcp.observation.usage import (
    _COMPLETED_SCHEMA_VERSION,
    _snapshot_digest,
    _summarize_history,
    aggregate,
    markdown,
)
from utility_mcp.registry import READ, Object, Tool

LEGACY_ARCHIVE_ENV = "UTILITY_MCP_LEGACY_ARCHIVE"
LEGACY_ARCHIVE_NAME = "measurement-legacy.sqlite3"
_READ_TIMEOUT = 5.0


class LegacyArchiveRequiredError(ValueError):
    """A v3 full-history report requires its legacy input."""


def _legacy_archive(database: Path) -> Path | None:
    configured = os.environ.get(LEGACY_ARCHIVE_ENV)
    if configured:
        return Path(configured).expanduser().resolve()
    adjacent = database.with_name(LEGACY_ARCHIVE_NAME)
    return adjacent if adjacent.is_file() else None


def read_live(
    database: Path, legacy_archive: Path | None = None, *, current_only: bool = False
) -> Object:
    """Read one committed SQLite snapshot without creating a report database."""
    database = database.expanduser().resolve()
    deadline = monotonic() + _READ_TIMEOUT
    with closing(
        sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
            timeout=_READ_TIMEOUT,
            autocommit=True,
        )
    ) as connection:
        connection.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
        connection.execute("BEGIN")
        version = connection.execute("PRAGMA main.user_version").fetchone()[0]
        provenance: Object = {
            "rule": "observation-usage/v2",
            "schema_version": version,
            "scope": "current_database",
        }
        if version == _COMPLETED_SCHEMA_VERSION and not current_only:
            archive = legacy_archive or _legacy_archive(database)
            if archive is None:
                raise LegacyArchiveRequiredError("legacy_archive_required")
            archive = archive.expanduser().resolve(strict=True)
            digest = _snapshot_digest(archive)
            report, legacy_version = _summarize_history(connection, archive, version)
            if _snapshot_digest(archive) != digest:
                raise ValueError("Legacy archive changed during analysis")
            provenance.update(
                scope="all_recorded_history",
                legacy_schema_version=legacy_version,
                legacy_archive_sha256=digest,
            )
        else:
            report = aggregate(connection, version)
            if version in (1, 2):
                provenance["scope"] = "active_legacy_database"
        connection.execute("ROLLBACK")
    report["provenance"] = provenance
    report["lifecycle"] = []
    return report


def _summary(report: Object) -> Object:
    total = next((row for row in report["usage"] if row["scope"] == "total"), None)
    return {
        "calls": total["calls"] if total else 0,
        "totals": total,
        "metrics": [row for row in report["metrics"] if row["scope"] == "total"],
        "endpoints": [row for row in report["usage"] if row["scope"] == "endpoint"],
    }


def statistics_tool(database: Path) -> Tool:
    """Bind statistics to the server's own database and configured archive."""

    def statistics(*, current_only: bool = False) -> Object:
        report = read_live(database, current_only=current_only)
        return {
            "provenance": report["provenance"],
            **_summary(report),
            "cohorts": {
                name: _summary(cohort)
                for name, cohort in report.get("cohorts", {}).items()
            },
        }

    return Tool(
        tid="measurement.read.statistics",
        description=(
            "Summarize all committed calls by endpoint, with outcomes and p50/p95. "
            "For v3, include the configured legacy archive by default."
        ),
        labels=("measurement", "observation"),
        input_schema={
            "type": "object",
            "properties": {"current_only": {"type": "boolean"}},
            "additionalProperties": False,
        },
        example_args={},
        run=statistics,
        behavior=READ,
    )


def main() -> None:
    """Print usage from the same database path as the server by default."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--legacy-archive", type=Path)
    history.add_argument("--current-only", action="store_true")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    database = args.database or Measurement.from_environment().path
    try:
        report = read_live(
            database, args.legacy_archive, current_only=args.current_only
        )
    except LegacyArchiveRequiredError:
        parser.exit(2, f"Set {LEGACY_ARCHIVE_ENV} or pass --current-only\n")
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(2, f"usage report: {exc}\n")
    if args.format == "json":
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(markdown(report))


if __name__ == "__main__":
    main()
