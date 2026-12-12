"""Deterministic, explicitly simulated telemetry for non-local environments."""
import math
import random
DEVICES = (
    ('local-server', 'Local-Server', 'Linux', 'local'),
    ('win-desktop', 'Windows-PC', 'Windows', 'simulated'),
    ('wsl-ubuntu', 'WSL-Ubuntu', 'WSL', 'simulated'),
    ('macbook-pro', 'MacBook-Pro', 'macOS', 'simulated'),
    ('win-build', 'Build-Server', 'Windows', 'simulated'),
    ('linux-edge', 'Edge-Node', 'Linux', 'simulated'),
)
DEVICE_BY_ID = {device[0]: device for device in DEVICES}
PERFORMANCE_DEVICES = frozenset(('wsl-ubuntu', 'win-build', 'linux-edge'))
PROFILE = {
    'win-desktop': (32, 56, 38),
    'wsl-ubuntu': (29, 52, 34),
    'macbook-pro': (24, 49, 31),
    'win-build': (37, 63, 40),
    'linux-edge': (34, 59, 35),
}
PROCESSES = {
    'win-desktop': ('explorer.exe', 'MsMpEng.exe', 'RuntimeBroker.exe', 'svchost.exe', 'System'),
    'wsl-ubuntu': ('node', 'systemd', 'postgres', 'sshd', 'python3'),
    'macbook-pro': ('WindowServer', 'kernel_task', 'launchd', 'mds', 'Finder'),
    'win-build': ('msbuild.exe', 'dotnet.exe', 'runner.exe', 'svchost.exe', 'System'),
    'linux-edge': ('nginx', 'systemd', 'redis-server', 'containerd', 'sshd'),
}
def simulated_usage(device_id, now, anchor):
    age = now - anchor
    rng = random.Random(f'{device_id}:{now // 5}:usage')
    if device_id == 'linux-edge' and (age + 180) % 1980 < 1320:
        return None
    cpu, memory, disk = PROFILE[device_id]
    bias = len(device_id) * 0.27
    cpu += 5.8 * math.sin(age / 57 + bias) + 4.1 * math.sin(age / 19) + rng.uniform(-6, 7)
    memory += 2.4 * math.sin(age / 91 - bias) + rng.uniform(-2.7, 3.1)
    disk += 1.1 * math.sin(age / 157 + bias) + rng.uniform(-1.4, 1.8)
    if device_id == 'win-build' and (age + 300) % 2640 < 2130:
        cpu = 91.8 + 2.4 * math.sin(age / 16) + rng.uniform(-2, 2)
    if device_id == 'win-desktop' and 360 <= (age + 1200) % 18120 < 480:
        memory = 91.6 + rng.uniform(0, 3.5)
    if device_id == 'wsl-ubuntu' and 720 <= (age + 1310) % 16380 < 795:
        cpu = 86 + rng.uniform(0, 5)
    if device_id == 'macbook-pro' and 408 <= (age + 1050) % 19200 < 480:
        disk = 90.8 + rng.uniform(0, 3)
    if device_id == 'linux-edge' and 1650 <= (age + 180) % 15840 < 1740:
        disk = 92.1 + rng.uniform(-1, 3)
    return dict(cpu=round(cpu, 1), memory=round(memory, 1), disk=round(disk, 1))
def simulated_processes(device_id, values, now):
    rng = random.Random(f'{device_id}:{now // 5}:procs')
    return [
        {'pid': 132 + index * 731 + len(device_id) * 13, 'name': name,
         'cpu': round(values['cpu'] * (0.68 if index == 0 else 0.19 / index) * rng.uniform(0.83, 1.05), 1),
         'memory': round(values['memory'] * (0.32 if index == 0 else 0.28 / index) * rng.uniform(0.83, 1.05), 1)}
        for index, name in enumerate(PROCESSES[device_id])
    ]
def simulated_logs(device_id, events, now):
    start = now // 60 * 60
    cyclic = {
        'win-desktop': ('시스템 상태 점검 완료', '백그라운드 서비스 상태 확인', '작업 스케줄러 점검 완료'),
        'wsl-ubuntu': ('서비스 응답 점검 완료', '런타임 작업 상태 확인', '정기 관측 샘플 저장'),
        'macbook-pro': ('정기 장비 상태 점검 완료', '시스템 서비스 상태 확인', '저장소 상태 확인'),
        'win-build': ('빌드 작업 대기열 확인', '빌드 러너 상태 점검 완료', '작업 실행 시간 집계'),
        'linux-edge': ('엣지 서비스 응답 확인', '관측 에이전트 샘플 저장', '캐시 응답 점검 완료'),
    }
    logs = [{'time': start - index * 120, 'level': 'info', 'message': message}
            for index, message in enumerate(cyclic[device_id])]
    for item in events[:12]:
        logs.append({'time': item['time'], 'level': {'abnormal': 'error', 'delayed': 'warn', 'normal': 'info'}[item['status']],
                     'message': item['message']})
    return sorted(logs, key=lambda row: row['time'], reverse=True)
def simulated_performance(device_id, values, now):
    rng = random.Random(f'{device_id}:{now // 5}:performance')
    load = values['cpu'] > 85 or values['memory'] > 90 or values['disk'] > 90
    calls = rng.randint(34, 82) if device_id == 'win-build' else rng.randint(90, 173)
    errors = rng.randint(4, 10) if load else rng.choices((0, 1, 2), (60, 34, 6))[0]
    duration = round(rng.uniform(171, 320) if load else rng.uniform(55, 114), 1)
    return calls, errors, duration
