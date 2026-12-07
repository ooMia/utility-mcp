# B안: 경계·관측 개편 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 합의한 행위 endpoint·완료 관측·요청 CAS·조회 정책을 경계별로 검증하며 현재 제품에 순차 적용한다.

**Architecture:** W01은 공개 실행 계약을 교체한다. W02–W04는 기존 운영 writer를 유지하면서 새 저장소·writer·캡처를 임시 DB에서 검증하고, W05에서 query와 실제 lifecycle을 연결해 운영 전환 가능 상태를 만든다. W06은 남은 검증 책임을 정리하고 W07은 각 단계 전후에 확보한 측정을 종합한다.

**Tech Stack:** WSL Linux, Python `>=3.15,<3.16`의 프로젝트 free-threaded 환경, locked uv, FastMCP 4.2.7, SQLite, pytest/xdist, ASV 0.6.6. W04의 추가 의존성 제안은 `rfc8785==0.1.4`; Zstandard는 대상 Python의 `compression.zstd`를 사용한다.

**Spec:** [ADR 인덱스](../../adr/README.md), [ADR 0001](../../adr/0001-boundary-policy-and-incremental-delivery.md)–[0006](../../adr/0006-observation-query-and-bounded-expansion.md), [테스트 정책 이관표](../../adr/test-policy-transition.md).

## Global Constraints

- 모든 하위 계획은 이 문서와 해당 ADR을 함께 읽는다. 현재 상태는 **계획 검토본·구현 미착수**다. 체크박스는 향후 실행 증거가 있을 때만 완료한다.
- 제품 기준은 `71c835aa0414efe40afdcf46525e9a1cd17a72ee`의 clean `main`; 정리 전 원본은 `a44d945214dd0ab7a31abb9e990e2e4f95c499af`에 보존돼 있다. 실행 시작 때 HEAD·변경을 다시 확인하되 완료한 기준선 작업을 반복하지 않는다.
- 특정 도구 기능은 unit이 소유한다. Integration 파일은 실제 경계를, 메서드는 제품 정책을 설명한다. 소스 경로·함수명·re-export identity·정확한 테스트 수를 assertion으로 고정하지 않는다.
- closed-world 다섯 Effect를 엄격히 매핑한다. 범용 `exec_tool`은 새 endpoint 도입 후 폐기한다. Canonical-only이며 과거 raw TID·endpoint는 archive/관측에서 보존한다.
- 공개 오류 코드의 의미를 유지하고 최상위 추가 인자 처리는 FastMCP에 위임한다. Handler 내부 예외와 입력/registry 실패를 구분한다.
- 완료 호출 한 행, UUIDv7 BLOB16, 별도 `started_at`, NULL 성공 코드, INTEGER server ID, frozen 시작 state, FK를 유지한다. `run_id`, `state_hash`, 영구 tool identity와 응답 body를 새 모델에 넣지 않는다.
- 관측 장애는 도구 결과를 바꾸지 않는다. P1 유실 신호·논리 무결성·후속 batch 진행·전체 종료 deadline을 보장한다. Startup 등록 실패와 확인된 DB 교체는 재시작 전까지 기록을 비활성화하고 stderr로 알린다.
- 요청은 descriptor opt-in, 받은 args의 RFC 8785 JCS, SHA-256 CAS다. 저장 body `4096B`, 운영 목표 `3968B`, JCS/누적 decode `40KiB`, 압축 임계 `128B`, Zstd level `3`, 원문 큐 `8MiB`. Dictionary와 자동 retention은 만들지 않는다.
- Query는 단일 TID, include 기본 false, server gate 기본 true/payload gate 기본 false, 기본 limit `20`/최대 `100`, 관련 데이터 전체 예산 `64KiB`. 기본 observations를 확장 때문에 줄이지 않는다.
- 운영 DB는 W02에서 바꾸지 않는다. W05 전환 gate 전에는 v1/v2 archive·v3 변환·writer·query를 임시 저장소로 검증한다. 영구 dual-write·임시 제품 feature flag를 추가하지 않는다.
- 제품 handler의 inline 실행을 유지한다. HMR·다중 DB 병합·정확한 유실 회계·범용 SQL API·자동 보존 기간은 이번 범위 밖이다.

## Review Focus

아래 다섯 입력·실패군을 해당 task의 시험에 넣는다. 성공 테스트의 복제보다 이 반례가 실제로 실패를 구분하는지 검토한다.

| 반례 | 기대와 소유 task |
| --- | --- |
| APPEND가 ENSURE endpoint로 전달되거나 반복문 closure가 마지막 정책에 묶임 | handler 미호출, 올바른 endpoint의 positive control 성공 — W01.1–2 |
| Handler의 ValidationError와 관측 예외가 동시에 발생 | 원래 `tool_execution_failed` 유지, 별도 관측 실패 신호 — W01.3/W03.2 |
| v1/v2에 잘못된 UUID·시각·고아 response가 있거나 WAL에만 최신 완료 행이 있음 | 일관 archive, 유효 기록의 결정적 변환, 실패 target 비공개 — W02.2/W05.4 |
| full queue·느린 DB·늦은 bootstrap·막힌 stderr·같은 server ID를 가진 교체 DB | 호출/종료 제한, 늦은 재바인딩 금지, 다른 DB에 오기록 금지 — W03.1/3 |
| 불허 요청의 기존 CAS, 압축 폭증/추가 frame, 큰 state와 누락 목록, 늦은 commit | opt-in 분리·bounded decode·완전한 확장·정직한 keyset 의미 — W04.1–3/W05.1–2 |

## 1. 실제 확인한 출발점

저장소는 `/home/mia/Github/mcp/utility-mcp`다. 현재 네 endpoint와 `calls/responses` 기반 v2, 이벤트별 commit, 무제한 close 대기가 있다. 현재 startup의 alias 등록에는 중복 rename 이력 가능성이 있고, 사용되지 않는 canonical 조회 helper는 handler의 `target_id`를 빠뜨린다. 새 모델에서 해당 API를 퇴역시키므로 별도 임시 수리 작업을 먼저 만들지 않는다.

현재 `mcp_adapter.py`는 추가 인자를 직접 거르고 schema title을 다시 쓴다. SDK 위임은 테스트 삭제만으로 끝나지 않는다. 현재 실험들은 구형 endpoint, server re-export, Measurement private SQL을 사용하므로 각 소비자를 이행하기 전 옛 API를 제거하지 않는다.

연결된 Utility-MCP discovery는 `measurement.query_calls`와 `name/run_id/limit` schema를 반환했다. 실행 중 서버의 revision이 저장소와 같다는 증거는 아니며, 새 query가 이미 배포됐다는 뜻도 아니다.

코드 기준선 검증은 unit 111 pass/3 skip, integration 73 pass/3 skip이다. 이번 계획 작성 중 테스트·ASV·DB 변환을 실행하지 않았다. [기준선 기록](../../history/2026-12-07-design-baseline.md)에 실제 실행과 한계가 있다.

## 2. 순서와 단계별 산출물

| 단계 | 작업 | 완료 시 의미 | production 기본 경로 |
| --- | --- | --- | --- |
| W00 | 실행 checkout·변경 전 ASV 증거 준비 | W01 이후 비교할 원본 보존 | 현행 v2 |
| [W01](W01-endpoints.md) | strict endpoint, canonical-only, 안정 오류 | 새 공개 호출 계약 작동 | 새 endpoint + 기존 v2 writer/query |
| [W02](W02-store-and-archive.md) | v3 schema·archive·변환·검증 | 새 DB 구성과 변환을 독립 검증 | 기존 v2 writer/query |
| [W03](W03-recorder-and-lifecycle.md) | 완료 recorder·batch·bounded lifecycle | 새 실행/저장 경계를 임시 DB에서 검증 | 기존 v2 writer/query |
| [W04](W04-request-cas.md) | opt-in JCS·codec·CAS | 캡처/보완/예산 계약 검증 | 기존 v2 writer/query |
| [W05](W05-query-and-cutover.md) | query·main 연결·전환 CLI | 새 기본 경로 및 전환 준비 완료 | v3; 기존 DB는 명시적 이관 필요 |
| [W06](W06-test-ownership.md) | 잔여 경계 정리·중복 삭제 | 정책별 검증 소유권 정리 | v3 |
| [W07](W07-performance.md) | 동일 workload 비교·초기값 검토 | 근거가 있는 설정 채택 | 검증된 v3 설정 |

W00과 단계 전후 측정은 W07 계획에 정의한다. W07까지 baseline 수집을 미루지 않는다. W03의 test-only 조합을 실제 main 배포 완료로 표현하지 않으며, W05에서는 실제 `python -m utility_mcp.server`로 R01을 다시 검증한다.

## 3. 코드의 책임과 교환 형식

모듈 위치·아래 signature는 이 계획의 구현 선택이다. 내부 이름을 제품 호환 계약이나 메타 테스트로 승격하지 않는다.

| 파일 | 책임 / 생성 단계 |
| --- | --- |
| `registry.py`, `execution.py`, `mcp_adapter.py`, `server.py` | 등록·인가·오류·MCP 연결. W01/W05에서 필요한 부분만 변경 |
| `errors.py` | 의도적인 application 오류의 typed 통로 — W01 |
| `observation/models.py`, `state.py` | 불변 이벤트·바인딩·시작 설명 — W02; PendingPayload는 W04 추가 |
| `observation/store.py` | v3 schema·FK·batch transaction·DB identity — W02 |
| `observation/migration.py` | archive/convert/verify CLI — W02; publish는 W05 |
| `observation/recorder.py`, `diagnostics.py` | 단일 I/O worker, 예산·수명주기·stderr 신호 — W03 |
| `observation/invocation.py`, `bounds.py` | application 시작/완료·제한 순회·크기·실패 격리 — W03 |
| `observation/payloads.py` | bounded JCS·RAW/ZSTD·해시/내용 검증 — W04 |
| `observation/query.py` | 읽기 snapshot·필터/cursor·확장 예산 — W05 |
| `measurement.py` | W05 연결 완료까지 기존 구현. 이후 consumer 이행 후 제거 |

위 경로는 `src/utility_mcp/` 기준이며 package의 `__init__.py`는 필요한 최소 export만 둔다. W03부터 `execution.py`의 새 조합 함수를 만들 수 있지만 production 선택은 W05의 한 전환점에서 바꾼다.

### 공통 타입

`models.py`의 dataclass는 frozen/slots다. `UUID`는 Python UUID, DB bind는 `.bytes`다.

```text
ServerInstanceState(started_at_us: int | None, git_revision: str | None, state_json: str)
StoreBinding(server_instance_id: int, file_id: tuple[int, int])  # st_dev, st_ino
MetadataOnly(status: CaptureStatus)
PendingPayload(canonical: bytes)  # W04, <= 40960B; mutable args를 소유하지 않음
CompletedObservation(
    id: UUID, server_instance_id: int, endpoint: str, tid: str | None,
    started_at_us: int, duration_ns: int, request_bytes: int | None,
    response_bytes: int | None, error_code: str | None,
    capture: MetadataOnly | PendingPayload,
)
```

`CaptureStatus`는 ADR 0005의 8개 문자열이다. PendingPayload는 DB 상태가 아니며 writer가 transaction 안에서 `stored` 또는 `stored_size_limit`을 결정한다. 시작 state는 JSON 문자열로 고정해 nested 객체 변경을 차단한다. Writer가 소유하는 SQLite connection은 호출 thread로 넘기지 않는다.

### 단계 간 API

```text
# registry.py — W01; before_invoke는 W04에 추가
Catalog.execute(tid: str, args: Object, *, required_behavior: ToolBehavior,
                before_invoke: Callable[[Tool, Object], None] | None = None) -> Object

# store.py — W02
ObservationStore.register_start(state: ServerInstanceState) -> StoreBinding
ObservationStore.open_writer(binding: StoreBinding, *, busy_timeout_ms: int)
    -> ContextManager[sqlite3.Connection]
ObservationStore.write_batch(connection, binding, events: Sequence[CompletedObservation],
                             *, deadline_ns: int | None = None) -> None
ObservationStore.mark_stopped(connection, binding, stopped_at_us: int) -> None

# recorder.py — W03; deadline은 Clock.monotonic_ns()와 같은 단위
ObservationRecorder.start(path_factory, state_factory, *, options, diagnostics, clock)
    -> ObservationRecorder
ObservationRecorder.try_submit(event: CompletedObservation) -> bool
ObservationRecorder.close() -> None

# invocation.py — W03; callable에 실패가 격리된 capture hook 또는 None 전달
observe_invocation(recorder, endpoint: str, arguments: Object,
                   invoke: Callable[[Callable[[Tool, Object], None] | None], CallToolResult],
                   *, tid: str | None = None) -> CallToolResult

# query.py — W05
ObservationQuery.read(*, tid: str | None = None, endpoint: str | None = None,
    server_instance_id: int | None = None, limit: int = 20, cursor: str | None = None,
    include_server: bool = False, include_payload: bool = False) -> Object
```

`Clock`는 `utc_us() -> int`, `monotonic_ns() -> int`를 제공한다. clock·DB opener·진단 sink는 실제 장애를 결정적으로 주입할 협력자이며, 파일 경로나 소스 문자열 monkeypatch에 기대지 않는다. `ApplicationError(code: str)`만 의도적인 query 입력/권한 오류로 인정하고 일반 handler 예외는 기존 실행 실패로 정규화한다.

## 4. 검토할 구현 선택

- 공개 후보는 `list_tools/read_local/append_local/ensure_local/mutate_local/reconcile_local`, query TID는 `measurement.read.observations`다. W01에서 기존 read/write endpoint도 동시 퇴역시키는 안으로 계획했다. **이 명칭·동시 이행 일정은 ADR의 작성자 제안이며 이미 확정된 사용자 정책이라고 표시하지 않는다.**
- 초기 writer는 batch 64, 첫 pending부터 100ms, 총 수락 이벤트 1024(처리 중 포함), payload 8MiB(처리 중 포함), busy 50ms, startup/종료 각각 2s로 시작한다. 정확한 값은 성능 결과로 조정한다.
- 같은 observation ID의 재제출은 plain INSERT 충돌로 해당 batch 전체 rollback한다. 현재 P1에서 재전송·부분 구제 프로토콜을 추가하지 않는다.
- W04는 depth64(root=1), key 포함 node8192, decode window64KiB로 시작한다. Envelope 크기 계산은 별도1MiB다. 큐의 endpoint/tid/error_code 합계16KiB 초과는 observation 유실로 알리며 제품 입력을 제한하지 않는다.
- 실제 provider의 `capture_request`는 모두 기본 false로 시작한다. 임의로 허용 대상을 고르지 않으며, opt-in fixture로 기능을 검증하고 descriptor 설정 방법을 문서화한다.

## 5. 실행·검증·커밋 원칙

- 실행 시작 시 별도 topic worktree `work/b-boundaries-observations`를 기준 HEAD에서 준비하고 기존 변경을 보존한다. 환경이 제공하는 worktree 기능과 실제 경로를 확인한 뒤 사용한다. 문서 계획 작성은 현재 checkout에서 수행한다.
- 한 task는 구현 담당 하나와 독립 검토 하나가 책임진다. 공유 schema·registry·execution·lock 파일에 동시 writer를 두지 않는다. 읽기·분석은 병렬로 할 수 있다.
- 각 task는 명시된 실패 테스트 → 실패 확인 → 최소 구현 → 같은 선택 재검증 → 관련 회귀/리뷰 → 커밋 순서다. 순수 이동은 가짜 RED를 만들지 않고 기존 정책 검증을 유지한다.
- CLI는 WSL 기준이다. MCP의 등록 recipe가 세부 selector를 받지 않으면 관련 파일/전체 recipe로 검증하고 실제 argv·범위를 기록한다. 계획의 CLI를 실행했다고 바꿔 쓰거나 wrapper 테스트로 임의 shell을 우회하지 않는다.
- Gate 기본형은 `uv run --locked ruff check src tests`, `uv run --locked ruff format --check src tests`, unit `-n 0 -m unit tests`, integration `-n 4 --dist=loadgroup -m 'integration and not packaging' tests`다. 새 lab 파일은 별도로 lint/구문/ASV discovery를 확인한다.
- ASV quick/dry-run은 호환성 smoke다. 성능 주장은 같은 환경·workload·샘플 정의·성공 건수와 함께 실제 결과로만 한다. Optional engine skip을 통과로 계산하지 않는다.
- 단계별 문서 갱신을 구현 task에 포함하고, 완료된 실행 근거는 history/reports로 옮긴다. 이 active plan에 대용량 raw log를 쌓지 않는다. Push·운영 전환은 코드/문서 커밋 완료와 구분해 기록한다.

## 6. 종료 기준

모든 ADR 수용 기준에 unit 또는 경계 소유자가 있고, 운영 전환 실패 시 source/archive가 보존되며, 실제 프로세스 종료가 외부 kill 없이 검증되어야 한다. 성능 자료는 변경 전후 원시값과 비교 가능한 범위를 갖춰야 한다. W05의 실제 운영 이관은 대상 경로·archive·manifest·검증된 후보가 준비된 뒤 실행하며, 이번 계획 작성에서 수행하지 않는다.
