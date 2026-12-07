# RF-01-CONC-P01 — Tool-aware Concurrency PoC

- 날짜: 2026-12-08 (Asia/Seoul)
- 성격: 독립적인 lab/test-only 실험, **non-adoption**. 제품 mainline은 inline을 유지한다.
- 기준: `63bdcfc761742158a639a64d79a66b4cf5a3ac1c`
- 정식 측정 candidate: `04c70c19f4be113ce6bc48e493bdf0c873b3d8b2`
- [사전 명세](../../../docs/superpowers/specs/2026-12-08-rf01-concurrency-poc-design.md), [계획](../../../docs/superpowers/plans/2026-12-08-rf01-concurrency-poc.md)

## 판정

**독립 mixed workload의 개선 가능성은 지지됐고, 전체 실용 가정은 판정 보류다.**
B2/B0의 paired 처리량 중앙값은 +31.6%, p95는 -27.9%였다.
직렬 Calendar p95의 회귀 예산 통과를 확정하지 못했다. B2/B1의 추가 처리량·p95 우위도 불충분하다.
성능 목표를 맞추기 위한 사후 threshold 변경이나 추가 trial 선택은 하지 않았다.

| 가설 | 결과 | 범위 |
| --- | --- | --- |
| 독립 domain의 실제 handler overlap과 같은 domain 배제 | 지지 | Event-controlled 실제 Catalog handler; 측정된 domain/cap 검사 |
| B2의 native/AnyIO/deadline 취소 중 실제 worker 자원 소유 | 지지 | 실행 중/대기 중/child 시작 전/반복 native 취소, 실제 metadata timeout 및 파일 결과 |
| mixed cap2/width4의 +15% 처리량 또는 -15% p95 | 지지 | 아래 paired bootstrap 구간 |
| 직렬 p95 +5% 이내, dense 처리량 -5% 이내, RSS +20% 이내를 함께 만족 | 불충분 | 직렬 p95 구간이 허용 경계를 가로지름 |
| domain-aware 정책 자체가 B1보다 더 빠름 | 불충분 | B2/B1 구간이 1을 포함 |
| native thread offload만으로 취소 중 cap 수명 보장 | 반증 | B1 native cancellation 때 worker 미완료·token 0 |
| Trail 두 scope의 세대 일관성 | 반증 | 실제 Trail 0.30.5 출력으로 `KeyError('a.py')` |
| 실패 publication이 이전 상태를 보존 | 반증(주입 반례) | 실제 build 뒤 post-publication freshness 실패 주입 |
| Native 병렬 snapshot search, cross-provider 쓰기, Git/CLI/binding, loop 전체 강제 취소·hung worker 종료 | 미실행/NOT_VERIFIED | 채택 근거로 사용하지 않음 |

## 실험 경계와 동등 조건

B0는 기존 동기 inline 실행을 유지한 instrumented control이다. B1은 native FastMCP
`FunctionTool.run_in_thread=True`와 동일 fixture domain Lock을 사용한다.
B1의 별도 표준 CapacityLimiter는 `super().run()` 전체(검증·변환 포함)를 제한한다.
worker 내부 domain Lock 대기도 해당 cap을 점유한다.
B2는 async endpoint에서 canonical TID/활성/권한/world/schema를 확인하고 domain→worker 순서로
admit한다. queue 이후와 실제 Catalog 실행에서도 활성·정책 검증을 수행한다.
Calendar는 짧은 inline, Symbols 4개는 exclusive 1(기존 PythonSymbols Lock 유지),
Measurement query는 exclusive 1이다. opt-in Native는 별도 read-only fixture에서 exclusive 1이다.
미분류 provider는 병렬화하지 않는다. 기존 네 endpoint·alias·legacy 권한/오류/schema를 보존했다.

현재 main의 기본 factory는 Calendar+Measurement 2개이며 symbol_root profile은 6개다.
Native profile은 11개다. 운영 서비스의 활성화 파일/DB는 조회·변경하지 않았다.
Git provider는 이 기준 tree에 없다. 기존 dirty branch의 구현을 가져오지 않았다.

동일 source/lock/interpreter/fixture/검증 oracle/관측으로 B0/B1/B2를 같은 호스트에서 비교했다.
각 trial의 mode·cap 순서는 seed 6101로 고정해 섞었다. 같은 trial의 workload 순서는 동일하다.
주 판정은 mixed/cap2/client width4다. mixed는 search/query(limit100)/Calendar round-robin으로
256개 중 86/85/85개다. cap1/2/4/8 탐색은 mixed, 다른 workload는 cap2에서 width1/2/4/8이다.
Native sparse/dense는 별도 opt-in 세션이다.

75세션, 660 trial-cell, 조건당 5 trial × 256 measured calls이며 각 cell 앞에 warmup 16개를 뒀다.
측정 호출 168,960개, warmup 포함 RPC 179,520개, 독립 seed 9,600개다.
종료 뒤 DB에서 **189,120개의 완료 pair**, FK 위반 0, 정상 부하 관측 유실 0을 확인했다.
latency raw vector·response bytes·phase·CPU/RSS와 호출 수를 보존했다.
p99는 trial당 256개에서 약 3개의 tail 관측에 의존한다. 신뢰할 수 있는 tail SLO 증명은 아니다.

CPython 3.15.2 free-threaded/GIL disabled, FastMCP 4.2.7, AnyIO 4.16.0, MCP 2.3.0,
ASV 0.6.6; Intel i7-12650H, WSL2 Linux 6.18.58.1.
source는 Windows v9fs mount, fixture/DB는 Linux tmpfs다. 외부 host 부하·governor·page cache는 통제하지 않았다.
Python 관리 interpreter의 실험 시작 이후 새 stdlib pyc는 관측되지 않았다.
HOME/XDG/uv/ASV/TMP/DB/fixture 경로는 실험 전용이다.

## 정식 stdio 결과

다음은 조건별 독립 중앙값이다. 판정 ratio는 **각 trial의 candidate/base ratio 5개의 중앙값**이다.
독립 중앙값 둘을 나눈 값과 같지 않을 수 있다.

| primary mixed / cap2 / width4 | 처리량 calls/s | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| B0 | 235.34 | 15.038 | 20.091 | 21.723 |
| B1 | 309.20 | 9.426 | 14.752 | 16.111 |
| B2 | 327.76 | 8.873 | 13.301 | 14.838 |

구간은 trial-paired ratio를 10,000회 재표집한 median의 percentile 95% bootstrap이다.
n=5의 작은 표본이고, host 변동과 cell 내부 상관을 완전히 설명하지 않는다.
탐색 cap을 유리한 primary cell로 교체하지 않았다.

| B2/B0 gate | paired ratio [95% 구간] | 사전 기준 | 판정 |
| --- | ---: | --- | --- |
| mixed 처리량 | 1.316 [1.234, 1.635] | 하한 ≥ 1.15 | 지지 |
| mixed p95 | 0.721 [0.539, 0.802] | 상한 ≤ 0.85 | 지지 |
| Calendar serial p95 | 1.808 [0.569, 1.954] | 상한 ≤ 1.05 | 불충분 |
| Native dense 처리량 | 1.167 [1.069, 1.208] | 하한 ≥ 0.95 | 통과 |
| primary 세션 peak RSS | 0.971 [0.947, 1.075] | 상한 ≤ 1.20 | 통과 |

직렬 Calendar p95 paired ratio 중앙값은 1.808이다. 구간 0.569–1.954는 +5% 허용치를
가로지른다. 점추정치를 무시하지 않으면서도 확정된 회귀로 오분류하지 않아 전체 실용 판정을 보류했다.
dense guard는 width4 범위다. 사전 명세의 dense width 표현이 충분히 명확하지 않았다는 제한을 남기며,
다른 width까지 통과했다고 표현하지 않는다. 모든 width 결과는 raw/analysis에 공개한다.

| B2/B1 primary | paired ratio [95% 구간] |
| --- | ---: |
| 처리량 | 0.977 [0.938, 1.239] |
| p95 | 1.005 [0.712, 1.063] |
| 세션 peak RSS | 0.989 [0.921, 1.040] |

B1도 B0 대비 mixed 처리량 개선을 보였다. 따라서 이번 결과만으로 B2의 성능 향상을
domain-aware admission 고유의 효과로 분리할 수 없다. B2의 추가 근거는 도구별 배치와
취소 중 resource ownership을 명시적으로 검증했다는 데 있다.

### Phase와 자원

동일 크기의 phase record를 모든 mode에 사용했다. queue/admission은 요청 진입부터
admission 시점까지이며 B0/B1에서는 실제 handler 진입으로 잡힌다. B2는 worker 이전 admission을 기록한다.
serialization은 application JSON/모델 준비 비용이다. MCP transport encoding을 따로 측정한 값은 아니다.

| primary 중앙값 | queue/admission p95 ms | handler p95 ms | app serialization p95 ms | 서버 CPU s/cell | sampled RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| B0 | 0.845 | 2.853 | 0.176 | 1.180 | 136.4 |
| B1 | 5.487 | 3.799 | 0.201 | 1.310 | 148.3 |
| B2 | 2.240 | 3.070 | 0.198 | 1.260 | 147.0 |

위 phase는 병렬 구간이므로 단순 합으로 end-to-end latency를 만들지 않는다.
CPU cell 값은 Linux scheduler tick 차이, sampled CPU/RSS는 약 10ms 주기다.
짧은 spike를 놓칠 수 있다. RSS gate는 kernel의 세션 high-water mark(시작·warmup·drain 포함,
trace 파일 게시 전)를 사용했다. client latency는 response parsing까지이고 throughput wall에는
검증 oracle/SDK result 재직렬화도 포함된다. response bytes는 `model_dump_json().encode()` 길이이며
JSON-RPC framing을 포함한 wire byte 수가 아니다. client CPU의 별도 분해는 수행하지 않았다.


### 세션 peak와 응답 크기

cap2 non-Native 세션 전체 peak에는 width1/2/4/8 workload가 포함된다. CPU/응답 크기는 primary cell이다.

| Mode | in-flight peak 범위 | 실제 tool worker peak 범위 | handler peak 범위 | sampled CPU peak cores 중앙값 | 응답 KiB/call 중앙값 |
| --- | ---: | ---: | ---: | ---: | ---: |
| B0 | 1–1 | 0–0 | 1–1 | 1.96 | 26.39 |
| B1 | 7–8 | 2–2 | 2–2 | 2.92 | 26.39 |
| B2 | 7–8 | 2–2 | 3–3 | 2.94 | 26.39 |

## ASV single-call overhead

기존 `benchmarks/` discovery를 유지하고 별도 opt-in lab profile로 동일 existing interpreter를 사용했다.
기존 run_asv.py/fixed baseline·target profile을 변경하지 않았다.
정식 1개 function × 21 parameter 조합, 조합당 25 samples(5 rounds×5 repeats), number16이다.
모든 값은 finite이고 raw median·표본 수를 재검증했다.
ASV는 이 환경에서 sample의 16개 호출 사이에 setup을 다시 실행했다고 명시했다.
아래는 fresh fixture의 단일 호출 경계이며, persistent stdio 세션과 비용 경계가 다르다.
서로 다른 경계를 빼서 순수 내부 component 비용이라고 해석하지 않는다.

| 경계 | B0 μs [Q25,Q75] | B1 μs [Q25,Q75] | B2 μs [Q25,Q75] |
| --- | ---: | ---: | ---: |
| direct | 19.0 [18.1,20.0] | 28.3 [25.5,40.1] | 18.3 [17.1,20.3] |
| catalog | 79.4 [75.2,89.1] | 108.5 [101.6,119.3] | 83.2 [76.3,90.2] |
| dispatch | 97.1 [93.2,102.7] | 141.8 [134.1,164.4] | 108.4 [97.0,136.5] |
| serialization | 19.5 [19.0,21.3] | 29.9 [28.7,32.3] | 19.8 [17.9,22.6] |
| observation | 153.8 [143.5,166.4] | 206.9 [200.5,226.4] | 150.7 [142.9,158.2] |
| calendar_endpoint | 781.8 [717.6,919.3] | 2045.7 [1596.9,2386.3] | 784.6 [758.5,826.3] |
| symbols_endpoint | 1443.6 [845.6,1838.9] | 2037.2 [1546.3,2599.2] | 2488.1 [1871.6,2791.8] |

Calendar의 inline B2 경계는 B0와 비슷했고, Symbols 단일 호출의 offload 경계에는 비용이 있었다.
이 ASV 중앙값으로 stdio의 serial p95 예산을 대체하지 않는다.

정식 source는 candidate 04c70c1에 고정했다. 측정 후 기존 runner가 helper 없이 복사한
snapshot에서도 discovery를 유지하도록 **untimed setup opt-in guard/lazy import만** 보완했다.
timed method AST 동일을 검사했고, helper-absent snapshot opt-out과 opt-in smoke를 검증했다.
측정된 원본 benchmark source와 metadata는 별도로 보존한다. 최종 artifact commit을
정식 측정 SHA로 소급 표시하지 않는다.

## 결정론적 correctness와 negative control

- 독립 handler overlap, 동일 domain 1, worker cap1/2/4/8, alias/canonical/legacy 권한·schema,
  거절 전 handler 미호출과 허용 positive control, queued activation 변경을 검증했다.
- native 반복 취소, AnyIO scope/deadline, queued 취소, child 시작 전 취소를 검증했다.
  실제 worker 종료 전 domain/token을 유지하고 task completion으로 outstanding 예약을 반환한다.
- 정식 성능 표본과 별도로 실제 stdio B0/B1/B2에서 129 RPC의 read/write 경쟁을 검증했다.
  각 mode의 writer 동시성 1/2/4/8, alias/legacy, 한 성공·나머지 stale, 읽기 snapshot,
  전체 bytes/digest/replay/inode 및 의도한 오류를 DB 완료 pair와 대조했다.
- 실제 Symbols의 bytes/digest/replay/inode, Event로 제어한 read/write, legacy/write endpoint의
  두 writer 경쟁(한 성공·한 stale)을 확인했다.
- 실제 FastMCP metadata timeout은 MCPError -32000을 냈지만 변경은 완료됐다.
  token은 완료까지 유지됐고 같은 request의 replay는 기존 receipt/inode를 보존했다.
  timeout은 변경 rollback이나 synchronous worker 강제 중지를 의미하지 않는다.
- 일반 오류·non-finite serialization·observer submission 실패 격리와 정상 writer drain,
  작은 admission limit 포화·회복을 확인했다.
- B1 native primitive와 최종 NativeBoundedTool wrapper 모두 caller가 끝났을 때 worker가 미완료이고 token은 0이었다.
  B1의 정상 부하 성능과 취소 안전성을 분리한다.
- Trail wrapper는 처음에 temp workspace를 거부했다. 설치된 같은 0.30.5 package의 실제
  Node entrypoint를 자격증명 없는 whitelist 환경에서 실행해 `KeyError('a.py')`를 재현했다.
  실제 build 뒤 freshness 실패를 주입하면 graph/versions publication이 바뀐 채 남았고,
  두 파일 bytes는 보존됐다. Trail 병렬 안전성은 NOT_VERIFIED로 유지하고 이번 PoC에서 고치지 않았다.

## 실패·제한·후속 채택 조건

첫 formal 시도(a4c4eca)는 AnyIO default limiter를 cap1로 바꿔 stdio stdin worker가
유일 token을 점유하면서 stdout 응답이 막혔다. 본 실험 child만 식별 후 종료했고 초기 자료
전체를 무효화했다. `evidence/matrix/`는 성능 근거가 아니다.
교정 뒤 all-cap smoke 15세션과 새 정식 75세션을 수행했다. 원인·exit1·무효 source를 남겼다.

현재 결과는 fixture와 명시된 domain에 한정된다. Native와 Symbols가 같은 workspace를
변경하는 cross-provider 경쟁, 실제 operator workload 분포, client/agent의 호출 계획,
loop 전체 강제 취소, 종료하지 않는 worker의 bounded shutdown은 미검증이다.
실제 stdio SDK context와 close/drain marker를 확인했지만 SDK가 child별 exit code를
별도 노출하지 않아 이를 개별 exit0 목록으로 표현하지 않는다. 최상위 측정/ASV 명령 exit는 보존했다.

채택을 검토하려면 직렬 p95의 큰 변동을 설명하고 새 사전등록 반복으로 회귀 budget을 확인해야 한다.
B1을 안전하게 보강한 control과 B2를 비교하고, domain을 TID 이름뿐 아니라 shared state/workspace
의존성에 맞춰 검토해야 한다. Trail 세대와 실패 publication은 별도 과제로 검증해야 한다.
payload/queue의 byte budget과 worker/DI/종료 수명주기도 별도 계약이 필요하다.

Deferred minor: manifest.py는 RF01_OUTPUT override를 따르지 않고 기본 evidence/에 기록한다.
이번 기본 manifest는 유효하다. 다른 output 경로로 재현할 때 기본 manifest도 함께 수집해야 한다.

## 검증·격리·provenance

- 기준 product `src/tests/config.toml/pyproject.toml/uv.lock/.python-version` diff 0.
- baseline pytest: 287 passed, 6 skipped. PoC 25개 포함 전체: **312 passed, 6 skipped**.
  skips는 미설정 optional engine/binding이다.
- lint/format, ASV check/smoke/formal, raw integrity 분석, 실제 timeout 검사 exit0.
- Context7 FastMCP 4.2.7은 current docs fallback이었다. exact tag FunctionTool/DI/async helper와
  AnyIO worker/limiter, ASV run 모듈 6개의 설치 bytes가 tagged source와 모두 일치했다.
- 기존 controller의 HEAD/branch/main/index entries는 시작과 같다.
  다만 2026-12-08 02:30 KST 종료 snapshot에서 외부의 git-best-a01.md·git-best-a02.md·git-best-a03.md 추가와 원본 run_asv.py 변경을 관측했다.
  이 작업은 해당 checkout을 수정·checkout·stash·reset하지 않았다. 측정은 독립 worktree의 고정 소스를 사용했다.
- 원격 main은 종료 점검에서도 63bdcfc7이었다. 로컬 main 440ab6b도 유지됐다.
- 독립 agent whole-branch/targeted reviewer는 최종 core에서 Critical/Important 결함을 찾지 못했다.
  reviewer는 성능 부하를 별도로 재실행하지 않았다.

## 재현과 증거

[실행 방법](README.md)의 새 RF01_ROOT/RF01_OUTPUT을 사용한다.
정확한 정식 source 재현은 measured candidate SHA의 독립 worktree에서 수행한다.

- [raw matrix와 순서](evidence/corrected/matrix/), [계산·모든 cell 요약](evidence/analysis.json)
- [B2/B1 paired 비교](evidence/b2-vs-b1.json)
- [ASV raw](evidence/corrected/asv-raw/), [ASV 요약](evidence/asv-summary.json), [명령·exit](evidence/corrected/asv-receipts.json)
- [before manifest](evidence/manifest-before.json), [after manifest](evidence/manifest-after.json)
- [설치/태그 검증](evidence/upstream-source.json), [초기/종료 비교](evidence/controller-comparison.json)
- [실제 stdio writer 행렬](evidence/stdio-correctness.json), [B1 wrapper 취소](evidence/b1-wrapper-cancellation.json)
- [실제 timeout·writer 경쟁](evidence/fastmcp-timeout.json), [Trail negative controls](evidence/trail-direct-controls.json)
- [초기 cap 교착](evidence/transport-cap-failure.json), [무효 초기 source](evidence/manifest-invalid-transport-cap.json)
- [snapshot 호환성](evidence/asv-discovery-compatibility.json), [정식 ASV source](evidence/measured-asv-source.py.txt)
- [전체 pytest](evidence/corrected-pytest.log), [correctness RED](evidence/native-red.log), [child 예약 RED](evidence/prestart-red.log)
