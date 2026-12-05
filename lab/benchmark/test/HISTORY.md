# Integration Test Benchmark History

현재 유효한 결과와 실행 방법은 [README.md](README.md)를 참고한다. 후속 측정으로 대체된 결과, 종료된 탐색 및 현재 소스에 직접 적용하기 어려운 기록을 보존한다.

반복 측정의 개별 값은 [SAMPLES.csv](SAMPLES.csv)에 실험 ID와 batch별로 보존한다. PERF-001~003은 이전 기록에서 복원하고 통계량과 대조했다. PERF-004의 phase duration 및 lifecycle trace 등 반복 측정 외 계측 데이터는 각 실험의 원본 로그를 참고한다.

![Selected historical benchmarks: serial and best observed parallel mean per batch](assets/performance-history.svg)

그래프는 동일 batch 내 순차·병렬 측정값을 요약한 이력이다. 실험 간 소스와 측정 조건이 다르며, worker 설정 미확인 pilot 및 phase/import 계측은 제외했다.

## Historical manual worker scaling

Worker 수 자체를 비교하는 sweep은 아직 별도 스크립트가 없으므로 다음 수동 프로토콜을 유지한다. 전체 sweep은 worker 수 비교에만 사용하며, 다른 최적화의 반복 측정은 TB-001을 사용한다.

```bash
date -Iseconds
uname -sr
nproc
LC_ALL=C lscpu | grep '^Model name:'
git rev-parse HEAD
git status --short
uv --version
uv run --locked python -VV
uv run --locked python -c 'from importlib.metadata import version; print({p: version(p) for p in ("pytest", "pytest-xdist", "mcp")})'

for workers in 0 1 2 4 6 8 auto; do
    echo "Workers: $workers"
    for repeat in 1 2 3 4 5; do
        uv run --locked pytest tests/integration -m integration -n "$workers" -q
        echo "Exit: $?"
    done
done
```

`-n 0`은 순차 실행, `-n 1`은 xdist 단일 worker다. 논리 CPU 수를 초과하는 설정은 과다 할당 실험에서만 사용한다. `auto`의 실제 worker 수는 가능한 경우 기록한다. 교차 A/B 실행, profiling 및 worker scaling 자동화는 필요할 때 별도 use case로 분리한다.

## PERF-001 — Function Scope / initial worker scaling (2026-12-04)

**변경:** 통합 테스트를 분리하고 테스트별 독립 subprocess, stdio session, 임시 registry를 사용하는 function-scoped fixture에서 worker 수를 조정했다. Batch A는 0→2→4→8, Batch B는 8을 재측정하고 12→16→auto로 범위를 확장했다. 분리 이전의 성능 데이터는 없다.

**조건:** WSL. Batch B의 logical CPUs 및 auto worker 수는 10. Batch A의 CPU 수, 두 batch의 측정 당시 commit 및 runtime 버전은 미확인. 각 조건 5/5회 성공.

| Batch | Workers | Mean (s) | Median (s) | Min–Max (s) |
| --- | ---: | ---: | ---: | ---: |
| A | 0 | 21.980 | 21.84 | 21.76–22.58 |
| A | 2 | 12.596 | 12.61 | 12.46–12.68 |
| A | 4 | 7.464 | 7.46 | 7.43–7.52 |
| A | 8 | 5.430 | 5.43 | 5.34–5.48 |
| B | 8 | 5.570 | 5.55 | 5.48–5.67 |
| B | 12 | 5.800 | 5.77 | 5.70–6.00 |
| B | 16 | 6.216 | 6.19 | 6.14–6.31 |
| B | auto | 5.572 | 5.54 | 5.53–5.67 |

**결과:** Batch A에서 8 workers는 순차 대비 4.05× speedup. Batch B의 8 workers 평균은 A보다 2.6% 높고 auto와 거의 동일하다. 8 workers를 후속 비교 기준으로 선정했다. 두 batch는 별도로 유지한다.

## PERF-002 — Function Scope / baseline repeat (2026-12-05 01:40 KST)

**변경:** PERF-001의 function-scoped fixture를 유지하고 동일한 worker 설정을 단일 batch에서 재측정했다. 측정 환경과 기반 commit을 추가로 기록했다. 두 실험 사이의 코드 동일성은 확인되지 않았다.

**조건:** Base commit `678b3bf371a91a2723bd1e4696ae977fb00165ce` (dirty: `pyproject.toml`, `uv.lock` 수정, `tests/integration/` untracked). WSL2 (Linux 6.18.58.1), Intel Core i7-12650H, logical CPUs 10. Python 3.15.2 free-threading, uv 0.13.8, pytest 9.2.0, pytest-xdist 3.8.0, mcp 1.29.0. 표 순서대로 측정, 각 조건 5/5회 성공. auto의 실제 worker 수는 미확인.

| Workers | Mean (s) | Median (s) | Min–Max (s) |
| ---: | ---: | ---: | ---: |
| 0 | 22.622 | 22.68 | 22.08–23.01 |
| 2 | 12.752 | 12.78 | 12.67–12.82 |
| 4 | 7.602 | 7.59 | 7.52–7.72 |
| 8 | 5.696 | 5.66 | 5.58–5.88 |
| 12 | 5.880 | 5.88 | 5.76–6.08 |
| 16 | 6.426 | 6.44 | 6.25–6.57 |
| auto | 5.760 | 5.71 | 5.68–5.97 |

**결과:** 8 workers에서 최저 평균 5.696 s (순차 대비 3.97× speedup, 74.8% 감소). PERF-001 Batch B의 8 workers 대비 2.3% 증가했으나 코드·환경 동일성이 확인되지 않아 회귀로 판정하지 않는다. 이후 Hybrid Scope의 historical baseline으로 사용한다.

## PERF-003 — Hybrid Fixture Scope (2026-12-05 KST)

**변경:** PERF-002의 function-scoped session을 Hybrid Scope로 전환했다. 비변경 테스트 32개는 module-scoped session/registry를 공유하고, registry mutation/recovery 7개는 function-scoped 독립 session/registry, server-entrypoint 2개는 명시적 독립 연결을 유지한다. Backend, enabled_tids, parameter factory를 module scope로 변경하고, session-lifetime timeout을 초기화 및 MCP response-read timeout으로 대체했다. 테스트 수와 assertion은 유지했다.

**기반:** `8cbf0f308fb53f697df7d570b1ea9f19a7e2a982` (main, candidate: `tests/integration/{conftest,support,test_nth_weekday_of_month,test_stdio}.py` 수정, config 및 docs untracked). 기반 commit만으로 dirty candidate의 정확한 상태를 재현할 수 없다.

### Pilot — Function → Hybrid

**변경:** 위 fixture 및 timeout 변경 전후를 동일한 실행 중 LOCAL-DEV-MCP-WSL integration recipe로 탐색 비교했다.

**조건:** WSL, 환경 버전 재확인 없음. recipe startup snapshot이 디스크의 8-worker 설정보다 앞서므로 실제 worker 수는 미확인이다. 최초 before 실행은 다른 실행보다 약 11분 앞서며 당시 정확한 소스/환경 동일성은 확인되지 않았다. [실행 로그](logs/PERF-003/perf-003-pilot.log).

| Scope | Mean (s) | Median (s) | Min–Max (s) | Success |
| --- | ---: | ---: | ---: | ---: |
| Function | 7.510 | 7.53 | 7.42–7.60 | 5/5 |
| Hybrid | 3.934 | 3.91 | 3.86–4.06 | 5/5 |

**결과:** 1.91× speedup, 47.6% 시간 감소. 전체 회귀 테스트 45 passed (3.88 s), Ruff lint/format 통과. 탐색 결과이며 통제된 8-worker 비교 또는 fixture 변경만의 효과로 해석하지 않는다.

### Batch A — Hybrid worker scaling (02:37:07 KST)

**변경:** Pilot의 Hybrid 후보를 명시적 worker 설정별로 측정했다. PERF-002와 같은 sweep(0→2→4→8→12→16→auto)으로 fixture 전환 이후 worker scaling을 재평가했다.

**조건:** 위 candidate 기반 commit/dirty 상태. WSL2, CPU 및 runtime 정보는 PERF-002와 일치(Clang 23.1.3). 각 조건 5/5회 성공. auto 실제 worker 수 및 warm-up 여부 미확인. [실행 로그](logs/PERF-003/perf-003-worker-scaling.log).

| Workers | Mean (s) | Median (s) | Min–Max (s) | vs PERF-002 |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 6.098 | 6.07 | 5.96–6.35 | −73.0% |
| 2 | 4.818 | 4.83 | 4.78–4.85 | −62.2% |
| 4 | 3.904 | 3.90 | 3.89–3.93 | −48.6% |
| 8 | 4.136 | 4.14 | 4.09–4.20 | −27.4% |
| 12 | 4.688 | 4.69 | 4.53–4.85 | −20.3% |
| 16 | 5.098 | 5.02 | 4.97–5.26 | −20.7% |
| auto | 4.104 | 4.11 | 4.06–4.13 | −28.8% |

**결과:** 최저 평균은 4 workers의 3.904 s. PERF-002의 최저 평균(8 workers, 5.696 s)보다 31.5% 낮다. 4 workers를 잠정 기준으로 선정하고 1·6 workers를 추가 측정하기로 했다. 위 변화율은 서로 다른 시점과 dirty source의 historical comparison이며 통제 비교가 아니다(auto worker 동일성도 미확인).

### Batch B — Refined worker scaling (02:46:15 KST)

**변경:** Batch A에서 과다 할당한 12·16 workers를 제외하고 1·6 workers를 추가했다. Hybrid 후보의 별도 코드 변경은 확인되지 않았다. 1 worker는 xdist 단일 worker의 추가 비용, 6 workers는 4와 8 사이의 성능을 확인하기 위한 설정이다.

**조건:** Batch A와 보고된 기반 commit, dirty 파일 목록, 환경 및 runtime이 일치한다. dirty 파일 내용의 동일성은 미확인. 실행 순서 0→1→2→4→6→8→auto. 각 조건 5/5회 성공. auto 실제 worker 수 및 warm-up 여부 미확인. [실행 로그](logs/PERF-003/perf-003-worker-scaling-repeat.log).

| Workers | Mean (s) | Median (s) | Min–Max (s) | vs Batch A |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 6.140 | 6.03 | 6.01–6.59 | +0.7% |
| 1 | 7.018 | 7.03 | 6.87–7.18 | — |
| 2 | 5.022 | 5.01 | 4.94–5.10 | +4.2% |
| 4 | 3.980 | 3.96 | 3.94–4.07 | +1.9% |
| 6 | 3.736 | 3.70 | 3.66–3.90 | — |
| 8 | 4.158 | 4.17 | 4.07–4.20 | +0.5% |
| auto | 4.104 | 4.11 | 4.00–4.18 | 0.0% |

**결과:** 6 workers에서 최저 평균 3.736 s (순차 대비 1.64× speedup, 39.2% 감소). 같은 batch의 4 workers보다 6.1%, 8 workers보다 10.1% 빠른 실행 시간이며, 1 worker는 순차보다 14.3% 느리다. 공통 설정의 batch 간 평균 차이는 0–4.2%다. 순차 실행의 높은 관측 최대값은 원인 미확인으로 제외하지 않았다. PERF-002 최저 평균 대비 34.4% 감소했으나 worker 수까지 바뀐 비교다.

## PERF-004 — Fixture Lifecycle Profiling (2026-12-05 KST)

**목적:** PERF-003 Hybrid Scope 후보에서 setup/call/teardown 및 서버 수명 비용의 병목을 식별한다. 이번 작업은 계측 결과 분석이며 fixture 변경이나 성능 개선 채택을 의미하지 않는다.

### Stage 1 — Phase durations

**조건:** 사용자 제공 순차 실행 로그(`-n 0`, 41 passed in 6.10 s). 기록 시점 HEAD는 `8cbf0f308fb53f697df7d570b1ea9f19a7e2a982`, 4개 integration 파일 modified 및 benchmark/config untracked로 관측되었다. 해당 실행 자체의 timestamp, source revision, runtime 및 CPU 정보는 로그에 없어 별도 확인되지 않았다. 추가 실행하지 않았다. [계측 데이터](logs/PERF-004/perf-004-durations.log)는 전체 41개 node ID별 3개 phase의 표시값(123개)을 정규화해 보존한다.

```bash
uv run --locked pytest tests/integration -m integration -n 0 --durations=0 --durations-min=0 -q
```

| Phase | Sum (s) | Share of displayed phase sum |
| --- | ---: | ---: |
| Setup | 3.93 | 65.5% |
| Call | 1.19 | 19.8% |
| Teardown | 0.88 | 14.7% |
| Total | 6.00 | 100.0% |

**해석:** setup + teardown = 4.81 s(80.2%). 표시값 합계와 전체 실행 시간(6.10 s)의 차이 0.10 s는 반올림 및 기타 실행 비용을 포함할 수 있으며 순수 framework overhead로 단정하지 않는다. `0.00s`는 표시 정밀도 미만의 비용을 포함한다.

| Test group | Cases | Setup (s) | Call (s) | Teardown (s) | Sum (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Registry failure and recovery | 6 | 2.59 | 0.06 | 0.67 | 3.32 |
| Server entrypoint | 2 | 0.00 | 1.10 | 0.12 | 1.22 |
| Registry reload | 1 | 0.44 | 0.02 | 0.09 | 0.55 |
| Calendar shared tests | 24 | 0.46 | 0.01 | 0.00 | 0.47 |
| Stdio shared tests | 8 | 0.44 | 0.00 | 0.00 | 0.44 |
| Total | 41 | 3.93 | 1.19 | 0.88 | 6.00 |

- Recovery 6개가 전체 케이스의 14.6%이나 표시 phase 비용의 55.3%를 차지한다. Setup은 개별 0.42–0.45 s, 합계 2.59 s, 평균 약 0.432 s.
- 두 entrypoint test는 `connect()`를 test body에서 호출하므로 각 0.55 s의 call에 subprocess lifecycle 비용이 포함된다. 나머지 call의 표시값 합계는 0.09 s이다. 순수 business logic 또는 IPC 시간을 이 값으로 확정하지 않는다.
- Module-scoped fixture setup/teardown은 해당 fixture를 처음/마지막으로 사용하는 실행 경계의 테스트 report에 포함될 수 있다. 마지막 recovery case의 0.19 s teardown 및 마지막 entrypoint case의 0.12 s teardown은 다른 fixture 정리 비용도 포함할 수 있다. 실제 fixture별 시간과 lifecycle은 아직 분리 계측하지 않았다.

**다음 가설:** registry recovery의 서버/세션을 전용 class/module scope로 재사용하고 registry reset/restore는 function scope로 유지하면 중복 startup을 줄일 수 있다. 단일 실행 프로세스에서 6회 setup을 1회로 줄인다는 단순 모델에서는 평균 setup 0.432 s × 5 ≈ 2.16 s의 반복 setup 비용이 절감 후보이다. 이는 실제 절감량이 아니며 추가 reset, teardown, runner 및 xdist 분산 비용을 반영하지 않는다. 6 workers로 분산하면 worker별 fixture가 만들어져 이득이 감소할 수 있다. 기존 독립 초기 설정 검증 2개와 상태 격리 계약을 보존한다.

### Stage 2 — Fixture setup/teardown order

**조건:** 사용자 제공 `--setup-show` 순차 실행 출력. Linux, Python 3.15.2, pytest 9.2.0, pluggy 1.7.0, anyio 4.16.0, xdist 3.8.0. Root: `/home/mia/Github/mcp/utility-mcp`. 41 collected, 41 passed in 6.12 s. 측정 시각, commit/dirty 내용, CPU/uv/mcp 상세 버전은 이번 출력에 포함되지 않았다. 기록 시점 HEAD와 네 integration 파일 상태는 Stage 1 기록 시점과 일치한다. 재실행 없이 기록. [Lifecycle trace](logs/PERF-004/perf-004-setup-show.log)는 사용자 출력의 명시적 이벤트, 테스트 순서, parameter 값 및 성공 결과를 정규화해 보존한다.

```bash
uv run --locked pytest tests/integration -m integration -n 0 --setup-show
```

| Fixture | Scope | Setup count | Teardown count |
| --- | --- | ---: | ---: |
| tmp_path_factory | session | 1 | 1 |
| anyio_backend | module | 2 | 2 |
| enabled_tids | module | 2 | 2 |
| shared_registry | module | 2 | 2 |
| stdio_params_factory | module | 2 | 2 |
| shared_client | module | 2 | 2 |
| tmp_path | function | 9 | 9 |
| registry | function | 9 | 9 |
| stdio_params | function | 7 | 7 |
| client | function | 7 | 7 |
| parameterized arguments | function | 51 | 51 |
| Total | | 94 | 94 |

명시적으로 출력된 이벤트 기준. `request` 등 의존성 목록에만 존재하는 항목은 집계하지 않는다. Parameterized argument events: query 10, expected_tids 10, overrides 14, expected 3, missing 4, configured 2, tid 2, content 6.

| Test group | Cases | MCP connections |
| --- | ---: | ---: |
| Calendar shared | 24 | 1 |
| Calendar entrypoint | 2 | 2 |
| Stdio shared | 8 | 1 |
| Registry reload | 1 | 1 |
| Registry recovery | 6 | 6 |
| Total | 41 | 11 |

**관측과 해석:**

- 각 모듈에서 `anyio_backend → enabled_tids → shared_registry → stdio_params_factory → shared_client` 순으로 setup이 출력되고 역순으로 teardown된다. `shared_registry`는 `tmp_path_factory`와 `enabled_tids`에 의존한다. 표시된 순서는 실제 trace이며, 서로 독립인 모든 fixture 사이에 강제 의존성이 있다는 뜻은 아니다.
- Calendar entrypoint 두 건은 function-scoped registry를 받고 test body에서 직접 `connect()`한다. Stdio mutation 일곱 건은 각각 `tmp_path → registry → stdio_params → client` 순으로 독립 setup, 역순으로 teardown한다. 두 공유 연결과 합쳐 현재 코드 및 trace상 순차 실행의 연결 생성은 11회(2 shared + 7 isolated fixture + 2 direct)다. PID나 subprocess 생존 여부는 별도 OS 계측하지 않았다.
- 두 모듈의 shared_client는 마지막 shared test 이후에도 모듈 마지막의 독립 테스트가 완료될 때까지 유지된다. 따라서 독립 서버를 실행하는 구간과 공유 세션의 수명이 겹친다. Scope 변경은 중복 startup 감소와 불필요한 자원 보유 감소를 별도 목표로 고려한다.
- Stage 1에서 마지막 entrypoint의 0.12 s, 마지막 recovery의 0.19 s teardown에 module-scope 정리가 포함될 수 있음을 Stage 2 종료 위치가 뒷받침한다. Stage 1과 2는 서로 다른 실행이므로 개별 종료 비용을 정밀 분리하지 않는다.
- 51개 parameterized argument fixture의 이벤트는 관측되지만 Stage 1에서 이들이 주요 병목이라는 근거는 없다. Fixture 개수 자체를 최소화하거나 import로 옮기는 것보다 반복 연결 수명 비용을 우선한다.

### PERF-005 experiment candidate — Recovery session reuse

**가설:** recovery 6개 케이스만 전용 class/module-scoped 서버/세션을 재사용하고, registry 상태는 function-scoped reset/restore로 초기화하면 반복 연결을 줄일 수 있다. 기존 비변경 shared_client와 recovery 전용 세션은 분리한다. Reload 1건 및 entrypoint 2건은 우선 독립 연결 유지. 순차 실행 모델에서 recovery 연결 6→1, 전체 11→6이다. Stage 1의 평균 recovery setup 0.432 s를 기준으로 중복 setup 약 2.16 s를 줄일 여지가 있으나 실제 절감은 측정 전 미확인이다.

**실험 조건 및 판정:**

- 첫 번째 비교는 recovery 그룹의 재사용만 변경한다. 기존 테스트 41개 및 assertion 보존. 각 케이스 시작 시 정상 allowlist를 재설정하고 정상 상태를 확인하며, 실패 시에도 `finally`에서 복구한다. 공유 서버가 이전 케이스의 오류/캐시 상태를 다음 케이스에 전달하지 않는지 별도 검증한다. 정상 상태 확인이 실패하면 숨기거나 재시도해 성공으로 바꾸지 않는다. 복구 가능한 파일 상태와 서버 내부 상태의 격리를 구분한다.
- 단일 실행 프로세스 `-n 0` 및 기준 `-n 6 --dist=load`에서 변경 전후 각각 5회 측정한다. 실제 fixture/connection 생성 횟수, phase 비용, 평균 및 범위를 비교한다. `-n 6`에서 recovery 케이스가 여러 worker로 분산될 경우 공유 세션이 worker별로 생성되어 예상 이득이 줄 수 있다.
- 선택적으로 recovery 그룹의 worker affinity를 별도 실험한다. 스케줄러 변경 효과와 scope 변경 효과를 구분한다(동일 스케줄러에서 전후 비교; 필요 시 별도로 `load` vs `loadgroup` 측정). 병렬성 축소로 전체 실행이 느려지는 경우 채택하지 않는다.
- 검증은 단독 케이스 실행, 여러 케이스의 실행 순서 변경, 오류 후 정상 호출, 실패 경로의 상태 복구, 기존 41 integration/45 전체 테스트 및 lint/format을 포함한다. 각 실험의 실제 결과를 기록하고 실패도 보존한다. 현재까지 테스트 통과와 trace는 순서 독립성을 완전히 증명하지 않는다.
- 공유 세션의 수명 단축(비변경 테스트를 별도 class 또는 모듈로 분리)은 독립적인 후속 가설이다. 불필요한 클래스/패키지 구조 변경은 성능 계측의 근거 없이 적용하지 않는다.

**상태:** Stage 1 및 Stage 2 계측 분석/기록 완료. 후속 구현과 검증 결과는 PERF-005에 기록한다.

## PERF-005 — Recovery Session Reuse (2026-12-05 KST)

**변경:** `tests/integration/test_stdio.py`의 recovery 6개 케이스에 한정하여 module-scoped `recovery_registry_path`, `recovery_client`와 function-scoped `recovery_registry`를 도입했다. 각 케이스 시작 시 정상 allowlist 및 MCP 검색·실행을 확인하고, `finally`에서 registry를 복구한다. Reload 1건, entrypoint 2건, 나머지 shared tests, 테스트 ID 및 기존 assertion, 스케줄러는 유지했다.

**기반 및 출처:** TB-001의 04:26:09 baseline과 04:35:22 candidate를 비교 대상으로 선정했다. 두 로그의 스크립트 SHA-256(`1c4cf6465289c4c07f92b0b2f4caa186f36a11b57174867a53535daa012139e1`), uv.lock 및 pyproject.toml 해시, runtime, CPU 정보, 실행 명령이 일치한다. Baseline HEAD `8cbf0f308fb53f697df7d570b1ea9f19a7e2a982`에는 Hybrid 변경이 dirty 상태로 있었고, candidate HEAD `8be0719b8f9a7e7f0800d0dc0cb7024364577ca0`는 해당 baseline HEAD의 직접 자식인 `test(integration): introduce hybrid fixture scope` 커밋이다(로컬 history 확인). Candidate에는 recovery 변경이 dirty 상태로 있었다. Baseline 측정 당시 dirty 파일 전체의 해시는 기록되지 않았으므로 당시 소스와 해당 커밋의 byte-level 동일성은 독립적으로 입증할 수 없다. 두 측정은 순차 batch이며 교차 A/B 실행은 하지 않았다.

- [Baseline — 04:26](logs/PERF-005/TB-001-baseline-20261204T192609Z-wqiTZS.log)
- [Candidate — 04:35](logs/PERF-005/TB-001-candidate-20261204T193522Z-OWVNMM.log)
- [이전 baseline — 03:54](logs/PERF-005/TB-001-baseline-20261204T185429Z-nxSljd.log): 스크립트 해시가 다르므로 별도 참고 기록(0 workers 평균 6.044 s, 6 workers 평균 3.700 s); 선택 baseline에 합산하지 않는다.
- [Candidate lifecycle trace](logs/PERF-005/perf-005-candidate-setup-show.log)

### TB-001 — Fixed-worker benchmark

**조건:** WSL2 Linux 6.18.58.1, i7-12650H, logical CPUs 10; uv 0.13.8, Python 3.15.2 free-threading, pytest 9.2.0, xdist 3.8.0, anyio 4.16.0, mcp 1.29.0. Workers 0→6, scheduler load, 각 조건 warm-up 1회 제외, 측정 5회. 양쪽 각각 10/10 measured runs 성공, 모두 41 passed.

| Workers | Variant | Mean (s) | Median (s) | Min–Max (s) |
| ---: | --- | ---: | ---: | ---: |
| 0 | Baseline | 6.208 | 6.19 | 6.13–6.29 |
| 0 | Candidate | 3.472 | 3.46 | 3.43–3.52 |
| 6 | Baseline | 3.674 | 3.66 | 3.64–3.72 |
| 6 | Candidate | 3.636 | 3.73 | 3.29–3.79 |

Raw samples: [SAMPLES.csv](SAMPLES.csv) (`PERF-005 / fixed-worker`).

| Workers | Mean reduction (s) | Time reduction | Speedup |
| ---: | ---: | ---: | ---: |
| 0 | 2.736 | 44.1% | 1.79× |
| 6 | 0.038 | 1.0% | 1.01× |

**해석:** 순차 실행에서는 모든 candidate 측정값이 baseline 최솟값보다 작다. 6 workers에서는 평균이 1.0% 감소했지만 중앙값은 3.66→3.73 s로 증가했고 범위 폭도 0.08→0.50 s로 확대되었다. 3.29 s 관측값을 제외하지 않는다. 6 workers 성능 향상은 입증되지 않았다. Candidate의 순차 실행 평균이 6 workers보다 0.164 s 짧다. 이전 Hybrid 단계에서 선정한 6 workers를 그대로 최적 설정으로 간주하지 않는다.

### Lifecycle comparison — sequential

사용자 제공 `--setup-show -n 0` 출력: 41 passed in 3.50 s. PERF-004 baseline은 41 passed in 6.12 s. 두 trace에서 명시적 setup 및 teardown 이벤트를 각각 집계했다.

| Fixture / scope | Baseline setup | Candidate setup |
| --- | ---: | ---: |
| Session | 1 | 1 |
| Module | 10 | 12 |
| Function | 83 | 65 |
| Total setup | 94 | 78 |
| Total teardown | 94 | 78 |
| tmp_path / function | 9 | 3 |
| registry / function | 9 | 3 |
| stdio_params / function | 7 | 1 |
| client / function | 7 | 1 |
| recovery_registry_path / module | 0 | 1 |
| recovery_client / module | 0 | 1 |
| recovery_registry / function | 0 | 6 |
| parameterized arguments / function | 51 | 51 |

Recovery 그룹에서 4개 function fixture × 6회가 제거되고, 전용 module fixture 2개 × 1회와 reset fixture 6회가 추가되어 전체 setup 이벤트가 16회 감소(17.0%). 두 로그 및 기존 `connect()` 호출 코드를 대조하면 순차 실행의 recovery 연결은 6→1, 전체 MCP 연결 생성은 11→6(45.5% 감소)으로 확인된다. 2개 entrypoint 직접 연결은 fixture 이벤트 외부에서 발생한다. PID 추적을 별도로 수행한 것은 아니다. Recovery 전용 세션은 6개 테스트에 걸쳐 유지되고, 각 케이스의 reset/restore fixture는 6회 실행되었다. 6 workers에서의 실제 연결 생성 횟수, worker별 분배 및 phase 비용은 아직 계측하지 않았다.

**검증:** 이전 candidate 구현 시 전체 회귀 45 passed in 3.56 s, recovery 6개 단독 실행 각각 성공, Ruff lint 및 format check 통과. MCP recipe 실제 worker 수 미확인으로 3.56 s는 성능 통계에 포함하지 않는다. 이번 사용자 계측으로 순차 재사용 및 20/20 measured integration runs 성공 확인. 여러 순서의 동일 세션 실행, 의도적 실패 뒤 파일 복구 실증, worker별 lifecycle 검증은 미완료.

**판정:** 순차 세션 재사용 가설은 지지된다. 기존 6 workers의 실질적 개선은 미입증. Candidate의 회귀 검증과 benchmark 계측은 완료했으나 최종 채택 및 운영 recipe 변경은 보류한다.

### TB-001 — Candidate worker scaling (04:39:35 KST)

[추가 candidate 실행 로그](logs/PERF-005/TB-001-candidate-20261204T193935Z-370hGH.log). Workers 0→1→2→3→4, scheduler load, warm-up 1회 제외, 본 측정 각 5회. 25/25 measured runs 및 warm-up 5/5 성공, 모두 41 passed. 앞선 candidate와 HEAD, dirty 파일 목록/diff stat, lock 및 pyproject 해시, runtime/CPU 정보가 일치한다. 스크립트 해시는 workers 설정 변경에 따라 `e617edfeac6e7eee79e1f52ca3ac505837d8e5e2a9508be95386437fcbb3d1fb`로 바뀌었다. 두 실행의 dirty source byte-level 동일성은 별도 입증하지 않았다. 이전 batch의 6 workers 기록과 합산하지 않는다.

| Workers | Mean (s) | Median (s) | Min–Max (s) |
| ---: | ---: | ---: | ---: |
| 0 | 3.382 | 3.38 | 3.35–3.42 |
| 1 | 4.228 | 4.24 | 4.18–4.27 |
| 2 | 3.348 | 3.27 | 3.25–3.68 |
| 3 | 3.358 | 3.36 | 3.34–3.37 |
| 4 | 3.438 | 3.42 | 3.41–3.51 |

Raw samples: [SAMPLES.csv](SAMPLES.csv) (`PERF-005 / candidate-worker-scaling`).

**해석:** 2 workers의 평균과 중앙값이 최소이며 3.27 s는 세 번, 최솟값 3.25 s는 한 번 관측됐다. 3.68 s도 원인 미확인으로 포함한다. 평균은 순차보다 1.0% 낮고, 3 workers보다 0.010 s(약 0.3%) 낮다. 3 workers는 범위 폭 0.03 s로 이번 batch 내에서 가장 안정적이다. 1 worker는 순차보다 평균 25.0% 느리다. 현재 표본으로 0/2/3 workers 간 실질적으로 우월한 설정을 확정하기 어렵다. 추가 worker scaling은 PERF-005의 후보 탐색 기록으로 보존하며, PERF-006에서는 0/2/3 비교와 worker별 lifecycle을 우선 검증한다. 운영 recipe는 변경하지 않는다.

### Candidate phase durations

사용자 제공 `-n 0 --durations=0 --durations-min=0 -q` 결과: 41 passed in 3.54 s. PERF-004 Stage 1의 6.10 s 로그와 탐색적으로 비교한다. 측정 시각과 정확한 source snapshot은 미기록이므로 통제된 반복 비교와 구분한다.

| Phase | Baseline (s) | Candidate (s) |
| --- | ---: | ---: |
| Setup | 3.93 | 1.83 |
| Call | 1.19 | 1.20 |
| Teardown | 0.88 | 0.40 |
| Displayed sum | 6.00 | 3.43 |
| Session elapsed | 6.10 | 3.54 |

**해석:** 전체 42.0% 감소(1.72×). Recovery 그룹의 귀속 phase 합계 3.32→0.72 s, entrypoint 1.22→1.21 s, reload 0.55→0.59 s. Call 비용은 거의 유지되고 setup/teardown 중심으로 절감되었다. 공유 fixture 비용은 최초/최종 사용 경계에 귀속되므로 그룹별 수치를 독립적인 lifecycle 비용으로 간주하지 않는다. Entry point call 1.11 s에는 직접 연결의 시작·종료 및 assertion이 포함된다. 표시값 합계와 전체 시간의 차이(0.11 s)는 반올림 및 기타 비용을 포함할 수 있다.

## PERF-006 — Worker scheduling (2026-12-05 04:57:33–05:01:33 KST)

**변경:** PERF-005의 recovery reuse 후보에서 fixture/제품 코드 변경 없이 worker/scheduler를 비교했다.

**조건:** [TB-002](scripts/TB-002.sh), [원본 로그](logs/PERF-006/TB-002-standalone-20261204T195733Z-j10m9C.log). WSL2 Linux 6.18.58.1, i7-12650H, logical CPUs 10; Python 3.15.2 free-threading, uv 0.13.8, pytest 9.2.0, xdist 3.8.0, anyio 4.16.0, mcp 1.29.0. HEAD와 src/tests, pyproject.toml, uv.lock 및 TB-002 해시의 측정 전후 일치 확인(dirty recovery candidate). 조건별 warm-up 1회, 순환 교차 본 측정 7회, 별도 trace 6회; 전체 62/62 성공(본 측정 49/49).

![PERF-006: 조건별 평균 실행 시간과 관측 범위, 중앙값 및 표본 표준편차](assets/PERF-006.svg)

**판정:** 2/loadscope는 동일 worker load 대비 24.7%, 순차 대비 21.8% 감소했다. 3/loadscope는 한 worker가 유휴 상태였으며 평균이 3.2% 높았다. 두 loadscope 조건의 범위는 겹치므로 보편적 최적성을 주장하지 않는다.

### Worker assignment trace

Trace별 cases / shared fixture workers(calendar, stdio, recovery) / code-estimated connections:

- 2/load: 26/15; 2/2/1; 8 connections.
- 2/loadscope: 26/15; 1/1/1; 6 connections.
- 2/worksteal: 27/14; 2/2/2; 9 connections.
- 3/load: 17/12/12; 3/3/3; 12 connections.
- 3/loadscope: 26/15/0; 1/1/1; 6 connections.
- 3/worksteal: 17/14/10; 2/2/2; 9 connections.

조건별 별도 1회 trace 및 fixture 코드 기준 추정치(PID/실제 lifecycle 계측 아님). loadscope는 모듈별 배정으로 연결 중복을 줄이는 가설을 지지한다. loadfile은 동일 그룹 단위여서 제외, loadgroup은 보류. dirty `tests/integration/test_stdio.py` SHA-256: `564431531b84de3a09d8afad1b937f28c57fb9c611f4777b9d12f9c3c4262fbf`.

## PERF-007 — Server Import Cost (2026-12-05 KST)

**목적:** 서버 초기화의 주요 비용을 식별하고 import 경로 변경의 기대 효과를 검증한다. 사용자 제공 단일 import profile 및 독립 프로세스 25회 측정. 측정 시각, 당시 정확한 commit/dirty source와 환경 snapshot은 미기록이다.

```bash
uv run --locked python -X importtime -c 'import utility_mcp.server' 2> /tmp/utility-mcp-importtime.log
sort -t '|' -k2,2nr /tmp/utility-mcp-importtime.log | head -30
```

주요 cumulative time: utility_mcp.server 420.197 ms, mcp.server.fastmcp 408.805 ms(전체의 97.3%), mcp.client.session 253.333 ms, mcp.server.session 145.978 ms, mcp.types 111.108 ms(self 87.686 ms). Cumulative time은 중첩되므로 합산하지 않는다. 별도 `perf_counter()` 측정은 매회 새 Python 프로세스에서 `importlib.import_module(sys.argv[1])` 전후 시간을 기록했으며 `-X importtime`을 사용하지 않았다.

| Import path | Mean (ms) | Median (ms) | Min–Max (ms) |
| --- | ---: | ---: | ---: |
| mcp | 412.823 | 409.092 | 391.874–453.541 |
| mcp.types | 393.479 | 391.753 | 389.031–404.727 |
| mcp.server.lowlevel | 397.833 | 395.440 | 391.399–413.406 |
| mcp.server.fastmcp | 393.146 | 393.287 | 389.599–396.580 |
| utility_mcp.server | 393.594 | 390.985 | 386.685–403.590 |

Raw samples: [SAMPLES.csv](SAMPLES.csv) (`PERF-007 / import-path`).

**판정:** SDK import가 주요 startup 비용 후보이다. Low-level 경로 전환이나 하위 모듈 직접 import의 개선은 관측되지 않았다. 측정은 표 순서대로 수행되었으며 첫 mcp 측정값도 제외하지 않았다. 서버 전체 startup에서 import가 차지하는 정확한 비율은 미계측이다. 경로 탐색은 종료하고 subprocess 재사용 및 scheduling을 우선한다. In-process integration과 SDK 초기화 개선은 별도 후보이며 제품 코드는 변경하지 않는다.

## PERF-008 — Mutable fixture promotion (2026-12-05 05:18–05:20 KST)

**변경:** recovery 전용 fixture를 공통 `mutable_registry_path`, `mutable_client`(module), `mutable_registry`(function reset/restore)로 승격. 초기 allowlist는 `enabled_tids`에 위임하고 기존 정상 조회·실행 assertion은 테스트 본문으로 이동해 보존했다. 나머지 session/reload/entrypoint는 유지했다.

**조건:** [원본 로그](logs/PERF-008/perf-008-mutable-fixtures-pilot.log). 변경 전 17개 파일을 index에 보존, 이후 fixture 수정만 unstaged. 동일 MCP integration recipe, 조건별 warm-up 1회 및 본 측정 5회. Startup snapshot(2026-12-04 10:17 UTC)의 실제 argv/worker/scheduler 미확인, 환경 재확인 및 교차 A/B 미실시.

| Variant | Mean (s) | Median (s) | Min–Max (s) | Success |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 3.436 | 3.44 | 3.35–3.53 | 5/5 |
| Candidate | 3.434 | 3.44 | 3.38–3.48 | 5/5 |

**판정:** 관측 가능한 성능 저하 없음(동등성 입증 아님). Warm-up 포함 12/12회 41 passed, 전체 45 passed in 3.37 s, historical_lint/format check exit 0. 2/loadscope 적용 시 성능은 미검증.

## PERF-009 — Full-suite scheduling / compatibility failure (2026-12-05 KST)

**변경:** 81개 전체 테스트로 worker/scheduler를 다시 탐색했다. 기존 module-scoped client와 function-scoped 상태 격리를 유지했다. 초기 sweep 이후 `tests/integration/conftest.py`에 `shared_client` 또는 `mutable_client`를 사용하는 테스트의 module path를 `xdist_group`으로 부여하는 collection hook을 추가했다.

**조건:** 사용자 제공 터미널 로그. WSL/Linux, Python 3.15.2, pytest 9.2.0, pluggy 1.7.0, xdist 3.8.0, anyio 4.16.0. 기록 중 관측한 기반 HEAD `559d89cc989660c951053cb4eb06e71616a45116`; module-group hook 반영 후 conftest SHA-256 `94df76ae3c96a0fab4110c5db93b138922180d103497f0c2e14476bd68b8210a`. 측정 시각 및 전체 source/environment snapshot의 전후 동일성은 미확인. Target `tests` (81 cases, integration 51 + unit 30). 별도 warm-up 기록 없음.

### Initial worker/scheduler sweep

| Workers | Mean loadscope (s) | Mean loadfile (s) | n per condition |
| ---: | ---: | ---: | ---: |
| 2 | 9.50 | 9.51 | 1 |
| 3 | 7.00 | 7.06 | 1 |
| 4 | 7.07 | 7.06 | 1 |

6/6 성공. 탐색 측정이므로 분산/최적 설정은 확정하지 않는다. 3/loadscope의 별도 verbose trace에서 Measurement가 하나의 worker(gw2)에 집중되어 마지막에 종료되었다(81 passed, 7.32 s; 본 측정 제외).

### Compatibility failure — module-group hook

| Scheduler | n | Mean (s) | Median (s) | Sample SD (s) | Min–Max (s) | Success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| loadscope | 7 | 7.137 | 7.11 | 0.092 | 7.03–7.27 | 7/7 |
| loadgroup | 7 | 8.111 | 8.11 | 0.087 | 7.98–8.21 | 7/7 |

3 workers, 각 반복 loadscope → loadgroup 고정 순서. 모두 81 passed. 별도 loadgroup verbose trace 두 건(7.99/8.33 s; 본 측정 제외)에서 세 공유 client 모듈이 각각 3 workers로 분산되고 group suffix가 나타나지 않았다. 따라서 +13.65%는 **그룹화 실패 조건의 관측값**이며 정상 loadgroup의 성능 비교에 사용하지 않는다. 공유 fixture 중복 초기화는 유력한 설명이나 PID/connection 횟수는 미계측이다.

**판정:** pytest 9.2.0/xdist 3.8.0 조합에서 group affinity 실패 관측. 동일 hook에 pytest 9.1.1 임시 적용 시 정상화(PERF-010). 버전 호환성 가설을 지지하나 upstream 수정 적용 여부는 검증하지 않았다. 기존 결과는 실패 실험으로 보존한다.

Raw samples: [SAMPLES.csv](SAMPLES.csv) (`PERF-009 / initial-sweep`, `compatibility-failure`). 출처는 사용자 제공 터미널 로그이며 repo 원본 로그 파일은 미확인.

## PERF-010 — Module-level group scheduling (2026-12-05 KST)

**변경:** PERF-009의 자동 group hook을 유지하고 pytest 9.1.1로 임시 실행하여 3 workers에서 loadscope와 loadgroup을 비교했다. 공유 MCP client 의존 테스트만 module별로 묶고 독립 Measurement, entrypoint, reload 및 unit tests는 개별 분배한다. Fixture scope, 테스트 본문과 제품 코드는 변경하지 않았다.

**조건:** 사용자 제공 터미널 출력. WSL/Linux, Python 3.15.2, pytest 9.1.1, xdist 3.8.0, anyio 4.16.0, pluggy 1.7.0. Target `tests` (81 cases), 각 조건 7회, 매 반복 loadscope → loadgroup 고정 순서, 명시적 warm-up 없음. 별도 verbose trace 1회(6.46 s; 본 측정 제외)에서 Calendar, Stdio(두 client 포함), Exception 그룹별 단일 worker 배정 확인. 기록 중 관측된 기반 HEAD는 `559d89cc989660c951053cb4eb06e71616a45116`; module-group conftest SHA-256 `94df76ae3c96a0fab4110c5db93b138922180d103497f0c2e14476bd68b8210a`. 측정 전후 전체 source/environment snapshot, 정확한 시각, CPU/uv/mcp 상세 버전은 미확인.

| Scheduler | n | Mean (s) | Median (s) | Sample SD (s) | CV | Min–Max (s) | Success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| loadscope | 7 | 7.067 | 7.05 | 0.080 | 1.13% | 6.99–7.24 | 7/7 |
| loadgroup | 7 | 6.301 | 6.29 | 0.039 | 0.62% | 6.26–6.36 | 7/7 |

**판정:** 동일 pytest 버전의 batch 내에서 loadgroup의 평균은 10.83% 감소(1.122× speedup), 7/7 쌍에서 더 빠르며 관측 범위가 겹치지 않는다. 고정 실행 순서의 편향 가능성은 남는다. PERF-009의 group failure와 구분한다. 정상화된 module-group을 다음 비교 기준으로 선정.

Raw samples: [SAMPLES.csv](SAMPLES.csv) (`PERF-010 / scheduler-comparison`).

## Asset review — 2026-12-05 KST

기존 assets의 SVG 4개와 PNG 1개를 모두 직접 읽고 렌더링하여 검사했다. `PERF-006.svg`와 `performance-history.svg`는 SAMPLES.csv의 41-case historical batch를 요약하며 현재 81-case 성능으로 재해석하지 않는다. `PERF-011.svg`는 기존 사용자 보고 override batch와 일치하므로 유지한다.

기존 [fixture-scoping SVG](assets/historical/fixture-scoping-perf008.svg)는 Calendar/Stdio 41 cases와 연결 6회를 설명하므로 historical로 이동하고 시제를 정정했다. 현재 구조도는 Exception 4 / Measurement 6 / unit 30 cases 및 fixture별 네 group을 포함하도록 직접 SVG로 다시 작성했다.

[기존 conceptual PNG](assets/historical/fixture-scoping-structure.png)는 변경 없이 보존했다. 행 1–2/3/5–8은 과거 scope 전환의 개념도이며 Test 1–5는 실제 테스트 개수/배치를 나타내지 않는다. 마지막 행의 공유 start/stop과 reset/restore는 mutable subset의 개념이며 모든 테스트가 한 세션을 공유한다는 뜻이 아니다. 현재 README의 구조 설명에서는 중복·오해를 피하기 위해 참조를 제거했다.

## PERF-009 — Separate integration-only TB-001 baseline

기존 [원본 로그](logs/PERF-009/TB-001-baseline-20261205T125209Z-87hFU4.log)를 직접 확인했다. 2026-12-05 21:52:09–21:55:10 KST, HEAD `559d89cc989660c951053cb4eb06e71616a45116`, pytest 9.2.0 / xdist 3.8.0 / AnyIO 4.16.0 / mcp 2.3.0. `tests/integration -m integration`, 51 passed, scheduler load, workers 0→2→3; 각 warm-up 1회 및 본 측정 5회. 15/15 측정 성공. 이 로그는 위 81-case scheduler sweep/compatibility failure의 원본이 아니며 CSV의 해당 60행과 혼합하지 않는다. 개별 값은 `integration-baseline-log` batch로 추가 보존했다. 원본에 source hash 전후 비교는 없어 byte-level 동일성은 미입증이다.

PERF-009/010/011의 전체 테스트 sweep/repeat 및 보고된 3-worker verbose trace 원본은 현재 저장소에서 찾지 못했다. CSV 정규화 기록은 native WSL 접근으로 복원했으며 출처·누락·원본과의 차이를 각 파일에 표시했다. 기존 PERF-009 integration 로그는 덮어쓰지 않았다.

| Workers / load | n | Mean (s) | Median (s) | Sample SD (s) | Min–Max (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 | 5 | 11.364 | 11.40 | 0.113 | 11.24–11.49 |
| 2 | 5 | 8.560 | 8.53 | 0.048 | 8.52–8.63 |
| 3 | 5 | 7.136 | 7.14 | 0.053 | 7.06–7.19 |
