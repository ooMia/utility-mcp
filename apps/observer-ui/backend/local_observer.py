"""Host telemetry using read-only counters, with deliberately restricted metadata."""
import os
import time
from collections import deque

# Never read process arguments, environments, working directories or open files.
# Unknown comm names can be user-supplied text, so expose only known safe names.
SAFE_PROCESS_NAMES = frozenset('''
    bash sh dash zsh fish tini dumb-init systemd init kthreadd kworker ksoftirqd
    rcu_preempt migration watchdog kswapd jbd2 kcompactd dockerd containerd
    containerd-shim node npm python python3 python3.10 python3.11 python3.12
    python3.13 uvicorn gunicorn nginx apache2 postgres redis-server sshd ssh
    dbus-daemon journald systemd-journal cron crond rsyslogd git code sleep
    supervisord caddy timeout ps redis go java php-fpm mysqld
'''.split())
def read_text(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read()
    except OSError:
        return ''
def percent(value):
    return round(max(0, min(100, value)), 1)
def cpu_counters():
    try:
        with open('/proc/stat', encoding='ascii') as handle:
            fields = handle.readline().split()
        if not fields or fields[0] != 'cpu':
            return None
        # Guest time is already part of user/nice time.
        values = [int(field) for field in fields[1:9]]
        return sum(values), sum(values[3:5])
    except (OSError, ValueError):
        return None
def memory_counters():
    values = {}
    for line in read_text('/proc/meminfo').splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[1].isdigit():
            values[fields[0].rstrip(':')] = int(fields[1]) * 1024
    total = values.get('MemTotal', 0)
    available = values.get('MemAvailable')
    if available is None and 'MemFree' in values:
        available = sum(values.get(key, 0) for key in ('MemFree', 'Buffers', 'Cached'))
    return total, available
def disk_usage():
    try:
        volume = os.statvfs('/')
        used = volume.f_blocks - volume.f_bfree
        total = used + volume.f_bavail  # same denominator as df for ordinary users
        return percent(used * 100 / total) if total > 0 else None
    except (AttributeError, OSError):
        return None
def approved_name(raw):
    if raw in SAFE_PROCESS_NAMES:
        return raw
    for label in ('kworker', 'ksoftirqd', 'migration', 'watchdog', 'kswapd', 'jbd2', 'kcompactd'):
        if raw.startswith(label + '/'):
            return label
    return '기타 프로세스'
class LocalCollector:
    def __init__(self):
        self.last_cpu = cpu_counters()
        self.pid_times = {}
        self.last_process_time = None
        self.page_size = os.sysconf('SC_PAGE_SIZE')
        self.clock_ticks = os.sysconf('SC_CLK_TCK')
        self.cpu_count = os.cpu_count() or 1
        self.boot_time = self.get_boot_time()
    @staticmethod
    def get_boot_time():
        for line in read_text('/proc/stat').splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[0] == 'btime' and fields[1].isdigit():
                return int(fields[1])
        return None
    def get_processes(self, total_memory):
        moment = time.monotonic()
        elapsed = moment - self.last_process_time if self.last_process_time is not None else 0
        processes = []
        counts = {}
        try:
            with os.scandir('/proc') as entries:
                # Bound work on hosts with unusually large process counts.
                pids = sorted(int(entry.name) for entry in entries if entry.name.isascii() and entry.name.isdecimal())[:4096]
        except OSError:
            return []
        for pid in pids:
            raw = read_text(f'/proc/{pid}/stat')
            opening = raw.find('(')
            closing = raw.rfind(')')
            if opening < 0 or closing <= opening:
                continue
            fields = raw[closing + 1:].split()  # fields start at Linux stat field 3
            try:
                ticks = int(fields[11]) + int(fields[12])
                start = int(fields[19])
                rss = int(fields[21]) * self.page_size
            except (IndexError, ValueError):
                continue
            counts[(pid, start)] = ticks
            previous = self.pid_times.get((pid, start))
            cpu = None
            if elapsed > 0 and previous is not None and ticks >= previous:
                cpu = percent((ticks - previous) * 100 / (elapsed * self.clock_ticks * self.cpu_count))
            processes.append({
                'pid': pid, 'name': approved_name(raw[opening + 1:closing]), 'cpu': cpu,
                'memory': percent(100 * rss / total_memory) if total_memory > 0 and rss >= 0 else None,
            })
        self.pid_times = counts
        self.last_process_time = moment
        processes.sort(key=lambda row: (-(row['cpu'] or 0), -(row['memory'] or 0), row['pid']))
        return processes[:50]
    def get_logs(self, now):
        """Return counts by severity, not host log text or identifiers."""
        if self.boot_time is None:
            return []
        rows = []
        names = {'0': '긴급', '1': '경보', '2': '심각', '3': '오류',
                 '4': '경고', '5': '알림', '6': '정보', '7': '디버그'}
        counts = {}
        try:
            # Never read a console or execute dmesg/journalctl. The finite, nonblocking
            # read also works in containers where the kernel ring is not accessible.
            descriptor = os.open('/dev/kmsg', os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            return []
        try:
            raw_records = deque(maxlen=120)
            for _ in range(1024):
                try:
                    record = os.read(descriptor, 8192)
                except OSError:
                    break
                if not record:
                    break
                raw_records.append(record.split(b';', 1)[0])
            for header in raw_records:
                fields = header.split(b',')
                try:
                    level = str(int(fields[0]) & 7)
                    timestamp = self.boot_time + int(fields[2]) // 1_000_000
                    if not 0 <= now - timestamp <= 86400:
                        continue
                except (ValueError, IndexError):
                    continue
                minute = timestamp // 60 * 60
                counts[(minute, level)] = counts.get((minute, level), 0) + 1
        finally:
            os.close(descriptor)
        for (timestamp, level), count in sorted(counts.items(), reverse=True)[:24]:
            rows.append({'time': timestamp, 'level': 'error' if int(level) <= 3 else 'warn' if level == '4' else 'info',
                         'message': f'커널 기록 · {names[level]} {count}건'})
        return rows
    def collect(self, now):
        current = cpu_counters()
        # At startup both reads can fall within one kernel accounting tick.
        if current is not None and current == self.last_cpu:
            time.sleep(0.1)
            current = cpu_counters()
        cpu = None
        if current and self.last_cpu:
            elapsed = current[0] - self.last_cpu[0]
            idle = current[1] - self.last_cpu[1]
            if elapsed > 0 and 0 <= idle <= elapsed:
                cpu = percent(100 * (elapsed - idle) / elapsed)
        if current:
            self.last_cpu = current
        total, available = memory_counters()
        memory = percent(100 * (total - available) / total) if total > 0 and available is not None else None
        return {'cpu': cpu, 'memory': memory, 'disk': disk_usage()}, self.get_processes(total), self.get_logs(now)
