# LOCAL-DEV-MCP 개발 피드백 개선 및 HMR PoC 실행 계획

> **For agentic workers** · superpowers:executing-plans 또는 superpowers:subagent-driven-development 사용. 체크박스는 실행 기록과 함께 갱신한다.

**목표** · 도구 추가·수정, 재시작·재연결, 오류 복구 및 검증 대기 비용을 구분하고 Utility-MCP의 자동 stdio 환경에서 개선 가설을 검증한다.

**구조** · 기존 Catalog와 inline dispatch를 재사용하는 일회용 FastMCP 서버에서 검증한 후보를 한 번에 교체한다. 재시작과 HMR에 같은 측정 클라이언트를 쓴다.

**환경** · d8c742c, Python 3.15 free-threaded, FastMCP 4.2.7, MCP SDK 2.3.0, pytest 및 xdist. 실행은 저장소 루트에서 uv sync --locked 후 수행한다.

**근거** · [P5-R01~04](../../history/2026-12-13-p5-hmr-poc-context.md) · [EXT-01](../specs/2026-12-10-ext-01-incubation.md) · [완료 관측](../../adr/0003-completed-observations-and-legacy-archive.md) · [검증 피드백 문제](https://github.com/ooMia/local-dev-mcp/issues/56)

## 공통 제약과 검토 초점

LAB 밖의 코드·운영 DB·터널은 변경하지 않는다. 운영 allowlist의 fail-closed 계약과 네 공개 endpoint를 유지한다. 호스트 체감, 최소 절감률 및 제품 채택은 후속 의사결정이다.

| 위험 | 검증 증거 |
|---|---|
| 기존 등록 도구를 재활성화 | 초기 미등록 TID와 새 handler, schema 확인 |
| 재연결 또는 캐시된 성공 | PID, stdio 생명주기, 실제 initialize 요청, 고유 응답값 |
| 불량 후보의 부분 노출 | 후보 거절 전후의 동일한 기존 호출과 권한 |
| 조기 해제와 늦은 관측 | 호출 진입 세대 및 종료 시점, 취소와 drain |
| 검증 축소·표본 유실 | 실패 ID, skip 사유, 대응 표본 및 결측 공개 |

## 작업과 판정

- [x] WP-00 · 같은 lock으로 allowlist와 MCP 카탈로그 테스트 34개를 통과하고 별도 worktree를 사용한다. sandbox에서 초기화가 막히면 최소 SDK와 WSL을 분리해 비교한다.
- [x] WP-01 · lab/performance/p5에서 순서·누락·중복·실행 ID·응답값과 프로세스 교체를 검출한다. A/A와 계측 비활성 대조를 둔다. JSONL은 전용 runs 디렉터리에 기록한다.
- [x] WP-02 · lab/hmr에서 파일 명령으로 미등록 fixture.hmr.read를 활성화한다. 동일 스트림에서 list_tools의 예제 인자와 exec_read_tool을 사용하고 기존 도구를 다시 호출한다.
- [x] WP-03 · JSON, 이름·alias, schema, 예제, import, 권한 오류를 주입한다. A₁→B→A₂와 이전 호출, 지연 완료, 취소, drain을 대조한다. 실제 middleware DB의 세대별 귀속은 제품화 전 별도 검증한다.
- [x] WP-04 · 추가와 필수 인자 수정은 자동 재시작과 HMR을 비교한다. schema·provider 오류에서는 사전 검증 후 재시작을 추가하고 최초 저장 2초 뒤 수정을 시도한다.
- [x] WP-05 · 동일한 integration and not packaging 범위에서 직렬과 4-worker loadgroup을 비교한다. 좁은 경계 34개에서 3종 결함을 재현하고 수집·setup·call·teardown·외부 첫 실패 출력을 분리한다. [검증 결과](../../../lab/performance/reports/p5-verification.md)
- [x] WP-06 · [파일럿 보고서](../../../lab/performance/reports/2026-12-13-p5-development-feedback.md)에 비교와 측정 한계, 실패 원인을 적고 실호스트 계획을 별도로 보존한다.

## 측정 계약

정상 변경은 AB/BA 각 3회, 오류는 세 방식의 6개 순열을 seed 513으로 섞는다. 실험마다 초기 상태와 임시 DB를 격리한다. 변경 시작·저장·최초 manifest·정상 응답을 같은 단조 시계로 기록한다. 복구 시간은 수정본 저장부터 센다. 재조회 간격은 100ms, 시나리오 기한은 30초다. 별도 진단 실행에서 응답과 독립적으로 100ms마다 기존 도구를 검사한다.

성공 시간의 중앙값·사분위수와 대응 차이, 실패와 시간 초과, 측정 누락을 분리한다. 기한 내 실패는 제한 대기 비용으로 집계한다. 미완료 쌍은 별도 표시한다. 소표본에서 p95와 제품 채택을 판정하지 않는다.

[무작위 블록 설계](https://www.itl.nist.gov/div898/handbook/pri/section3/pri332.htm) · [순서 편향](https://www.usenix.org/conference/atc23/presentation/duplyakin) · [반복 수준과 정밀도](https://kar.kent.ac.uk/33611/) · [가용성 측정](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/)
