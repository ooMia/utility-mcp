import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

from utility_mcp.observation import live_usage
from utility_mcp.observation.migration import create_archive, legacy_uuid_v7
from utility_mcp.observation.usage import main, markdown, read_snapshot

pytestmark = pytest.mark.unit

_LEGACY = """
CREATE TABLE calls (
    call_id TEXT PRIMARY KEY, tool TEXT, tid TEXT, started_at TEXT,
    run_id TEXT, request_bytes INTEGER
);
CREATE TABLE responses (
    call_id TEXT PRIMARY KEY REFERENCES calls, outcome TEXT, error_code TEXT,
    duration_ns INTEGER, response_bytes INTEGER
);
INSERT INTO calls VALUES
    ('a', 'exec_read_tool', 'old', '2026-12-11T23:40:00-01:00', NULL, 0),
    ('b', 'exec_read_tool', 'new', '2026-12-12T00:00:00Z', 'bench', 11),
    ('c', 'exec_tool', NULL, '2026-12-10T00:00:00Z', NULL, NULL);
INSERT INTO responses VALUES
    ('a', 'success', NULL, 0, 5), ('b', 'error', 'invalid_args', 100, NULL);
"""


@pytest.mark.parametrize("version", [1, 2])
def test_legacy_statistics_keep_literal_targets_and_missing_responses(
    tmp_path: Path,
    version: int,
) -> None:
    source = tmp_path / "legacy.sqlite"
    with closing(sqlite3.connect(source)) as connection:
        connection.executescript(f"PRAGMA user_version={version};" + _LEGACY)
    inventory = tmp_path / "inventory.json"
    inventory.write_text(
        '{"tools":[{"tid":"new","aliases":["old"]},{"tid":"unused"}]}',
        encoding="utf-8",
    )

    original = source.read_bytes()
    report = read_snapshot(source, inventory)
    assert read_snapshot(source, inventory) == report
    assert source.read_bytes() == original
    total = next(row for row in report["usage"] if row["scope"] == "total")
    assert (total["calls"], total["success"], total["error"], total["incomplete"]) == (
        3,
        1,
        1,
        1,
    )
    assert (total["active_utc_days"], total["invalid_timestamps"]) == (2, 0)
    assert total["last_utc"] == "2026-12-12T00:40:00.000Z"
    assert total["labeled_calls"] == 1
    metrics = {(r["scope"], r["metric"]): r for r in report["metrics"]}
    latency = metrics["total", "duration_ns"]
    assert (latency["samples"], latency["p50"], latency["p95"]) == (2, 0, 100)
    assert metrics["total", "response_bytes"]["samples"] == 1
    assert report["errors"] == [
        {
            "endpoint": "exec_read_tool",
            "tid": "new",
            "error_code": "invalid_args",
            "calls": 1,
        },
    ]
    assert {
        row["observed_tid"]: row["classification"] for row in report["lifecycle"]
    } == {
        "new": "canonical",
        "old": "alias",
        "unused": "canonical",
    }
    assert "1/2 (50.0%)" in markdown(report)


def test_v3_body_availability_is_independent_of_historical_capture_status(
    tmp_path: Path,
) -> None:
    source = tmp_path / "v3.sqlite"
    with closing(sqlite3.connect(source)) as connection:
        connection.executescript("""
            PRAGMA user_version=3;
            CREATE TABLE request_payloads (id INTEGER PRIMARY KEY, data BLOB);
            CREATE TABLE observations (
                endpoint TEXT, tid TEXT, started_at INTEGER, error_code TEXT,
                duration_ns INTEGER, request_bytes INTEGER, response_bytes INTEGER,
                request_payload_id INTEGER REFERENCES request_payloads,
                request_capture_status TEXT
            );
            INSERT INTO request_payloads VALUES (1, x'01'), (2, NULL);
            INSERT INTO observations VALUES
                ('read_local','new',0,NULL,10,1,2,1,'stored_size_limit'),
                ('read_local','new',0,'invalid_args',20,4,NULL,2,'stored_size_limit');
        """)
    report = read_snapshot(source)
    total = next(row for row in report["usage"] if row["scope"] == "total")
    assert (total["calls"], total["success"], total["error"], total["incomplete"]) == (
        2,
        1,
        1,
        0,
    )
    assert total["labeled_calls"] is None
    assert total["request_bodies_present"] == 1
    assert total["response_bodies_present"] == 0


def test_refuses_snapshot_with_sidecar(tmp_path: Path) -> None:
    source = tmp_path / "copy.sqlite"
    source.touch()
    source.with_name("copy.sqlite-wal").touch()
    with pytest.raises(ValueError, match="sidecars"):
        read_snapshot(source)


def test_archived_view_includes_committed_wal_rows_only(tmp_path: Path) -> None:
    source = tmp_path / "live.sqlite"
    archive = tmp_path / "archive.sqlite"
    with closing(sqlite3.connect(source)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.executescript("PRAGMA user_version=2;" + _LEGACY)
        writer.execute(
            "INSERT INTO calls VALUES ('later', 'list_tools', NULL, NULL, NULL, NULL)"
        )
        receipt = create_archive(source, archive)
        rows = read_snapshot(archive)
        assert rows["provenance"]["snapshot_sha256"] == receipt.archive_sha256
        total = next(row for row in rows["usage"] if row["scope"] == "total")
        assert (
            total["calls"],
            total["success"],
            total["error"],
            total["incomplete"],
        ) == (3, 1, 1, 1)


def _history_inputs(
    tmp_path: Path, *, matching_archive: bool = True
) -> tuple[Path, Path]:
    legacy = tmp_path / "legacy.sqlite"
    snapshot = tmp_path / "v3.sqlite"
    started = "2026-12-12T00:00:00Z"
    old_id = "b8220180-1ebd-4236-86b2-a801bdcfcec1"
    with closing(sqlite3.connect(legacy)) as connection, connection:
        connection.executescript("PRAGMA user_version=2;" + _LEGACY)
        connection.execute("DELETE FROM responses")
        connection.execute("DELETE FROM calls")
        connection.executemany(
            "INSERT INTO calls VALUES (?, 'exec_read_tool', 'old', ?, NULL, 8)",
            [
                (old_id if matching_archive else "other", started),
                ("unfinished", started),
            ],
        )
        if matching_archive:
            connection.execute(
                "INSERT INTO responses VALUES (?, 'success', NULL, 1, 12)", (old_id,)
            )
    with closing(sqlite3.connect(snapshot)) as connection, connection:
        connection.executescript("""
            PRAGMA user_version=3;
            CREATE TABLE request_payloads (id INTEGER PRIMARY KEY, data BLOB);
            CREATE TABLE observations (
                id BLOB PRIMARY KEY, endpoint TEXT, tid TEXT, started_at INTEGER,
                error_code TEXT, duration_ns INTEGER, request_bytes INTEGER,
                response_bytes INTEGER, request_payload_id INTEGER REFERENCES request_payloads,
                request_capture_status TEXT
            );
        """)
        connection.executemany(
            """INSERT INTO observations
               VALUES (?, 'read_local', 'new', 1797033600000000, NULL,
                       ?, 8, 12, NULL, 'not_allowed')""",
            [(index.to_bytes(16, "big"), index) for index in range(1, 126)],
        )
        connection.execute(
            """INSERT INTO observations
               VALUES (?, 'exec_read_tool', 'old', 1797033600000000, NULL,
                       1, 8, 12, NULL, 'legacy_unavailable')""",
            (legacy_uuid_v7(old_id, started).bytes,),
        )
    return snapshot, legacy


def test_all_history_counts_each_call_once_and_recomputes_percentiles(
    tmp_path: Path,
) -> None:
    snapshot, legacy = _history_inputs(tmp_path)
    original = snapshot.read_bytes(), legacy.read_bytes()

    report = read_snapshot(snapshot, legacy_archive=legacy)
    total = next(row for row in report["usage"] if row["scope"] == "total")
    assert (total["calls"], total["success"], total["incomplete"]) == (127, 126, 1)
    latency = next(
        row
        for row in report["metrics"]
        if row["scope"] == "total" and row["metric"] == "duration_ns"
    )
    assert (latency["samples"], latency["p50"], latency["p95"]) == (126, 62, 119)
    assert {
        name: next(row["calls"] for row in cohort["usage"] if row["scope"] == "total")
        for name, cohort in report["cohorts"].items()
    } == {"legacy_v2": 2, "native_v3": 125}
    assert report["provenance"]["scope"] == "all_recorded_history"
    assert "## legacy_v2" in markdown(report)
    assert read_snapshot(snapshot, legacy_archive=legacy) == report
    assert (snapshot.read_bytes(), legacy.read_bytes()) == original


def test_history_refuses_archive_that_does_not_cover_v3_imports(tmp_path: Path) -> None:
    snapshot, legacy = _history_inputs(tmp_path, matching_archive=False)
    with pytest.raises(ValueError, match="does not cover all imported"):
        read_snapshot(snapshot, legacy_archive=legacy)


def test_v3_cli_requires_archive_or_explicit_snapshot_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    snapshot, _ = _history_inputs(tmp_path)
    monkeypatch.setattr(sys, "argv", ["usage", "--snapshot", str(snapshot)])
    with pytest.raises(SystemExit, match="2"):
        main()
    assert "Provide --legacy-archive" in capsys.readouterr().err


def test_statistics_reports_committed_wal_rows_without_creating_a_copy(
    tmp_path: Path,
) -> None:
    database = tmp_path / "live.sqlite"
    with closing(sqlite3.connect(database)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.executescript("PRAGMA user_version=2;" + _LEGACY)
        writer.execute(
            "INSERT INTO calls VALUES ('later', 'list_tools', NULL, NULL, NULL, NULL)"
        )
        files_before = set(tmp_path.iterdir())
        tool = live_usage.statistics_tool(database)
        report = tool.run()
        assert tool.tid == "measurement.read.statistics"
        assert report["provenance"]["scope"] == "injected"
        assert (report["calls"], report["totals"]["incomplete"]) == (3, 1)
        assert set(tmp_path.iterdir()) == files_before
        writer.commit()
        assert tool.run()["calls"] == report["calls"] + 1


def test_live_v3_uses_adjacent_legacy_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot, legacy = _history_inputs(tmp_path)
    monkeypatch.delenv("UTILITY_MCP_LEGACY_ARCHIVE", raising=False)
    with pytest.raises(
        live_usage.LegacyArchiveRequiredError, match="legacy_archive_required"
    ):
        live_usage.read_live(snapshot)
    current = live_usage.statistics_tool(snapshot).run(current_only=True)

    legacy.rename(tmp_path / "measurement-legacy.sqlite3")
    assert live_usage.statistics_tool(snapshot).run()["calls"] == 126
    report = live_usage.read_live(snapshot)
    report = {
        **live_usage._summary(report),
        "cohorts": {k: live_usage._summary(v) for k, v in report["cohorts"].items()},
    }
    assert (current["calls"], report["calls"]) == (126, 127)
    assert {name: cohort["calls"] for name, cohort in report["cohorts"].items()} == {
        "legacy_v2": 2,
        "native_v3": 125,
    }


def test_live_cli_follows_server_database_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _, database = _history_inputs(tmp_path)
    monkeypatch.setenv("UTILITY_MCP_INSTANCE_MODE", "diagnostic")
    monkeypatch.setenv("UTILITY_MCP_MEASUREMENT_FILE", str(database))
    monkeypatch.setattr(sys, "argv", ["utility-mcp-usage", "--format", "json"])
    live_usage.main()
    report = json.loads(capsys.readouterr().out)
    assert (report["usage"][-1]["calls"], report["provenance"]["scope"]) == (
        2,
        "active_legacy_database",
    )


@pytest.fixture
def analysis_tool(tmp_path):
    db = tmp_path / "stats.db"
    with closing(sqlite3.connect(db)) as con:
        con.executescript("PRAGMA user_version=2;")
        con.executescript(_LEGACY.replace("2026-", "2024-"))
        con.executescript("""
        INSERT INTO calls VALUES
         ('d','exec_tool','new','2024-12-12T01:00:00Z',NULL,1),
         ('e','exec_tool','new','2024-12-13T00:00:00Z',NULL,1),
         ('f','exec_tool','waiting','2024-12-13T02:00:00Z',NULL,1);
        INSERT INTO responses VALUES ('d','success',NULL,2000000,1);
        """)
    return live_usage.statistics_tool(
        db, mode="production", names={"new": "canonical"}
    ).run


def test_rank_and_detail(analysis_tool):
    summary = analysis_tool()
    assert summary["calls"] == 6
    result = analysis_tool(view="tools", limit=1)
    assert result["matched"] == 3 and result["truncated"]
    tool = result["tools"][0]
    assert tool["tid"] == "new" and tool["canonical_tid"] == "canonical"
    assert tool["usage_share"] == 3 / 5
    assert (tool["failure_rate"], tool["incomplete"], tool["latency_samples"]) == (
        0.5,
        1,
        2,
    )
    assert (tool["p50_ms"], tool["p95_ms"], tool["total_duration_ms"]) == (
        0.0001,
        2,
        2.0001,
    )
    detail = analysis_tool(view="detail", tid="new")
    assert detail["tool"] == tool
    assert len(detail["endpoints"]) == 2
    assert (
        detail["errors"]
        == analysis_tool(view="errors")["errors"]
        == [{"code": "invalid_args", "errors": 1}]
    )
    waiting = analysis_tool(view="detail", tid="waiting")["tool"]
    assert waiting["failure_rate"] is None and waiting["p95_ms"] is None
    assert analysis_tool(view="detail", tid="old")["tool"]["p95_ms"] == 0
    assert analysis_tool(view="detail", tid="missing")["tool"] is None
    assert not analysis_tool(view="tools", min_calls=4)["tools"]


def test_utc_analysis(analysis_tool):
    bounds = {"since": "2024-12-12T00:00:00Z", "until": "2024-12-13T00:00:00Z"}
    assert analysis_tool(**bounds)["calls"] == 3
    assert analysis_tool(view="tools", **bounds)["total_calls"] == 3
    days = analysis_tool(view="trend", tid="new")["trend"]
    assert [(d["day"], d["calls"]) for d in days] == [
        ("2024-12-13", 1),
        ("2024-12-12", 2),
    ]
    assert days[1]["failure_rate"] == 0.5


@pytest.mark.parametrize(
    "sort_by", ["calls", "errors", "failure_rate", "p50", "p95", "total_duration"]
)
def test_analytics_sorting(analysis_tool, sort_by):
    rows = analysis_tool(view="tools", sort_by=sort_by)["tools"]
    assert [r["tid"] for r in rows] == ["new", "old", "waiting"]


def test_empty_and_submillisecond_window(analysis_tool):
    before = "2024-12-12T00:00:00Z"
    after = "2024-12-12T00:00:00.000001Z"
    assert analysis_tool(view="tools", since=before, until=after)["total_calls"] == 1
    empty = analysis_tool(view="tools", since=after, until="2024-12-12T00:30:00Z")
    assert empty["total_calls"] == 0 and empty["tools"] == [] and not empty["truncated"]
