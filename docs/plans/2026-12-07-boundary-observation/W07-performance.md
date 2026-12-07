# W07: 변경 전후 측정과 설정 채택 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 변경 전 자료를 확보하고 실제 호출 지연·저장 비용을 비교해 초기값을 결정한다.
**Architecture:** SDK workload는 같게 유지하고 endpoint/DB 차이는 lab adapter로 처리한다. Writer·CAS·query·pytest는 각각 측정한다.
**Tech Stack:** WSL native Linux filesystem, CPython 3.15t, uv, ASV 0.6.6, SQLite WAL, pytest/xdist, FastMCP 4.2.7, W04 JCS/Zstd.
**Spec:** [ADR 0001](../../adr/0001-boundary-policy-and-incremental-delivery.md), [writer](../../adr/0004-bounded-observation-writer.md), [CAS](../../adr/0005-opt-in-request-cas.md), [query](../../adr/0006-observation-query-and-bounded-expansion.md), [공통 계획](README.md), [기존 ASV 실행 절차](../../../lab/performance/benchmarks/README.md).

## Global Constraints

- W00은 **W01 전**에 실행한다. 제품 기준 `71c835aa0414efe40afdcf46525e9a1cd17a72ee`, docs-only commit, harness SHA를 구분한다.
- 합성 입력·임시 DB·새 results 경로를 사용한다. Smoke/정식 실행, 실패·skip, 기존 archive를 구분한다.
- Batch 64, 100ms, 처리 중 포함 1024 events/8MiB, busy 50ms, startup/전체 shutdown 각 2s가 초기값이다. W04/W05의 capture/query 제한을 따른다.
- 정밀 count는 lab trial에서 검증한다. 유실 증가로 얻은 latency 감소를 동일 성공량의 개선으로 채택하지 않는다.

## Review Focus

| 잘못된 비교 또는 입력 | 실패를 드러내는 task |
| --- | --- |
| 다른 wheel/benchmark/FS에서 실행하거나 기존 결과에 쓰기 | W00.1의 source·경로·manifest 검사 |
| 잘못된 endpoint나 오류 응답을 성공 처리해 latency가 짧아짐 | W00.2의 실제 SDK 응답과 두 code cohort |
| queue 포화/미완료 호출을 처리량에 포함하거나 WAL 삭제 이후만 크기 측정 | W07.1의 독립 DB 집계, file size 두 시점, 유실 신호 |
| 같은 payload 중복·압축 폭증·큰 항목 생략으로 잘못된 비용 이득 | W07.2의 codec 검증·복원·dedup·고정 page oracle |
| 테스트명이 같은데 선택 작업·optional engine이 다르거나 작은 분포의 tail을 일반화 | W07.3의 node/작업 manifest, 원시 samples와 n |

---

## Task W00.1 — 기존 ASV 원본과 pytest 단계별 baseline

**Files:** Modify `lab/performance/benchmarks/README.md`. ASV config는 `lab/performance/asv.conf.jsonc`, suite는 인접 `benchmarks/{sqlite_writer,catalog_reads,integration_tests}.py`다.

**Interfaces:** Trial manifest에 `source_sha,harness_sha,workload_id,argv,FS,machine,env,samples,counts`와 파일 SHA256을 쓴다. 기존 integration suite의 ASV_COMMIT/checkout clean HEAD, sys.prefix·installed package origin 검사를 신규 suite에도 적용한다.

- [ ] **1. 출발점을 확인한다.** 저장소 루트에서 `git status --short`, `git rev-parse HEAD`, `git diff --exit-code 71c835aa HEAD -- src pyproject.toml uv.lock lab/performance/benchmarks`. `uname -a`, `findmnt -T .`, `lscpu`, CPU governor/core, uv·Python/free-thread·SQLite·optional engine 버전, lock/config hash와 실제 ASV env 패키지 목록을 기록한다.
- [ ] **2. 매 smoke/정식 run마다 아래 블록을 실행한다.** 고유 config를 원본 옆에 생성해 `repo=../..`, `benchmark_dir=benchmarks`를 보존한다.

```bash
set -eu
BASE=71c835aa0414efe40afdcf46525e9a1cd17a72ee
mkdir -p lab/performance/.asv/runs
RUN_DIR=$(mktemp -d --tmpdir="$(realpath lab/performance/.asv/runs)" trial-XXXXXXXX)
CFG=$(mktemp --suffix=.json lab/performance/asv-trial-XXXXXXXX)
uv run --locked python - "$RUN_DIR" "$CFG" <<'PY'
import json, pathlib, sys
out, cfg = map(pathlib.Path, sys.argv[1:])
data = json.loads((cfg.parent / "asv.conf.jsonc").read_text())
for key, leaf in (("env_dir","env"),("results_dir","results"),("html_dir","html")):
    data[key] = str(out / leaf)
cfg.write_text(json.dumps(data, indent=2) + "\n")
(out / "asv-config.json").write_bytes(cfg.read_bytes())
PY
ASV=(uv run --locked --group benchmark asv)
# 현재 호스트 machine 정보가 아직 등록되지 않았을 때만 실행한다.
"${ASV[@]}" machine --yes --config "$CFG"
```

동일 shell의 CFG/RUN_DIR를 사용한다. 실제 machine 정보를 확인하고 종료 시 이번 임시 config만 삭제한다. Results는 `lab/performance/archive/runs/<run_id>/`에 복사하고 SHA256을 재검증해 보고서에서 참조한다. 기존 archive는 덮어쓰지 않는다.

- [ ] **3. 수집한다.** `"${ASV[@]}" check --config "$CFG"`. 아래 ASV 명령의 `--record-samples`를 `--quick --dry-run`으로 바꿔 smoke 후 **새 run**에서 정식 실행한다. uv/3.15t, FastMCP 4.2.7, pytest 9.1.1, xdist 3.8.0, no-deps wheel/pip check를 유지한다. W04부터 matrix에 rfc8785 0.1.4가 필요하다.

```bash
"${ASV[@]}" run --config "$CFG" --record-samples --show-stderr \
  --bench 'sqlite_writer|catalog_reads|integration_tests' "${BASE}^!"
uv run --locked pytest -q --collect-only -n 0 -m integration tests > "$RUN_DIR/nodes.txt"
uv run --locked pytest -n 0 -m integration tests --durations=0 --durations-min=0 -ra > "$RUN_DIR/pytest-phases.txt"
```

기존 SQLite workload는 seed 1000, 400 calls, 128자의 x, burst/2ms, 20회당 1 query, v2 pair/private SQL이다. 이 suite 정의와 결과를 함께 보존한다.

- [ ] **4. 검증·커밋한다.** Params·sample 수·exit·skips·선택 node를 확인한다. Dry-run만 완료했다면 정식 baseline은 미확보다. Pytest setup/call/teardown과 제품 duration_ns를 분리한다. 테스트 본문에서 서버를 시작하면 call 구간에 잡힌다. `docs: record pre-change benchmark procedure`.

## Task W00.2 — 공통 SDK workload의 선행 실측

**Files:** Create `lab/performance/benchmarks/{_observation_trial,observation_writer}.py`, `lab/performance/observation_trial.py`(thin CLI). 공통 driver를 benchmark_dir 안에 둬 ASV가 복사한 suite에서도 relative import로 찾게 한다. CLI는 같은 driver를 사용한다. W00은 v2, W07.1은 v3 판독을 추가한다.

**Interfaces:** `sdk_trial(db:Path,*,surface:str,schema:str,count:int,interval_s:float)->dict` async. CLI `sdk --surface legacy|strict --schema v2|v3 --load burst|paced --output PATH`(신규 JSON). ASV `observation_writer.SDKRequests.track_committed_per_second(load)`는 실제 표면/버전을 확인해 같은 driver를 호출한다. DB 버전만으로 endpoint를 추정하지 않는다.

- [ ] **1. RED를 확인한다.** `calendar.compute.nth_weekday_of_month`에 `{"year":2026,"month":12,"ordinal":2,"weekday":"wednesday"}`를 400회, 매 20번째는 ordinal=0으로 보낸다. 380개는 `{"date":"2026-12-09"}`, 20개는 isError와 `{"error":"invalid_args"}`여야 한다. 존재하지 않는 TID를 주입하면 oracle이 실패하고 유효 metrics는 게시되지 않아야 한다.
- [ ] **2. Driver를 완성한다.** 임시 DB, `sys.executable -m utility_mcp.server`, SDK ClientSession을 사용한다. Legacy는 exec_read_tool, strict는 W01 READ endpoint다. 별도 서버에서 유효 호출 1000개를 seed·정상 종료하고 저장 개수를 확인한다. V2 자식 env의 `UTILITY_MCP_RUN_ID`를 seed/측정별 고유값으로 지정하고 v3는 새 server ID로 구분한다. 초기화·tools/list 후 각 call의 응답 wall ns를 수집한다. Concurrency 1, burst 무대기, paced 응답 뒤 2ms다.
- [ ] **3. GREEN과 원본을 확보한다.** `uv run --locked python lab/performance/observation_trial.py sdk --surface legacy --schema v2 --load burst --output "$RUN_DIR/sdk-burst.json"`와 paced의 신규 파일을 실행한다. 정상 저부하에서 380/20 영속화와 FK 무결성을 확인한다. `bench: capture shared SDK workload` 커밋 후 W00.1 명령의 selector를 `observation_writer.SDKRequests`로 바꿔 **BASE wheel**에서 정식 측정한다.
- [ ] **4. 중간값을 수집한다.** W01 후 strict+v2, W03/W04 전후 임시 store, W05 후 strict+v3, W06 전후 pytest를 측정한다. W07.1/2의 필요한 lab driver와 oracle은 해당 변경 시점에 먼저 적용한다. 과거 mixed/split matrix는 BASE에 고정한다. W05에서 v2 sqlite_writer와 private Measurement를 active discovery에서 퇴역시킨다.

## Task W07.1 — 완료 writer의 처리량·유실과 종료 비용

**Files:** Extend `benchmarks/{_observation_trial,observation_writer}.py`, `observation_trial.py`. W03 recorder·W02 store와 W05 stdio를 사용한다.

**Interfaces:** `writer_trial(load: str, options: RecorderOptions) -> dict`; `observation_writer.CompletedWriter.track_committed_per_second(load)`; `observation_trial.py writer --load burst|paced|saturated --output PATH`. Capture-off 고정 synthetic events의 ID·전송 monotonic time은 driver가 소유한다.

- [ ] **1. RED를 확인한다.** Writer gate로 첫 event를 in-flight에 두고 limit=1에서 두 번째를 낸다. Attempted를 committed로 집계하면 독립 DB 행 수와 달라야 한다. 정상 trial은 전량/FK, 포화 trial은 실제 거절·유실 witness·기존 행 보존·후속 batch 성공을 검사한다.
- [ ] **2. 집계한다.** V3 완료행, v2의 join된 response만 센다. Attempted/accepted(확인 가능 시)/committed/응답 성공·오류를 분리한다. 정상 처리량=committed/(첫 제출부터 close까지 초), latency=nearest-rank p50/p95/p99+n. Commit 관찰이 전원 장애 durability 증명은 아니다. SDK wall과 DB duration_ns를 구분한다. 별도 visibility polling은 ID·주기·오차를 기록한다. Close와 stdio EOF→exit는 따로 측정하며 강제 종료는 실패다.
- [ ] **3. GREEN을 확인한다.** `uv run --locked python lab/performance/observation_trial.py writer --load saturated --output "$RUN_DIR/saturation.json"`와 두 정상 load. Main/WAL bytes를 seed 직후, 부하 직후(reader 열린 상태), drain·checkpoint 후 같은 시점별로 기록한다. 없는 sidecar=0, page_size/count, freelist, WAL/synchronous, checkpoint 결과를 동반한다.
- [ ] **4. 커밋한다.** `bench: measure completed writer admission and committed outcomes`. 외부 gate가 추가된 saturation 진단을 기본 설정 처리량 행에 섞지 않는다.

## Task W07.2 — CAS와 제한된 query 비용

**Files:** Create `lab/performance/benchmarks/request_payloads.py`, `lab/performance/benchmarks/observation_query.py`; Extend `benchmarks/_observation_trial.py`, `observation_trial.py`. W04의 `capture_received_args/encode_payload/decode_payload`, W05의 `ObservationQuery.read`를 사용한다.

**Interfaces:** `payload_trial(kind: str) -> dict`, `query_trial(include: str) -> dict`; CLI `payload --kind repeat|unique|oversize --output PATH`, `query --include none|server|payload|both --output PATH`. ASV names `request_payloads.Capture.track_cpu_ns_per_call(kind)`, `observation_query.Expansion.track_p95_ms(include)`.

- [ ] **1. RED를 확인한다.** 동일 허용 args 400회의 FK 400개/CAS 1개, 서로 다른 args 400개의 digest 400개, capture-off의 NULL FK를 검사한다. 정상 corpus 한 body를 손상시키면 성공 decode oracle은 실패하고 query omitted에 해당 ID가 남아야 한다.
- [ ] **2. 비용을 산출한다.** 고정 seed의 compressible/incompressible 자료에서 실제 JCS 길이 127/128/129B, 3968/4096B 주변, 40KiB 전후를 기록한다. JCS snapshot과 hash/codec CPU는 각각 thread_time_ns로 측정한다. Raw/JCS/stored bytes, hash-only, 참조 수/서로 다른 ID를 계산한다. 별도 메모리 trial에서 tracemalloc peak와 native Zstd 포함 fresh child 최대 RSS/빈 child 기준값을 수집한다.
- [ ] **3. GREEN을 확인한다.** 고정 page에서 네 include의 observations/next_cursor가 같고 ID별 dedup·hash-only·손상/초과 사유·UTF-8 budget이 맞아야 한다. 양쪽 gate를 연 lab에서 p50/p95/p99+n, response bytes, omitted 수를 측정한다. `uv run --locked python lab/performance/observation_trial.py query --include both --output "$RUN_DIR/query.json"`와 `payload --kind repeat`를 별도 파일로 실행한다. V2 미지원은 N/A다.
- [ ] **4. 커밋한다.** `bench: measure request capture and query expansion costs`.

## Task W07.3 — 동일 환경 재실행과 초기값 채택

**Files:** Update `lab/performance/benchmarks/README.md`; Create `lab/performance/reports/2026-12-07-boundary-observation.md`. 실제 측정일, raw archive/해시를 명시한다.

**Interfaces:** W00 manifest와 각 trial의 raw 벡터를 `(workload_id,harness_sha,environment,params)`로 대응시켜 source SHA별 표를 만든다.

- [ ] **1. 수집을 검증한다.** `uv run --locked ruff check lab/performance/observation_trial.py lab/performance/benchmarks`, `"${ASV[@]}" check --config "$CFG"`. 모든 신규 suite/공통 driver의 v3 import는 해당 setup/trial 내부 또는 TYPE_CHECKING에만 둔다(평가 시점 annotation 포함). BASE wheel에서 SDK selector를 실제 실행한다. 지원 대상의 skip/NotImplementedError는 실패다.
- [ ] **2. 정식 실행한다.** W00의 quick/dry-run smoke 뒤 각 SHA·suite에 고유 run을 만든다. 같은 W07 harness/config/실제 dependency 버전을 사용한다.

```bash
TARGET=$(git rev-parse HEAD)                 # 구 버전 비교 run에서는 TARGET=$BASE
"${ASV[@]}" run --config "$CFG" --record-samples --show-stderr \
  --bench 'observation_writer.SDKRequests' "${TARGET}^!"
# 별도 신규 run, target은 신버전 HEAD
"${ASV[@]}" run --config "$CFG" --record-samples --show-stderr \
  --bench 'observation_writer.CompletedWriter|request_payloads|observation_query|integration_tests' 'HEAD^!'
```

각 workload/load별 독립 SDK trial을 양쪽 5회씩 돌려 보존한다. 구/신 순서는 교대로 뒤집고 CLI의 신규 JSON 1개/trial에 raw ns/count vectors를 남긴다. ASV tracking scalar와 원시 벡터는 별도 산출물이다. W00 대비 환경 drift를 보고한다.

- [ ] **3. pytest를 판독한다.** W00 serial 명령과 ASV workers 2/3/4/5, loadgroup/loadscope, repeat 7을 반복한다. Node·fixture·assertion·skip이 같거나 정책과 실제 작업이 동등함을 검증한 rename만 개별 비교한다. 나머지는 선택 suite 전체 비용으로 보고한다.
- [ ] **4. 채택한다.** 같은 workload에서 batch 32/64/128, interval 50/100ms를 한 변수씩 바꾼다. 무결성·유실·종료/권한 제한과 성공량을 보존하고 차이가 반복 산포보다 일관되면 조정한다. 불확실하면 초기값을 유지한다. 조정 시 W03–W05 unit/O01–03/R01과 정식 기본값 trial을 재실행한다. `perf: document observation defaults and tradeoffs`.

## W07 완료 gate

변경 전 자료·비교 가능한 구/신 SDK 결과·신기능 비용·성공량·pytest workload 차이·raw 자료·초기값 결정을 연결한다. 계획 작성 중 pytest·ASV·trial은 실행하지 않았다.
