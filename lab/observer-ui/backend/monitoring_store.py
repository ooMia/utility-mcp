"""SQLite state, observations and read-only queries for host telemetry."""
from contextlib import contextmanager
import json
import math
import time
import zlib
if __package__:
    from .simulated_observer import (
        DEVICES, DEVICE_BY_ID, PERFORMANCE_DEVICES, simulated_logs, simulated_performance,
        simulated_processes, simulated_usage,
    )
else:
    from simulated_observer import (
        DEVICES, DEVICE_BY_ID, PERFORMANCE_DEVICES, simulated_logs, simulated_performance,
        simulated_processes, simulated_usage,
    )
INTERVAL = 5
DELAY_AFTER = 15
THRESHOLDS = {'cpu': 85, 'memory': 90, 'disk': 90}
LABELS = {'cpu': 'CPU', 'memory': '메모리', 'disk': '디스크'}
STATUS_RANK = {'normal': 0, 'delayed': 1, 'abnormal': 2}
MAX_POINTS = 180
SCHEMA = '''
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
    threshold REAL NOT NULL, started INTEGER
);
CREATE INDEX IF NOT EXISTS monitor_events_time ON monitor_events (time DESC, id DESC);
CREATE INDEX IF NOT EXISTS monitor_events_device_time ON monitor_events (device, time DESC, id DESC);
CREATE TABLE IF NOT EXISTS monitor_snapshots (
    device TEXT NOT NULL, minute INTEGER NOT NULL, time INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (device, minute)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_performance (
    device TEXT NOT NULL, time INTEGER NOT NULL, calls INTEGER NOT NULL, errors INTEGER NOT NULL, duration REAL NOT NULL,
    PRIMARY KEY (device, time)
) WITHOUT ROWID;
'''
def load_meta(conn, key):
    row = conn.execute('SELECT value FROM monitor_meta WHERE key=?', (key,)).fetchone()
    return row['value'] if row else None
def set_meta(conn, key, value):
    conn.execute('INSERT OR REPLACE INTO monitor_meta (key, value) VALUES (?, ?)', (key, value))
def short_number(value):
    return f'{value:g}'
def metric_reason(resource, state, now):
    if not state or not state['last_seen']:
        return f'{LABELS[resource]} 성공 관측 없음 · 수집 확인 중'
    value = short_number(state['value'])
    threshold = short_number(THRESHOLDS[resource])
    if state['status'] == 'delayed':
        elapsed = max(0, now - state['last_seen'])
        return f'{LABELS[resource]} 마지막 성공 후 {elapsed}초 경과 · 지연 기준 {DELAY_AFTER}초 · 마지막 값 {value}%'
    comparison = '>' if state['status'] == 'abnormal' else '≤'
    suffix = '임계값 초과' if state['status'] == 'abnormal' else '정상 범위'
    return f'{LABELS[resource]} {value}% {comparison} {threshold}% · {suffix}'
def log_transition(resource, previous, status):
    label = LABELS[resource]
    if status == 'abnormal':
        return f'{label} 사용량 임계값 초과'
    if status == 'delayed':
        return f'{label} 관측 지연'
    if previous == 'delayed':
        return f'{label} 수집 재개'
    return f'{label} 사용량 정상화'
def apply_readings(states, device, now, values, observations, changes):
    for resource, threshold in THRESHOLDS.items():
        key = (device, resource)
        old = states.get(key)
        new_value = values.get(resource) if values is not None else None
        if (new_value is not None and old and old['last_seen'] and old['status'] != 'delayed'
                and now - old['last_seen'] > DELAY_AFTER):
            # A sampler restart can miss the tick when a reading expired. The
            # stored observation age still bounds the gap; never fill that gap.
            expired_at = old['last_seen'] + DELAY_AFTER + 1
            changes.append((expired_at, device, resource, old['status'], 'delayed',
                            log_transition(resource, old['status'], 'delayed'), old['value'],
                            old['last_seen'], threshold, old['since'] if old['status'] != 'normal' else None))
            old = {**old, 'status': 'delayed', 'since': expired_at}
        if new_value is not None:
            value, seen = new_value, now
            observations.append((now, device, resource, value))
        else:
            value, seen = (old['value'], old['last_seen']) if old else (None, 0)
        if not seen or now - seen > DELAY_AFTER:
            status = 'delayed'
        elif value > threshold:
            status = 'abnormal'
        else:
            status = 'normal'
        since = now if not old or status != old['status'] else old['since']
        states[key] = dict(device=device, resource=resource, value=value, last_seen=seen, status=status, since=since)
        if old and old['status'] != status and (old['last_seen'] or status == 'abnormal'):
            previous = old['status']
            changes.append((now, device, resource, previous, status, log_transition(resource, previous, status),
                            value, seen, threshold, old['since'] if previous != 'normal' else None))
def persist(conn, states, observations, changes, performances):
    conn.executemany('INSERT OR IGNORE INTO monitor_observations VALUES (?, ?, ?, ?)', observations)
    conn.executemany('''INSERT INTO monitor_events
        (time, device, resource, previous, status, message, value, last_seen, threshold, started)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', changes)
    conn.executemany('INSERT OR IGNORE INTO monitor_performance VALUES (?, ?, ?, ?, ?)', performances)
    conn.executemany('''INSERT OR REPLACE INTO monitor_current
        (device, resource, value, last_seen, status, since)
        VALUES (:device, :resource, :value, :last_seen, :status, :since)''', states.values())
def device_view(states, spec, now):
    device, name, os_name, source = spec
    metrics = {}
    for resource, threshold in THRESHOLDS.items():
        state = states.get((device, resource))
        metrics[resource] = {
            'value': state['value'] if state else None, 'unit': '%', 'threshold': threshold,
            'lastSeen': state['last_seen'] if state else 0, 'statusSince': state['since'] if state else 0,
            'status': state['status'] if state else 'delayed', 'reason': metric_reason(resource, state, now),
        }
    worst = max(metrics.values(), key=lambda metric: STATUS_RANK[metric['status']])
    return {'id': device, 'name': name, 'os': os_name, 'source': source,
            'status': worst['status'], 'reason': worst['reason'],
            'lastSeen': max(metric['lastSeen'] for metric in metrics.values()),
            **{resource: metric['value'] for resource, metric in metrics.items()},
            'metrics': metrics}
def event_view(row):
    device = DEVICE_BY_ID[row['device']]
    return {'id': row['id'], 'time': row['time'], 'deviceId': device[0], 'deviceName': device[1], 'source': device[3],
            'status': row['status'], 'previousStatus': row['previous'], 'message': row['message'],
            'resource': row['resource'], 'value': row['value'], 'lastSeen': row['last_seen'],
            'threshold': row['threshold'], 'startedAt': row['started'],
            'recoveredAt': row['time'] if row['status'] == 'normal' else None}
def list_events(conn, device=None, limit=50, offset=0):
    where, params = ('WHERE device=?', (device,)) if device else ('', ())
    rows = conn.execute(f'''SELECT * FROM monitor_events {where}
        ORDER BY time DESC, id DESC LIMIT ? OFFSET ?''', (*params, limit, offset))
    return [event_view(row) for row in rows]
def history_window(now, minutes):
    seconds = minutes * 60
    return now - seconds, max(INTERVAL, math.ceil(seconds / MAX_POINTS))
def list_history(conn, now, minutes, device=None):
    start, window = history_window(now, minutes)
    where, params = ('AND device=?', (device,)) if device else ('', ())
    # Give each reporting device equal weight. Stale values and zeros are not substituted.
    rows = conn.execute(f'''WITH reporting AS (
        SELECT (time - ? - 1) / ? AS bucket, MAX(time) AS sampled_at, resource, AVG(value) AS mean
        FROM monitor_observations WHERE time > ? AND time <= ? {where}
        GROUP BY bucket, device, resource
    ) SELECT MAX(sampled_at) AS time,
        ROUND(AVG(CASE WHEN resource='cpu' THEN mean END), 1) AS cpu,
        ROUND(AVG(CASE WHEN resource='memory' THEN mean END), 1) AS memory,
        ROUND(AVG(CASE WHEN resource='disk' THEN mean END), 1) AS disk
        FROM reporting GROUP BY bucket ORDER BY time''', (start, window, start, now, *params))
    return [dict(row) for row in rows]
def list_performance(conn, device, now, minutes):
    if device not in PERFORMANCE_DEVICES:
        return None
    start, window = history_window(now, minutes)
    rows = conn.execute('''SELECT MAX(time) AS time, SUM(calls) AS calls, SUM(errors) AS errors,
        ROUND(SUM(duration * calls) / SUM(calls), 1) AS duration
        FROM monitor_performance WHERE device=? AND time > ? AND time <= ?
        GROUP BY (time - ? - 1) / ? ORDER BY time''', (device, start, now, start, window))
    history = [dict(row) for row in rows]
    totals = conn.execute('''SELECT SUM(calls) AS calls, SUM(errors) AS errors,
        ROUND(SUM(duration * calls) / SUM(calls), 1) AS duration
        FROM monitor_performance WHERE device=? AND time > ? AND time <= ?''', (device, start, now)).fetchone()
    calls = totals['calls']
    if not calls:
        return None
    errors = totals['errors']
    return {'history': history, 'calls': calls, 'errors': errors,
            'duration': totals['duration'], 'errorRate': round(100 * errors / calls, 2)}
class MonitoringStore:
    def __init__(self, connect):
        self.connect = connect
    @contextmanager
    def transaction(self, mode=''):
        conn = self.connect()
        try:
            conn.execute('PRAGMA busy_timeout=5000')
            conn.execute('BEGIN IMMEDIATE' if mode == 'write' else 'BEGIN')
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
    def initialize(self, now):
        conn = self.connect()
        try:
            conn.execute('PRAGMA busy_timeout=5000')
            conn.execute('PRAGMA journal_mode=WAL')
            conn.executescript(SCHEMA)
        finally:
            conn.close()
        with self.transaction('write') as conn:
            if load_meta(conn, 'simulated_anchor') is not None:
                return
            start = now - 24 * 60 * 60
            states = {}
            observations, changes, performances = [], [], []
            for tick in range(start, now, INTERVAL):
                for device, _, _, source in DEVICES:
                    if source != 'simulated':
                        continue
                    values = simulated_usage(device, tick, now)
                    apply_readings(states, device, tick, values, observations, changes)
                    if values is not None and device in PERFORMANCE_DEVICES:
                        performances.append((device, tick, *simulated_performance(device, values, tick)))
                if len(observations) >= 8000:
                    persist(conn, states, observations, changes, performances)
                    observations, changes, performances = [], [], []
            persist(conn, states, observations, changes, performances)
            # Edge can be delayed at startup; retain its last genuine simulated snapshot.
            for device, _, _, source in DEVICES:
                if source != 'simulated':
                    continue
                snapshot_time = states[(device, 'cpu')]['last_seen']
                if snapshot_time:
                    values = {resource: states[(device, resource)]['value'] for resource in THRESHOLDS}
                    events = [event for event in list_events(conn, device, 20) if event['time'] <= snapshot_time]
                    self.save_snapshot(conn, device, snapshot_time, simulated_processes(device, values, snapshot_time),
                                       simulated_logs(device, events, snapshot_time))
            set_meta(conn, 'simulated_anchor', now)
            set_meta(conn, 'updated', now - INTERVAL)
    @staticmethod
    def get_states(conn):
        return {(row['device'], row['resource']): dict(row)
                for row in conn.execute('SELECT * FROM monitor_current')}
    @staticmethod
    def save_snapshot(conn, device, now, processes, logs):
        data = zlib.compress(json.dumps({'processes': processes, 'logs': logs}, ensure_ascii=False,
                                        separators=(',', ':')).encode('utf-8'), 3)
        conn.execute('INSERT OR REPLACE INTO monitor_snapshots VALUES (?, ?, ?, ?)', (device, now // 60, now, data))
    @staticmethod
    def last_snapshot(conn, device):
        row = conn.execute('''SELECT time, data FROM monitor_snapshots WHERE device=?
                              ORDER BY minute DESC LIMIT 1''', (device,)).fetchone()
        if not row:
            return {'processes': [], 'logs': [], 'snapshotTime': 0}
        return {**json.loads(zlib.decompress(row['data'])), 'snapshotTime': row['time']}
    def record_cycle(self, now, local):
        local_values, local_processes, local_logs = local
        with self.transaction('write') as conn:
            updated = load_meta(conn, 'updated')
            if updated is not None and now - updated < INTERVAL:
                return
            anchor = load_meta(conn, 'simulated_anchor')
            states = self.get_states(conn)
            observations, changes, performances = [], [], []
            successful_simulated = {}
            for device, _, _, source in DEVICES:
                values = local_values if source == 'local' else simulated_usage(device, now, anchor)
                apply_readings(states, device, now, values, observations, changes)
                if source == 'simulated' and values is not None:
                    successful_simulated[device] = values
                    if device in PERFORMANCE_DEVICES:
                        performances.append((device, now, *simulated_performance(device, values, now)))
            persist(conn, states, observations, changes, performances)
            if local_processes or local_logs or any(value is not None for value in local_values.values()):
                self.save_snapshot(conn, 'local-server', now, local_processes, local_logs)
            for device, values in successful_simulated.items():
                events = list_events(conn, device, 12)
                self.save_snapshot(conn, device, now, simulated_processes(device, values, now),
                                   simulated_logs(device, events, now))
            set_meta(conn, 'updated', now)
    @staticmethod
    def current_clock(conn):
        return load_meta(conn, 'updated') or int(time.time())
    def overview(self):
        with self.transaction() as conn:
            now = self.current_clock(conn)
            states = self.get_states(conn)
            return {'devices': [device_view(states, spec, now) for spec in DEVICES],
                    'history': list_history(conn, now, 60), 'events': list_events(conn, limit=20),
                    'updated': now, 'interval': INTERVAL}
    def device(self, device, minutes):
        with self.transaction() as conn:
            now = self.current_clock(conn)
            return {'device': device_view(self.get_states(conn), DEVICE_BY_ID[device], now),
                    'history': list_history(conn, now, minutes, device), 'events': list_events(conn, device, 50),
                    **self.last_snapshot(conn, device), 'performance': list_performance(conn, device, now, minutes)}
    def history(self, minutes, device):
        with self.transaction() as conn:
            return list_history(conn, self.current_clock(conn), minutes, device)
    def events(self, device, limit, offset):
        with self.transaction() as conn:
            return list_events(conn, device, limit, offset)
