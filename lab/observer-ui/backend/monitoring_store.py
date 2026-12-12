"""SQLite state, observations and read-only queries for host telemetry."""

import json
import math
import os
import sqlite3
import time
import zlib
from contextlib import closing, contextmanager
from pathlib import Path

from .availability import classify

INTERVAL = 60
DELAY_AFTER = 180
THRESHOLDS = {"cpu": 85, "memory": 90, "disk": 90}
LABELS = {"cpu": "CPU", "memory": "메모리", "disk": "디스크"}
STATUS_RANK = {"normal": 0, "delayed": 1, "abnormal": 2}
MAX_POINTS = 180
SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (target_id TEXT,status TEXT,reason_code TEXT,checked_at INTEGER,last_success_at INTEGER,latency_ms REAL);
CREATE INDEX IF NOT EXISTS check_age ON checks(checked_at);
CREATE TABLE IF NOT EXISTS latest (target_id TEXT PRIMARY KEY,status TEXT,reason_code TEXT,checked_at INTEGER,last_success_at INTEGER,latency_ms REAL);

CREATE TABLE IF NOT EXISTS registry (device TEXT PRIMARY KEY, identity TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_meta (
    key TEXT PRIMARY KEY, value INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS monitor_observations (
    time INTEGER NOT NULL, device TEXT NOT NULL, resource TEXT NOT NULL, value REAL NOT NULL,
    PRIMARY KEY (time, device, resource)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS monitor_obs_device_time ON monitor_observations (device, time);
CREATE TABLE IF NOT EXISTS monitor_current (
    device TEXT NOT NULL, resource TEXT NOT NULL, value REAL, last_seen INTEGER NOT NULL,
    status TEXT NOT NULL, since INTEGER NOT NULL,
    PRIMARY KEY (device, resource)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time INTEGER NOT NULL, device TEXT NOT NULL, resource TEXT NOT NULL,
    previous TEXT NOT NULL, status TEXT NOT NULL, message TEXT NOT NULL, value REAL, last_seen INTEGER NOT NULL,
    threshold REAL, started INTEGER
);
CREATE INDEX IF NOT EXISTS monitor_events_time ON monitor_events (time DESC, id DESC);
CREATE INDEX IF NOT EXISTS monitor_events_device_time ON monitor_events (device, time DESC, id DESC);
CREATE TABLE IF NOT EXISTS monitor_snapshots (
    device TEXT NOT NULL, minute INTEGER NOT NULL, time INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (device, minute)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS snapshot_age ON monitor_snapshots(time);
"""


def load_meta(conn, key):
    row = conn.execute("SELECT value FROM monitor_meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn, key, value):
    conn.execute(
        "INSERT OR REPLACE INTO monitor_meta (key, value) VALUES (?, ?)", (key, value)
    )


def short_number(value):
    return f"{value:g}"


def metric_reason(resource, state, now):
    if not state or not state["last_seen"]:
        return f"{LABELS[resource]} 성공 관측 없음 · 수집 확인 중"
    value = short_number(state["value"])
    threshold = short_number(THRESHOLDS[resource])
    if state["status"] == "delayed":
        elapsed = max(0, now - state["last_seen"])
        return f"{LABELS[resource]} 마지막 성공 후 {elapsed}초 경과 · 지연 기준 {DELAY_AFTER}초 · 마지막 값 {value}%"
    comparison = ">" if state["status"] == "abnormal" else "≤"
    suffix = "임계값 초과" if state["status"] == "abnormal" else "정상 범위"
    return f"{LABELS[resource]} {value}% {comparison} {threshold}% · {suffix}"


def log_transition(resource, previous, status):
    label = LABELS[resource]
    if status == "abnormal":
        return f"{label} 사용량 임계값 초과"
    if status == "delayed":
        return f"{label} 관측 지연"
    if previous == "delayed":
        return f"{label} 수집 재개"
    return f"{label} 사용량 정상화"


def apply_readings(states, device, now, values, observations, changes):
    for resource, threshold in THRESHOLDS.items():
        key = (device, resource)
        old = states.get(key)
        new_value = values.get(resource) if values is not None else None
        if (
            new_value is not None
            and old
            and old["last_seen"]
            and old["status"] != "delayed"
            and now - old["last_seen"] > DELAY_AFTER
        ):
            # A sampler restart can miss the tick when a reading expired. The
            # stored observation age still bounds the gap; never fill that gap.
            expired_at = old["last_seen"] + DELAY_AFTER + 1
            changes.append(
                (
                    expired_at,
                    device,
                    resource,
                    old["status"],
                    "delayed",
                    log_transition(resource, old["status"], "delayed"),
                    old["value"],
                    old["last_seen"],
                    threshold,
                    old["since"] if old["status"] != "normal" else None,
                )
            )
            old = {**old, "status": "delayed", "since": expired_at}
        if new_value is not None:
            value, seen = new_value, now
            observations.append((now, device, resource, value))
        else:
            value, seen = (old["value"], old["last_seen"]) if old else (None, 0)
        if not seen or now - seen > DELAY_AFTER:
            status = "delayed"
        elif value > threshold:
            status = "abnormal"
        else:
            status = "normal"
        since = now if not old or status != old["status"] else old["since"]
        states[key] = dict(
            device=device,
            resource=resource,
            value=value,
            last_seen=seen,
            status=status,
            since=since,
        )
        if (
            old
            and old["status"] != status
            and (old["last_seen"] or status == "abnormal")
        ):
            previous = old["status"]
            changes.append(
                (
                    now,
                    device,
                    resource,
                    previous,
                    status,
                    log_transition(resource, previous, status),
                    value,
                    seen,
                    threshold,
                    old["since"] if previous != "normal" else None,
                )
            )


def persist(conn, states, observations, changes):
    conn.executemany(
        "INSERT OR IGNORE INTO monitor_observations VALUES (?, ?, ?, ?)", observations
    )
    conn.executemany(
        """INSERT INTO monitor_events
        (time, device, resource, previous, status, message, value, last_seen, threshold, started)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        changes,
    )
    conn.executemany(
        """INSERT OR REPLACE INTO monitor_current
        (device, resource, value, last_seen, status, since)
        VALUES (:device, :resource, :value, :last_seen, :status, :since)""",
        states.values(),
    )


def device_view(states, spec, now):
    device, name, os_name, source = spec
    metrics = {}
    for resource, threshold in THRESHOLDS.items():
        state = states.get((device, resource))
        if state and not 0 <= now - state["last_seen"] <= DELAY_AFTER:
            state = {**state, "status": "delayed"}
        metrics[resource] = {
            "value": state["value"] if state else None,
            "unit": "%",
            "threshold": threshold,
            "lastSeen": state["last_seen"] if state else 0,
            "statusSince": state["since"] if state else 0,
            "status": state["status"] if state else "delayed",
            "reason": metric_reason(resource, state, now),
        }
    worst = max(metrics.values(), key=lambda metric: STATUS_RANK[metric["status"]])
    return {
        "id": device,
        "name": name,
        "os": os_name,
        "source": source,
        "status": worst["status"],
        "reason": worst["reason"],
        "lastSeen": max(metric["lastSeen"] for metric in metrics.values()),
        **{resource: metric["value"] for resource, metric in metrics.items()},
        "metrics": metrics,
    }


def event_view(row, targets):
    device = targets[row["device"]].spec
    return {
        "id": row["id"],
        "time": row["time"],
        "deviceId": device[0],
        "deviceName": device[1],
        "source": device[3],
        "status": row["status"],
        "previousStatus": row["previous"],
        "message": row["message"],
        "resource": row["resource"],
        "value": row["value"],
        "lastSeen": row["last_seen"],
        "threshold": row["threshold"],
        "startedAt": row["started"],
        "recoveredAt": row["time"] if row["status"] == "normal" else None,
    }


def list_events(conn, targets, device=None, limit=50, offset=0):
    ids = [device] if device else list(targets)
    where = "WHERE device IN (" + ",".join("?" for _ in ids) + ")"
    params = ids
    rows = conn.execute(
        f"""SELECT * FROM monitor_events {where}
        ORDER BY time DESC, id DESC LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    )
    return [event_view(row, targets) for row in rows]


def history_window(now, minutes):
    seconds = minutes * 60
    return now - seconds, max(INTERVAL, math.ceil(seconds / MAX_POINTS))


def list_history(conn, now, minutes, targets, device=None):
    start, window = history_window(now, minutes)
    params = [device] if device else list(targets)
    where = "AND device IN (" + ",".join("?" for _ in params) + ")"
    # Give each reporting device equal weight. Stale values and zeros are not substituted.
    rows = conn.execute(
        f"""WITH reporting AS (
        SELECT (time - ? - 1) / ? AS bucket, MAX(time) AS sampled_at, resource, AVG(value) AS mean
        FROM monitor_observations WHERE time > ? AND time <= ? {where}
        GROUP BY bucket, device, resource
    ) SELECT MAX(sampled_at) AS time,
        ROUND(AVG(CASE WHEN resource='cpu' THEN mean END), 1) AS cpu,
        ROUND(AVG(CASE WHEN resource='memory' THEN mean END), 1) AS memory,
        ROUND(AVG(CASE WHEN resource='disk' THEN mean END), 1) AS disk
        FROM reporting GROUP BY bucket ORDER BY time""",
        (start, window, start, now, *params),
    )
    return [dict(row) for row in rows]


def database_files(path):
    for suffix in ("", "-wal", "-shm", "-journal", ".lock"):
        file = Path(str(path) + suffix).resolve()
        yield file
        try:
            stat = file.stat()
        except FileNotFoundError:
            continue
        yield (stat.st_dev, stat.st_ino)


def validate_destination(path, targets):
    sources = [t.address for t in targets.values() if t.kind == "sqlite"]
    sources.extend(
        os.environ[k]
        for k in ("NODEPULSE_MEASUREMENT_DB", "NODEPULSE_LEGACY_ARCHIVE")
        if os.getenv(k)
    )
    destination = set(database_files(path))
    for source in sources:
        if not destination.isdisjoint(
            database_files(Path(source).expanduser().resolve())
        ):
            raise ValueError("observer and measurement databases overlap")


class MonitoringStore:
    def __init__(self, path, targets, clock=time.time):
        self.path = Path(path).expanduser().resolve()
        validate_destination(self.path, targets)
        self.targets = targets
        self.clock = clock

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def transaction(self, mode=""):
        conn = self.connect()
        try:
            conn.execute("PRAGMA busy_timeout=500")
            conn.execute("BEGIN IMMEDIATE" if mode == "write" else "BEGIN")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as initial:
            if (
                initial.execute("PRAGMA page_count").fetchone()[0]
                and initial.execute("PRAGMA application_id").fetchone()[0] != 0x4E504F42
            ):
                raise ValueError("new observer database required")
            initial.execute("PRAGMA application_id=0x4E504F42")
            initial.execute("PRAGMA journal_mode=WAL")
        with self.transaction("write") as conn:
            for sql in SCHEMA.split(";"):
                if sql.strip():
                    conn.execute(sql)
            for t in self.targets.values():
                conn.execute(
                    "INSERT OR IGNORE INTO registry VALUES (?,?)", (t.id, t.identity)
                )
                if (
                    conn.execute(
                        "SELECT identity FROM registry WHERE device=?", (t.id,)
                    ).fetchone()[0]
                    != t.identity
                ):
                    raise ValueError("target ID already assigned")

    @staticmethod
    def get_states(conn):
        return {
            (row["device"], row["resource"]): dict(row)
            for row in conn.execute("SELECT * FROM monitor_current")
        }

    @staticmethod
    def save_snapshot(conn, device, now, processes, logs):
        data = zlib.compress(
            json.dumps(
                {"processes": processes, "logs": logs},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8"),
            3,
        )
        conn.execute(
            "INSERT OR REPLACE INTO monitor_snapshots VALUES (?, ?, ?, ?)",
            (device, now // 60, now, data),
        )

    @staticmethod
    def last_snapshot(conn, device):
        row = conn.execute(
            """SELECT time, data FROM monitor_snapshots WHERE device=?
                              ORDER BY minute DESC LIMIT 1""",
            (device,),
        ).fetchone()
        if not row:
            return {"processes": [], "logs": [], "snapshotTime": 0}
        return {**json.loads(zlib.decompress(row["data"])), "snapshotTime": row["time"]}

    def record(self, row):
        key = row["target_id"]
        now = row["checked_at"]
        with self.transaction("write") as db:
            old = db.execute(
                "SELECT * FROM latest WHERE target_id=?", (key,)
            ).fetchone()
            if old and old["status"] != row["status"]:
                db.execute(
                    """INSERT INTO monitor_events
                    (time,device,resource,previous,status,message,last_seen,started)
                    VALUES (?,?,'availability',?,?,?,?,?)""",
                    (
                        now,
                        key,
                        old["status"],
                        row["status"],
                        row["reason_code"],
                        row["last_success_at"] or old["last_success_at"] or 0,
                        old["checked_at"],
                    ),
                )
            if old and row["last_success_at"] is None:
                row = {**row, "last_success_at": old["last_success_at"]}
            for table in ("checks", "latest"):
                db.execute(
                    f"""INSERT OR REPLACE INTO {table} VALUES
                    (:target_id,:status,:reason_code,:checked_at,:last_success_at,:latency_ms)""",
                    row,
                )
            if "snapshot" in row:
                values, processes, logs = row["snapshot"]
                states = self.get_states(db)
                observations, events = [], []
                apply_readings(states, key, now, values, observations, events)
                persist(db, states, observations, events)
                self.save_snapshot(db, key, now, processes, logs)
            set_meta(db, "updated", now)

    def prune(self):
        now = int(self.clock())
        # Release the write lock between batches even after a long outage.
        while self._prune_batch(now):
            time.sleep(0.01)

    def _prune_batch(self, now):
        more = False
        with self.transaction("write") as db:
            for table, keys, col, days in [
                ("checks", "rowid", "checked_at", 7),
                ("monitor_snapshots", "device,minute", "time", 7),
                ("monitor_observations", "time,device,resource", "time", 7),
                ("monitor_events", "id", "time", 30),
            ]:
                deleted = db.execute(
                    f"""DELETE FROM {table} WHERE ({keys}) IN
                        (SELECT {keys} FROM {table} WHERE {col} < ? LIMIT 256)""",
                    (now - days * 86400,),
                )
                more |= deleted.rowcount == 256
        return more

    def view(self, conn, states, t, now):
        row = conn.execute("SELECT * FROM latest WHERE target_id=?", (t.id,)).fetchone()
        current = classify(
            dict(row) if row else None, now, 180 if t.kind == "local" else 45
        )
        device = device_view(states, t.spec, now)
        return {
            **device,
            **current,
            "target_id": t.id,
            "reason": current["reason_code"],
            "lastSeen": current["last_success_at"],
        }

    def overview(self):
        with self.transaction() as conn:
            now = int(self.clock())
            states = self.get_states(conn)
            return {
                "devices": [
                    self.view(conn, states, t, now) for t in self.targets.values()
                ],
                "history": list_history(conn, now, 60, self.targets)
                if self.targets
                else [],
                "events": list_events(conn, self.targets, limit=20),
                "updated": load_meta(conn, "updated"),
                "interval": INTERVAL,
            }

    def device(self, device, minutes):
        with self.transaction() as conn:
            now = int(self.clock())
            return {
                "device": self.view(
                    conn, self.get_states(conn), self.targets[device], now
                ),
                "history": list_history(conn, now, minutes, self.targets, device),
                "events": list_events(conn, self.targets, device),
                **self.last_snapshot(conn, device),
                "performance": None,
            }

    def history(self, minutes, device):
        with self.transaction() as conn:
            return (
                list_history(conn, int(self.clock()), minutes, self.targets, device)
                if self.targets
                else []
            )

    def events(self, device, limit, offset):
        with self.transaction() as conn:
            return list_events(conn, self.targets, device, limit, offset)
