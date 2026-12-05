# Integration Test Benchmarks

## Current status

- 기준 코드 커밋 `27cf6892360f9db35bd8ae8cdc863ce9f906f934`: pytest 선언 `>=9.1.1,<9.2`, lock **9.1.1**. 아래 native WSL batch의 runtime은 xdist 3.8.0, AnyIO 4.16.0, mcp 2.3.0, pluggy 1.7.0이다. 당시 lock metadata `~=9.1.1,<10`은 현재 선언과 허용 범위가 같지만, 현재 `pyproject.toml` 및 `uv.lock`의 해시는 당시 기록과 다르다. Collection hook 해시는 동일하다.
- 기준선 커밋 직전 현재 코드/의존성으로 MCP `lint`, `format_check`, `historical_tests` 실행: 모두 exit 0, 전체 81 passed in 9.77 s. 이는 기능 회귀 검사이며 4/loadgroup 성능 batch에 포함하지 않는다.
- 기존 사용자 보고 PERF-011의 4/loadgroup 7회 평균 **4.937 s**, sample SD 0.01976047 s, CV 0.400241%. 이는 pytest 9.1.1 임시 override batch이며 아래 별도 lock 검증 batch와 합산하지 않는다. 41개 integration 전용 이력과도 직접 비교하지 않는다.
- 디스크 `config.toml` integration recipe는 `-n 2 --dist=loadscope -m 'integration and not packaging'`, unit은 `-n 0 -m unit`이다. 최신 4/loadgroup 전체 81개 benchmark와 조건이 다르다. MCP의 등록 작업 목록은 확인했지만 startup 실제 argv는 공개되지 않으므로 디스크 설정과 실행 중 서버 snapshot의 동일성을 단정하지 않는다.
- PERF-009 호환성 실패 및 대체된 PERF-010 module-group 비교는 [HISTORY.md](HISTORY.md)에 보존한다. 복합 공유 fixture 의존성의 group 병합, 순서 독립성 및 의도적 실패 뒤 복구 실증은 후속 검증 대상이다.

![Current fixture scope: 51 integration and 30 unit tests](assets/fixture-scoping.svg)

## Recent results

### PERF-011 — Fixture-level group scheduling / worker scaling (2026-12-05 KST)

**변경:** Group Identity를 module path에서 module path × shared fixture name으로 세분화했다. `shared_client`와 `mutable_client`를 분리하여 Stdio 내부의 두 독립 세션 그룹이 별도 worker에서 실행될 수 있도록 했다. 기존 module/function scope, fixture lifecycle, DB/registry 격리 및 assertion 유지. 3개 공유 그룹 → 4개 공유 그룹(42 cases), 독립 39 cases 유지. 현재 두 공유 client를 동시에 요구하는 테스트는 없으며, 향후 복합 의존성에는 별도 그룹 병합 검토가 필요하다.

**조건:** PERF-010과 같은 보고된 runtime 및 임시 pytest override. Target `tests`, `loadgroup`. 기록 시점 후보 conftest SHA-256 `95bc6893ad981f5c04304e7626a79d7c86b49b5d9f28bf504c345e41fdd9d5fc`. 측정 전후 전체 source/environment 동일성은 미확인. 정확한 측정 시각 및 CPU/uv/mcp 상세 버전 미기록. Sweep: 2→3→4→5→6, 각 1회 성공; 최저 4 workers 4.87 s, 3~5를 반복 비교 대상으로 선정. Repeat: 조건별 warm-up 1회(3/3 성공), 3/4/5 순환 순서의 본 측정 7회씩(21/21 성공). 전체 각 실행 81 passed; warm-up/trace는 통계에서 제외.

![PERF-011: fixture-level loadgroup의 worker별 평균 및 관측 범위](assets/PERF-011.svg)

| Workers | n | Mean (s) | Median (s) | Sample SD (s) | CV | Min–Max (s) | Success |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 7 | 5.626 | 5.63 | 0.036 | 0.64% | 5.57–5.68 | 7/7 |
| **4** | **7** | **4.937** | **4.93** | **0.020** | **0.40%** | **4.92–4.97** | **7/7** |
| 5 | 7 | 5.160 | 5.12 | 0.128 | 2.48% | 5.05–5.40 | 7/7 |

#### Worker assignment trace (3 workers)

사용자 보고 3-worker trace: Calendar/shared_client 24 cases → gw0; Stdio/shared_client 8 → gw1; Stdio/mutable_client 6 → gw2; Exception/shared_client 4 → gw1. 독립 Measurement 6 cases는 gw0/gw2, entrypoint/reload 3 cases는 gw1, unit 30 cases는 여러 worker에 분산되었다.

별도 verbose trace 1회(81 passed in 6.06 s; 본 측정 제외) 기준. 모든 공유 그룹 내부 affinity가 유지되고 Stdio의 두 그룹이 별도 worker에서 실행되었다. 연결 14회(4 shared + 7 Measurement + 2 entrypoint + 1 reload)는 소스 기준 예상치이며 실제 subprocess/PID 계측값이 아니다. 당시 batch의 4-worker trace와 실제 connection 수는 미계측. 현재 lock의 별도 affinity 검증은 아래 기록한다.

**판정:** 4 workers에서 3 workers 대비 평균 12.24%, 5 workers 대비 4.32% 감소. 4-worker 최댓값이 다른 두 조건의 최솟값보다 작다. 이번 환경/시험 구성에서 4 workers를 성능 기준선으로 선정한다. 5~6 workers에서 추가 이익은 관측되지 않았으나 원인(프로세스 비용, 리소스 경합 등)은 미계측. 반복 측정 7회 내 성능 관측이며 보편적 최적성을 주장하지 않는다.

PERF-010 module-group 3-worker 평균 대비 fixture-group 3-worker 평균 10.72% 감소, PERF-010 loadscope 3-worker 평균 대비 최종 4-worker 평균 30.14% 감소(1.431×). 실험 간 비교는 순차 batch와 source snapshot 차이 때문에 참고용이며 독립 변인의 인과 효과로 단정하지 않는다. pytest 9.2.0에서 그룹화 실패한 PERF-009는 정상 조건 비교에서 제외한다.

Raw samples: [SAMPLES.csv](SAMPLES.csv) (`PERF-011 / worker-sweep`, `worker-repeat`). PERF-009/010/011 전체 테스트 실험의 출처는 사용자 제공 터미널 출력이다. 해당 원본/trace 파일은 저장소에서 찾지 못했다. CSV에서 복원한 `logs/PERF-NNN/normalized-from-csv.log`는 정규화 파생 기록이며 원본 터미널 출력이 아니다. Warm-up/trace 원문을 창작하지 않았다.

### Current-lock verification — locked-verification-20261205T142055Z

2026-12-05 KST의 native WSL 실행. 기존 사용자 보고 override batch와 별도이다. HEAD `559d89cc989660c951053cb4eb06e71616a45116`의 dirty source, conftest SHA-256 `95bc6893ad981f5c04304e7626a79d7c86b49b5d9f28bf504c345e41fdd9d5fc`. Python 3.15.2 free-threading / uv 0.13.8 / pytest 9.1.1 / xdist 3.8.0 / AnyIO 4.16.0 / mcp 2.3.0 / pluggy 1.7.0, i7-12650H, logical CPUs 10, WSL2 Linux 6.18.58.1. [환경·명령·전후 source hash](logs/PERF-011/locked-verification-20261205T142055Z/metadata.json)에 시작/종료 UTC를 기록했다. src/tests/pyproject/lock hash의 전후 일치를 확인했다.

실행은 `uv run --locked python -m pytest tests`를 사용했다. `PYTEST_ADDOPTS`를 비우고 `-o addopts=`를 명시했다. 순서: 4/loadgroup verbose affinity → 0-worker 전체 회귀 → 4/loadgroup warm-up 1회 → 동일 조건 본 측정 7회. Worker 재시작 금지. 순차 81 passed in 12.26 s, affinity 81 passed in 4.96 s, warm-up 81 passed in 4.86 s; 이 셋은 통계에서 제외했다. 본 측정 7/7회 모두 81 passed.

| Workers / scheduler | n | Mean (s) | Median (s) | Sample SD (s) | CV | Min–Max (s) | Success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 / loadgroup | 7 | 4.957143 | 4.99 | 0.134377 | 2.711% | 4.80–5.19 | 7/7 |

[실제 affinity trace](logs/PERF-011/locked-verification-20261205T142055Z/affinity.log)에서 네 group suffix를 확인했다. `tests/integration/test_exception_classification.py:shared_client` 4 cases → gw3; `tests/integration/test_nth_weekday_of_month.py:shared_client` 24 cases → gw0; `tests/integration/test_stdio.py:mutable_client` 6 cases → gw2; `tests/integration/test_stdio.py:shared_client` 8 cases → gw1. 독립 39 cases는 group suffix 없이 실행되었다. 기존 네 그룹의 affinity는 확인했지만 PID/실제 connection 생성 수나 복합 fixture 그룹 병합은 계측·검증하지 않았다.

디스크 recipe도 변경 없이 native WSL에서 실행했다: [unit](logs/PERF-011/locked-verification-20261205T142055Z/disk-recipe-unit.log) 30 passed / 51 deselected (0.66 s), [integration](logs/PERF-011/locked-verification-20261205T142055Z/disk-recipe-integration.log) 51 passed (9.58 s), 모두 exit 0. MCP startup recipe를 실행한 결과와는 구분하며 benchmark samples에는 포함하지 않는다.

이번 평균은 기존 4-worker override 평균 4.937143 s와 비슷하지만 분산이 더 크다. 서로 다른 시각의 batch이므로 동등성·성능 개선·회귀 부재를 통계적으로 입증한 결과로 해석하지 않는다. 실제 회귀 테스트 통과와 그룹 affinity를 확인한 결과이다. 원본 stdout 및 exit status는 위 디렉터리의 phase별 로그에 보존했다. 기존 PERF-011.svg는 원래 override batch를 계속 표현한다.

## Run benchmarks

저장소 루트에서 실행한다. 아래는 현재 lock으로 새 batch를 측정하는 명령이다. 과거 override batch 재현 시에만 `--with 'pytest==9.1.1'`을 명시한다. TB-001은 integration 전용, TB-002는 `EXPECTED_PASSED=41`로 현재 51개 integration에 그대로 실행하면 검증에 실패한다. 당시 소스/스크립트 해시를 확인하는 historical 프로토콜로 보존한다.

```bash
# PERF-011 기준 설정 및 affinity trace (통계 제외)
PYTEST_ADDOPTS= uv run --locked \
    python -m pytest tests -o addopts= --max-worker-restart=0 --color=no \
    -n 4 --dist loadgroup -vv

# 같은 환경에서 3/4/5 workers 반복 비교
(
    set -e
    export PYTEST_ADDOPTS=""
    run() {
        uv run --locked \
            python -m pytest tests -o addopts= --max-worker-restart=0 --color=no \
            -n "$1" --dist loadgroup -q
    }
    for workers in 3 4 5; do run "$workers"; done
    for ((i=0; i<7; i++)); do
        for offset in 0 1 2; do
            workers=$((3 + (i + offset) % 3))
            echo "Workers: $workers"
            run "$workers"
        done
    done
)
```

환경, 기반 commit/dirty source, dependency 및 group hook의 해시를 실험 전후 기록한다. 현재 lock과 override의 차이를 구분하고, 회귀 비교는 동일 target과 명시적 worker/scheduler에서 수행한다. 신규 batch는 기존 값을 덮어쓰지 않는다.

기존 integration 전용 프로토콜: [TB-001](scripts/TB-001.sh) (고정 worker 반복), [TB-002](scripts/TB-002.sh) (worker/scheduler 교차 비교 및 trace). 신규 전체 테스트 benchmark와 혼합하지 않는다.

## Record results

- README: 최근 의미 있는 결과와 후속 판단.
- [HISTORY.md](HISTORY.md): 이전/실패/대체된 실험.
- [SAMPLES.csv](SAMPLES.csv): 통계 산출용 개별 raw samples (Git 추적).
- `assets/*.svg`: 현재 소스 구조 또는 CSV 기반 시각화. `assets/historical/`: 이전 구조 설명 자산.
- `logs/PERF-NNN/`: 원본 실행/환경/실패/warm-up/trace 로그와 명시적으로 구분한 정규화 기록 (Git ignore).

- 조건별 n, mean, median, min–max, 성공 횟수(필요 시 sample SD)를 기록한다. Warm-up/trace는 본 측정에서 제외한다. Speedup = before mean / after mean.
- CSV는 측정값당 한 행. experiment_id/batch/variant/workers/scheduler/metric/target으로 조건을 구분하고 run은 조건 내 순번이다. 미확인/해당 없음은 빈 칸, value/unit은 원래 정밀도와 단위(s/ms)를 유지한다. 새 batch를 추가하고 기존 행을 덮어쓰지 않는다.
- 새 결과가 이전 결과를 대체하면 근거와 함께 HISTORY로 이동한다. 성능 그래프는 CSV, 구조도는 현재 소스에서 작성한다. 동일한 통계 표나 설명을 Markdown에 중복 기재하지 않는다.
