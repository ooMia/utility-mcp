# Integration Test Benchmarks

## Current status

- 운영 후보: `-n 2 --dist=loadscope` (PERF-006). 디스크의 `config.toml`에 반영되어 있으나 실행 중 recipe 적용은 미검증.
- PERF-006/008 기반 HEAD: `8be0719b8f9a7e7f0800d0dc0cb7024364577ca0`. 2026-12-05 관측 현재 HEAD는 같지만 src/tests 수정 및 helper 추가가 있어 이전 측정값은 현재 소스의 검증된 기준선이 아니다.
- 다음: 현재 소스와 실제 recipe 확인 후 기준선 재측정. Recovery 순서 독립성, 실패 후 복구, 서버 내부 상태 격리, worker별 lifecycle 및 전체 회귀 검증.

![Fixture scoping: module-scoped shared and mutable sessions, function-scoped state isolation](assets/fixture-scoping.svg)
![Fixture scoping structure changes](assets/fixture-scoping-structure.png)

## Recent results

### PERF-006 — Worker scheduling (2026-12-05 04:57:33–05:01:33 KST)

**변경:** PERF-005의 recovery reuse 후보에서 fixture/제품 코드 변경 없이 worker/scheduler를 비교했다.

**조건:** [TB-002](scripts/TB-002.sh), [원본 로그](logs/PERF-006/TB-002-standalone-20261204T195733Z-j10m9C.log). WSL2 Linux 6.18.58.1, i7-12650H, logical CPUs 10; Python 3.15.2 free-threading, uv 0.13.8, pytest 9.2.0, xdist 3.8.0, anyio 4.16.0, mcp 1.29.0. HEAD와 src/tests, pyproject.toml, uv.lock 및 TB-002 해시의 측정 전후 일치 확인(dirty recovery candidate). 조건별 warm-up 1회, 순환 교차 본 측정 7회, 별도 trace 6회; 전체 62/62 성공(본 측정 49/49).

![PERF-006: 조건별 평균 실행 시간과 관측 범위, 중앙값 및 표본 표준편차](assets/PERF-006.svg)

**판정:** 2/loadscope는 동일 worker load 대비 24.7%, 순차 대비 21.8% 감소했다. 3/loadscope는 한 worker가 유휴 상태였으며 평균이 3.2% 높았다. 두 loadscope 조건의 범위는 겹치므로 보편적 최적성을 주장하지 않는다.

#### Worker assignment trace

| Workers / scheduler | Cases per worker | Shared fixture workers (calendar/stdio/recovery) | Est. connections |
| --- | --- | --- | ---: |
| 2 / load | 26/15 | 2/2/1 | 8 |
| 2 / loadscope | 26/15 | 1/1/1 | 6 |
| 2 / worksteal | 27/14 | 2/2/2 | 9 |
| 3 / load | 17/12/12 | 3/3/3 | 12 |
| 3 / loadscope | 26/15/0 | 1/1/1 | 6 |
| 3 / worksteal | 17/14/10 | 2/2/2 | 9 |

조건별 별도 1회 trace 및 fixture 코드 기준 추정치(PID/실제 lifecycle 계측 아님). loadscope는 모듈별 배정으로 연결 중복을 줄이는 가설을 지지한다. loadfile은 동일 그룹 단위여서 제외, loadgroup은 보류. dirty `tests/integration/test_stdio.py` SHA-256: `564431531b84de3a09d8afad1b937f28c57fb9c611f4777b9d12f9c3c4262fbf`.

### PERF-008 — Mutable fixture promotion (2026-12-05 05:18–05:20 KST)

**변경:** recovery 전용 fixture를 공통 `mutable_registry_path`, `mutable_client`(module), `mutable_registry`(function reset/restore)로 승격. 초기 allowlist는 `enabled_tids`에 위임하고 기존 정상 조회·실행 assertion은 테스트 본문으로 이동해 보존했다. 나머지 session/reload/entrypoint는 유지했다.

**조건:** [원본 로그](logs/PERF-008/perf-008-mutable-fixtures-pilot.log). 변경 전 17개 파일을 index에 보존, 이후 fixture 수정만 unstaged. 동일 MCP integration recipe, 조건별 warm-up 1회 및 본 측정 5회. Startup snapshot(2026-12-04 10:17 UTC)의 실제 argv/worker/scheduler 미확인, 환경 재확인 및 교차 A/B 미실시.

| Variant | Mean (s) | Median (s) | Min–Max (s) | Success |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 3.436 | 3.44 | 3.35–3.53 | 5/5 |
| Candidate | 3.434 | 3.44 | 3.38–3.48 | 5/5 |

**판정:** 관측 가능한 성능 저하 없음(동등성 입증 아님). Warm-up 포함 12/12회 41 passed, 전체 45 passed in 3.37 s, historical_lint/format check exit 0. 2/loadscope 적용 시 성능은 미검증.

## Run benchmarks

저장소 루트에서 실행한다. 스크립트가 측정 조건의 기준이다.

```bash
# 고정 worker 반복 측정 (TB-001 기본: 0/2/3, load)
bash lab/benchmark/test/scripts/TB-001.sh PERF-009 baseline
bash lab/benchmark/test/scripts/TB-001.sh PERF-009 candidate

# worker/scheduler 교차 비교 및 배정 trace
bash lab/benchmark/test/scripts/TB-002.sh PERF-010
```

TB-001 독립 측정은 `standalone` variant를 사용한다. 전후 비교의 source snapshot, 환경, 의존성, test scope 및 명시적 worker/scheduler를 통제한다. 2/loadscope 전후 비교는 해당 설정으로 별도 구성한다.

## Record results

| Asset | Responsibility |
| --- | --- |
| README | 현재 유효한 실험 결과와 후속 판단 |
| [HISTORY.md](HISTORY.md) | 대체되었거나 현재 소스와 관련성이 낮은 실험 이력 |
| [SAMPLES.csv](SAMPLES.csv) | 통계 산출용 개별 측정값(Git 추적) |
| `assets/*.svg` | 코드 구조 또는 CSV 기반 정적 시각화(상대 경로 참조) |
| `logs/PERF-NNN/` | 원본 실행/환경/실패/warm-up/trace 로그(Git ignore) |

- 조건별 n, mean, median, min–max, 성공 횟수(필요 시 sample SD)를 기록한다. Warm-up/trace는 본 측정에서 제외한다. Speedup = before mean / after mean.
- CSV는 측정값당 한 행. experiment_id/batch/variant/workers/scheduler/metric/target으로 조건을 구분하고 run은 조건 내 순번이다. 미확인/해당 없음은 빈 칸, value/unit은 원래 정밀도와 단위(s/ms)를 유지한다. 새 batch를 추가하고 기존 행을 덮어쓰지 않는다.
- 새 결과가 이전 결과를 대체하면 근거와 함께 HISTORY로 이동한다. 성능 그래프는 CSV, 구조도는 현재 소스에서 작성한다. 동일한 통계 표나 설명을 Markdown에 중복 기재하지 않는다.
