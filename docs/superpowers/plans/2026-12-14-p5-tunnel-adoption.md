# P5 HMR · 터널 경계 후속 검증 및 도입 판단 계획

- 작성: 2026-12-14 KST
- 상태: Proposed / 실험 미착수 / 제품 채택·운영 전환 HOLD
- 추적: [#17 P5 검증](https://github.com/ooMia/utility-mcp/issues/17), [#16 배포 경계](https://github.com/ooMia/utility-mcp/issues/16)
- 기준 제품: `d8c742cc3345a1de0941c5f97a22b3573a4e2d2f`
- 기준 LAB: `a1a5d78069caf6b8600fb9ca8f16ce9f0587d797` ([P5 결과](https://github.com/ooMia/utility-mcp/blob/a1a5d78069caf6b8600fb9ca8f16ce9f0587d797/lab/performance/reports/2026-12-13-p5-development-feedback.md), [실호스트 후속 계획](https://github.com/ooMia/utility-mcp/blob/a1a5d78069caf6b8600fb9ca8f16ce9f0587d797/docs/superpowers/plans/2026-12-13-p5-host-followup.md))

## 1. 목표와 현재 상태

질문은 HMR 구현 자체가 아니라, 실제 개발 피드백에서 재시작·재연결 비용과 가용성 손실을 충분히 줄일 수 있는지다. 사전 검증 후 자식 프로세스만 재시작하는 단순 대안과 비교하고, 실제 제품 적용에 추가되는 수명·권한·관측·배포 복잡성을 별도로 평가한다.

직접 stdio 파일럿은 신규 read 추가 1453.3→14.5ms, 필수 인자 변경 1439.9→11.8ms(각 6회 중앙값), 82/82 최종 시도 성공, HMR 40회에서 PID 1개와 initialize 1회, 계측 활성 완료 호출과 DB 결합 행 608/608 일치를 기록했다. 관련 회귀 테스트 73개 통과도 #17에 기록되어 있다. 이는 과거 LAB 결과이며 이번 상태 조회에서 재실행하지 않았다. 신뢰된 fixture 및 명시적 activation의 증거로서, 터널/호스트/실제 provider 비용과 무중단 보장은 포함하지 않는다. 별도 주입 반례 P0-1~3은 아직 해결 근거가 없다.

### 로컬–GitHub 대조 (12/14 17:21~17:23 KST 조회)

| 대상 | 확인 |
| --- | --- |
| main | 로컬과 원격 `d8c742c` 동일; 로컬 작업 트리는 dirty |
| lab/p5-feedback | 로컬 ref와 원격 `a1a5d78` 동일 |
| lab/rf01-concurrency-poc | 로컬 ref와 원격 `66fcc07` 동일; 원격 PR #5 Draft |
| codex/observer-adoption, codex/observer-availability | 로컬 main의 조상으로 각각 main보다 6/8 commits 뒤; 고유 커밋 0 |
| HMR 조사 문서 | 로컬 untracked 파일과 P5 원격 브랜치의 전체 텍스트 일치; 중복 게시 불필요 |
| 미게시 변경 | 운영 CLI·Compose·빌드·설정 예시, Observer UI 이력 이동·일부 UI 변경, lock, 호스트 도구 설정, 로컬 패치·관측 파일 등이 섞여 있음 |
| 작업 트리 접근 | 목록 도구 complete=false, blocked_count=6; 숨겨진 worktree의 상태와 미커밋 HMR 변경은 미확인 |
| 안전한 게시 | 확인한 기존 ref는 일치하거나 이미 main에 포함됨. 혼합 index와 보호 설정을 포함한 일괄 커밋/푸시 금지. 개별 후보는 명시적 diff·검증·서명 후 별도 topic branch로 게시 |

현재 제품 server.py는 시작 시 단일 Catalog를 생성한다. allowlist reload 통합 테스트와 새 handler/schema의 generation 교체를 구분한다. 기존 배포 후보는 HMR 실험과 병합하지 않는다.

## 2. 실험 경계와 대조군

| 경계 | 구현/실행 | 판정 범위 |
| --- | --- | --- |
| E0 직접 stdio | 기존 P5 Wire | 제품/SDK 및 후보 전환 비용 |
| E1 로컬 터널 | 실제 tunnel-client dev proxy + 격리 로컬 control plane + 같은 stdio LAB 서버 | 터널 전달·poll·세션 비용 포함; hosted 아님 |
| E2 독립 lifecycle | 실제 tunnel-client run + 독립 mock control plane 또는 격리 container | 터널과 자식의 독립 재시작, 연결·복구 |
| E3 실호스트 | 로컬 Codex 및 별도 승인된 격리 ChatGPT | 모델의 탐색·호출, UI/재연결, 사람의 작업 비용 |

대조군 R0=즉시 전체 터널 runtime 재기동, R1=사전 검증 후 전체 재기동, R2=즉시 stdio 자식만 교체, R3=사전 검증 후 자식만 교체, H0=같은 자식의 내부 Catalog 교체. E0에서는 기존 직접 stdio 재시작/HMR을 재현하고, E1에서는 R2/R3/H0의 실현 가능성과 차이를 우선 확인한다. R0/R1은 E2에서 control plane을 독립시켜 평가한다. 이미지 재빌드/배포 비용은 별도 대조군이다. 같은 PID·한 번의 initialize·같은 모델 대화를 각각 독립 판정한다. R2/R3를 구현할 수 없으면 이유와 지원 버전을 기록하고 임의 대체군을 같은 이름으로 표시하지 않는다.

## 3. 작업 패키지와 의존성

| ID | 선행 | 작업 및 완료 증거 |
| --- | --- | --- |
| TUN-P00 | 없음 | 실제 설치 binary 버전·SHA-256·CLI help 확인, env 격리, dev proxy 기동, 반환 mcp_url로 initialize·tools/list·내부 list_tools·고유 token read 성공, 프로세스/DB 분리 및 종료 검증. |
| HMR-P01 | 없음 | #17 P0-1~3 각각 RED→GREEN, 기존 관련 73개 회귀 범위 확인, 수정 전후 oracle 결과 보존. |
| TUN-P01 | P00, HMR-P01 | 기존 Wire의 transport/lifecycle/scenario/oracle 분리. 같은 시나리오 ID와 입력을 direct/tunnel에서 실행; 고정 네 공개 endpoint, 실제 내부 TID·schema·응답 검증. |
| TUN-P02 | TUN-P01 | R2/R3/H0, 정상 변경 및 불량 후보/복구. E2의 R0/R1은 별도 preflight 후 추가. 동일 입력·순서 균형화·시도별 trace·실패 분모 보존. |
| TUN-P03 | TUN-P01 | steady state 단일/동시 read, payload와 처리 비용 통제, direct/tunnel·관측 on/off 비교. |
| TUN-P04 | TUN-P02 | child exit, pre-initialize 호출, 재초기화, 연결 단절·timeout·지연 응답·중복 요청, cleanup. read oracle 및 실행/응답 미확인 구분. |
| HMR-P02 | HMR-P01, TUN-P02 | 실제 허용 read provider 1개 및 정적/HMR 공통 계약, 권한 회수, 세대 고정·drain·ABA·SQLite 관측 상관 검증. |
| TUN-P05 | HMR-P02, TUN-P04 | 격리 container의 고정 이미지/자식 교체/HMR 경계 및 실패 복구 비교; 운영과 다른 workspace·DB·자격증명 사용. |
| TUN-P06 | 이전 결과 및 별도 승인 | 기존 host-followup 계획으로 실제 호스트 측정, 사용자 의미 있는 절감량·실패율·정밀도 사전 합의. |
| ADOPT-G | 결과 검토 | #17 근거를 #16에 연결하고 현행 유지 / preflight 재시작 / 제한적 개발 HMR / 보류 결정. 제품 전환은 별도 승인. |

P00과 HMR-P01은 독립 작업 트리에서 병행 가능하다. 이 문서는 구현 결과나 제품 변경 승인이 아니다.

### TUN-P00: 최소 실행 가능성

공식 [tunnel-client 개발 안내](https://github.com/openai/tunnel-client/blob/master/docs/development.md), [공식 E2E benchmark](https://github.com/openai/tunnel-client/blob/master/e2e/single_client_load_benchmark_test.go), [stdio 재시작 테스트](https://github.com/openai/tunnel-client/blob/master/e2e/stdio_restart_e2e_unix_test.go)를 참고한다. upstream master가 실제 배포 binary와 같다고 가정하지 않는다. 설치 버전과 `dev proxy --help`가 해당 플래그를 제공할 때만 아래 명령을 사용한다.

```sh
# Clean P5 checkout, locked venv. Do not use a production tunnel profile.
uv sync --locked
TC="$(command -v tunnel-client)"
"$TC" --version
sha256sum "$TC"
"$TC" dev proxy --help
ROOT="$(mktemp -d)"
printf '%s\n' '{"kind":"base","token":"old"}' > "$ROOT/candidate.json"
env -i PATH="$PATH" HOME="$ROOT" XDG_STATE_HOME="$ROOT/state" \
  UTILITY_MCP_INSTANCE_MODE=test FASTMCP_CHECK_FOR_UPDATES=off \
  "$TC" dev proxy --backend go --listen 127.0.0.1:0 \
  --health-listen-addr 127.0.0.1:0 \
  --mcp-command "\"$PWD/.venv/bin/python\" -m lab.hmr.server \"$ROOT\" hmr off" \
  --print-json
```

위 명령은 실행 예정 예시다. 실제 반환 JSON의 mcp_url을 SDK client로 연결하고 정상 호출까지 확인한다. health/readiness만 성공해도 PASS로 처리하지 않는다. stdout·stderr, child PID, handshake, 임시 DB 경로, 종료/잔류 프로세스 상태를 기록한다. 공식 Python wrapper는 부모 환경을 상속할 수 있어 외부에서 env를 정리한 뒤 사용한다. binary가 없거나 호스트 실행 권한이 없으면 BLOCKED와 재개 조건을 기록한다.

### HMR-P01: 판정 신뢰성 보강

- P0-1 `lab/hmr/generation.py` + `server.py`: publication과 cleanup 결과 분리. 잠금 안에서는 pointer와 정리 소유권만 결정; close는 잠금 밖에서 한 번 시도한다. 정상 commit 후 close 실패/느린 close/마지막 pin 해제 모두 활성 세대와 응답이 일치하고 정상 read 결과를 숨기지 않는지 검증.
- P0-2 `lab/performance/p5/runner.py`: 스키마는 SchemaError, import는 ImportError 등 예상 오류와 단계까지 검증한다. 무관한 ValueError, 예상 밖 성공, 단계 불일치를 RED로 재현. 과거 예외 미기록 표본의 소급 PASS 금지.
- P0-3 `lab/performance/p5/analysis.py`: startup timeout, work timeout, transport loss, wrong result, observation loss, missing을 구조화한다. 시도/전송/완료/실패/결측의 독립 분모, 전부 실패 그룹·비대칭 쌍 및 raw trace가 집계에 남는지 회귀 검증.

기존 P5 및 registry/execution/reload 테스트를 기준 commit에서 재현하고 수정 후보에서 동일 ID로 실행한다. 새 실패 주입 검증을 추가하고 기존 raw 파일을 덮어쓰지 않는다. 기존 RF-01의 별도 결함·포맷 예외를 이 작업에서 무관하게 수정하지 않는다.

## 4. 측정 명세와 판정

- 대상 작업: 신규 내부 read TID, required text→value, 스키마 오류, provider import 오류, 기존 read probe. 실제 provider 확대는 별도 단계. MCP 공개 목록 알림과 내부 list_tools 갱신은 독립 지표.
- 시간: 저장→검증→게시/기동→protocol ready→discover→첫 정확한 call. 오류 저장→복구 완료와 수정본 저장→복구 완료를 구분. monotonic clock, 요청별 trace 및 서버 span을 유지하며 p95 차이의 단순 차감으로 전송 지연을 추정하지 않는다.
- 정상 호출: 우선 1/4/16 concurrency, 최소 read·고정 CPU/I/O·1KiB payload를 후보로 두고 작은 pilot부터 시작한다. throughput, p50/p95/p99, 오류·timeout, CPU/RSS, queue와 계측 on/off를 비교. closed-loop 결과와 독립 도착률 probe는 별도 보고한다.
- 가용성: 예비 100ms probe에서 예정됐으나 전송 못한 슬롯을 실패에 포함하고 관측 불능은 별도 표시. 100ms보다 짧은 중단을 배제하지 못하므로 무중단이라고 결론 내리지 않는다.
- 반복: A/A 및 on/off 순서 균형화, 작업별 AB/BA 또는 순열. 파일럿은 과거 6회 값을 재사용하지 않고 새 경계 분산을 측정한다. 실제 채택 표본 크기·허용 실패율 차이·최소 유의미 절감량·CI 반폭은 사전등록한다. 기존 RF-01 +5% 예산은 해당 기존 비교에 유지하며 HMR의 새 채택 기준으로 임의 확정하지 않는다.
- 정확성: 각 요청 고유 token, 실제 스키마, 기대 오류·단계, 기존 read, generation id, PID, initialize 및 독립 호출 결과를 확인. 실패/timeout/결측/실행 미확인과 관측 실패를 혼동하지 않는다. 쓰기 재시도는 receipt 및 중복 부수효과 계약 전까지 실험 범위에서 제외.
- 증거: 원자료 append-only JSONL, batch ID, 시도/스케줄, SHA·lock·Python/SDK/tunnel binary, 환경/측정기 버전, raw hash, 요약·oracle 결과. 운영 DB·키·프로필·요청 원문은 포함하지 않는다. 기존 ASV 정식 기준선은 변경하지 않고 새 실험은 opt-in으로 유지한다.

## 5. 예상 변경 위치

`lab/hmr/`와 `lab/performance/p5/`의 기존 코드를 재사용하고 필요한 경우 `lab/performance/tunnel/`에 좁은 adapter/lifecycle/collector를 둔다. 먼저 인터페이스를 작은 fixture로 검증하고 파일명은 실제 구현 구조에 맞춘다. 실험 원자료는 runs 아래 고유 배치, 요약은 reports, 재현 설명은 LAB README에 남긴다. 제품 `src/`, 기존 공개 계약, OBS v3, 운영 Compose/DB·tunnel profile 변경은 이 계획의 초기 범위에서 제외한다.

## 6. Gate 및 종료

G0 P00: 실제 로컬 터널에서 정상 호출·격리·종료 증거. G1 HMR-P01: 세 반례 회귀 PASS, 모든 시도 분모 및 기존 계약 유지. G2 TUN-P02~04: 동등 대조와 lifecycle 실패 결과·비용 확보. G3 HMR-P02: 실제 read provider와 권한·수명·관측 계약 PASS. G4 TUN-P05~06: 격리 환경의 재현 및 사용자 의미 있는 비용 판단. G5 #16: 도입/비도입 근거 및 운영 경계 변경 여부 결정.

어느 gate에서든 대조군 불공정, 권한 누출, 원자료 불일치, 실행 상태 미확인, 환경 불일치가 있으면 해당 결과를 채택 근거로 사용하지 않는다. 미완료·차단을 별도 기록한다. 우선 작업은 P00 및 HMR-P01이다. 담당자와 마감은 미지정이며 실행/배포 승인은 별도 유지한다.
