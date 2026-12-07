# W03: 완료 recorder와 제한된 수명주기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 관측의 실패·과부하·종료를 도구 결과에서 격리하면서 batch 무결성과 후속 저장을 보장한다.
**Architecture:** 한 daemon I/O worker가 bootstrap/connection/commit/close를 소유한다. 호출 thread는 불변 완료 이벤트만 제한된 큐에 제출한다. 새 조합은 이 단계에서 임시 DB/테스트 launcher로 검증하며 실제 main 전환은 W05다.
**Tech Stack:** threading/queue, sqlite3, monotonic clock, pytest의 결정적 gate와 실제 child process.
**Spec:** [ADR 0004](../../adr/0004-bounded-observation-writer.md), [공통 모델/API](README.md).

## Global Constraints

기록 유실은 허용하되 원래 결과·논리 무결성·독립 신호·후속 진행을 보존한다. 설정 초기값은 event 1024, canonical 8MiB, batch 64, 첫 pending부터 100ms, busy 50ms, startup/close 각 2s다. 이 숫자는 튜닝값이며 다수 integration에 복제하지 않는다. 모든 deadline은 monotonic nanoseconds다.

## Review Focus

포화 시 본문만 버리는 것과 observation 자체를 버리는 것, 잘못된 원인 분류, worker의 unexpected exit, 늦은 bootstrap, 교체 DB의 같은 정수 ID, 멈춘 stderr, SDK가 테스트 child를 강제 종료해 성공처럼 보이는 경우를 구분한다.

## Task W03.1 — bounded admission, batch, 진단

**Files:** Create `observation/recorder.py`, `observation/diagnostics.py`, `tests/test_observation_recorder.py`; Modify store; Extend `tests/integration/observation/test_O02_writer_store.py`와 `fixtures/observation_store.py`.

**Interfaces:** `RecorderOptions(event_limit=1024,payload_bytes=8388608,batch_size=64,flush_interval_ns=100_000_000,busy_timeout_ms=50,startup_timeout_ns=2_000_000_000,shutdown_timeout_ns=2_000_000_000)`. `ObservationRecorder.start(path_factory,state_factory,*,options,diagnostics,clock)`는 Active 또는 Disabled recorder를 반환한다. `try_submit(event)->bool`, idempotent `close()->None`, 읽기 전용 `binding:StoreBinding|None`. `DiagnosticSink.failure(reason:str)->None`은 DB 비의존·유한 작업이다. 정확한 count나 문구는 공개 API가 아니다.

- [ ] **Step 1 — batch와 admission의 반례를 작성한다.** Unit은 fake Clock와 수동 wake를 쓰는 wait collaborator로 첫 enqueue deadline·건수·in-flight 포함 예산·closing 후 거절을 검증한다. O02 fixture는 실제 store.write_batch 전 gate를 잠그되 call thread와 제어 lock은 잠그지 않는다.

```python
def test_blocked_batch_keeps_admission_bounded(writer_case):
    writer_case.hold_database_gate()
    assert writer_case.submit_one()
    writer_case.wait_until_worker_holds_batch()
    writer_case.submit_until_capacity()
    assert writer_case.submit_one() is False
    assert writer_case.loss_witness_seen()
    writer_case.release_database_gate()
    writer_case.close()
    assert writer_case.read_committed_rows_are_valid()
```

Fixture `writer_case`는 injected 작은 용량, 실제 임시 DB, 별도 stderr sink와 Event를 제공한다. 정확한 유실 행 수 대신 실패 witness·반환·FK를 확인한다. `test_idle_partial_batch_flushes_without_another_submission`은 한 이벤트 이후 추가 제출 없이 commit을 관찰한다. `test_failed_batch_allows_later_healthy_commit`은 W02의 rollback 반례를 실제 worker에 통과시킨다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_observation_recorder.py tests/integration/observation/test_O02_writer_store.py`.
- [ ] **Step 3 — admission/worker를 구현한다.** 제어 lock 안에는 deque·예약량·상태만 둔다. 제출은 try-acquire와 공간 검사 후 반환하며 DB/codec/로그 I/O를 기다리지 않는다. 큐→batch 이동 시 예약을 해제하지 않고 commit/rollback/drop이 끝난 뒤 한 번 해제한다. Count에는 in-flight를 포함한다. Canonical byte 예산만 부족하면 W04에서 MetadataOnly(`resource_exhausted`)로 낮춰 별도 이벤트 입장을 시도한다. Event 슬롯 부족은 observation 유실이다. Batch flush는 건수 도달 또는 **첫 pending의 나이** 중 빠른 조건이다.

한 batch에 retry·부분 구제를 하지 않는다. Rollback/connection 정리 실패도 진단 후 후속 batch의 재개방을 허용한다. Worker가 예상 밖 예외로 죽으면 인입을 닫고 신호를 남긴다. 같은 ID를 다시 받으면 W02의 plain INSERT 정책으로 batch를 거절한다.

`diagnostics.py`는 제한된 종류별 coalescing buffer와 daemon 출력 worker를 사용한다. 첫 실패/상태 전환을 보존하고 반복을 제한한다. 출력은 stderr의 raw fd write로 수행해 호출/종료 thread가 Python buffered stream·logging handler lock을 기다리지 않게 한다. args/state/비밀값은 출력하지 않는다. 정상 sink의 실제 출력과 내부 pending witness를 구분하며, stderr가 완전히 막힌 경우 외부 전달까지 보장한다고 주장하지 않는다. 진단 drain도 종료 예산 안에서만 시도한다.

- [ ] **Step 4 — GREEN을 확인한다.** 동일 tests. W04 전에는 metadata-only 이벤트로 batch/policy를 검증한다. Byte 후보의 admission case는 W04에 연결한다. Exact commit 수·열린 connection 수·drop count가 아니라 원래 결과, 실제 transaction 결과, 유실 witness를 oracle로 삼는다.
- [ ] **Step 5 — 커밋한다.** `feat: add bounded batched observation recorder`.

## Task W03.2 — application 완료 문맥과 실패 격리

**Files:** Create `observation/invocation.py`, `observation/bounds.py`, `tests/test_observation_invocation.py`; Create `tests/integration/observation/test_O01_execution_recorder.py`; Modify execution에 새 조합용 함수와 fixture만 추가. 기본 v2 연결은 유지한다.

**Interfaces:** 공통 `observe_invocation(...)`. `safe_envelope_size(value:Object, *, max_bytes=1048576,max_depth=64,max_nodes=8192)->int|None`. `bounds.preflight_json(value, *, max_depth,max_nodes,max_text_bytes)->None`은 유한 순회 전제와 typed budget failure를 제공하며 W04 JCS guard도 사용한다. MetadataOnly(`not_allowed`)가 기본이다. W04 hook은 허용된 descriptor/수신 args를 받는다.

- [ ] **Step 1 — observer의 단계별 실패와 중단 테스트를 작성한다.** Invocation fixture는 실제 Catalog/오류 정규화와 recorder/store를 연결하고 begin clock/size/capture/submit의 독립 협력자에 실패를 주입한다. 성공과 실행 오류 두 결과 모두 검사한다.

```python
@pytest.mark.parametrize("code", [None, "tool_execution_failed"])
def test_observer_fault_preserves_original_result(invocation_case, code):
    expected = invocation_case.response(error_code=code)
    actual = invocation_case.invoke(expected, fail_observer_at="submit")
    assert actual.is_error == expected.is_error
    assert actual.structured_content == expected.structured_content
    assert invocation_case.loss_witness_seen()


def test_observed_interruption_is_recorded_and_propagated(invocation_case):
    failure = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt) as caught:
        invocation_case.interrupt(failure)
    assert caught.value.args == failure.args
    assert invocation_case.committed_error_codes() == ["tool_execution_interrupted"]
```

같은 반례를 단계별로 확장한다. O01은 dispatch 오류의 실제 저장, worker gate가 닫혀도 응답이 도착하는 경우를 검증한다. 오류 결과의 code가 NULL/빈 값/문자열 밖이면 W01 정규화에서 `tool_execution_failed`로 맞추고 caller/DB 모두 같은 nonempty code인지 확인한다. 입력 거절도 완료 결과로 기록한다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_observation_invocation.py tests/integration/observation/test_O01_execution_recorder.py`.
- [ ] **Step 3 — 시작/완료를 분리해 구현한다.** 진입에서 UUIDv7·UTC microseconds·monotonic 시작·고정 binding을 얻는다. Request size는 handler mutation 전에 구한다. `invoke(capture_hook)`의 결과 정규화 직후 elapsed를 확정하고, response size 계산·이벤트 제출은 그 뒤 수행한다. Queue/commit/wire 시간은 제외한다. Size는 compact sorted UTF-8 application envelope `{tid,args}`/`{query}`와 structured response이며 JCS가 아니다. 무제한 인코딩 뒤 길이를 검사하지 않는다. 계산 불가 size는 NULL로 하고 metadata는 유지한다.

Clock/UUID/binding 실패로 유효 이벤트를 만들 수 없으면 기록을 포기하고 결과와 독립 신호를 유지한다. `Exception` 수준 observer 오류는 격리하되 handler BaseException/cancellation을 삼키지 않는다. 관측한 중단은 해당 code로 제출하고 같은 예외를 재전파한다. 강제 종료 이전에 결과를 모르는 행은 만들지 않는다. 응답 body나 mutable args를 큐에 보유하지 않는다.

추가 자원 선택: endpoint/tid/error_code의 합계 UTF-8 metadata가 16KiB를 넘으면 문자열을 자르지 않고 해당 observation을 유실로 알린다. 이 한계는 제품 입력 제한이 아니다. 큰 unknown TID로 큐 메모리가 무제한 커지는 것을 막으며 값은 ASV에서 재평가한다. 이미 parser가 만든 입력 전체 메모리의 상한을 주장하지 않는다.

- [ ] **Step 4 — GREEN과 duration unit을 확인한다.** Fake Clock 100→125ns의 이벤트 duration은 25, UTC 시작은 별도 값이어야 한다. 실제 O01에서 정확한 25ns나 monkeypatch 경로를 검사하지 않는다. 40KiB를 넘지만 1MiB 안인 정상 envelope는 JCS 제한 때문에 size=NULL이 되면 안 된다. 직렬화 실패와 observer 오류가 도구 결과를 덮지 않는지 확인한다.
- [ ] **Step 5 — 커밋한다.** `feat: isolate completion observation from application results`.

## Task W03.3 — startup, DB 교체, 전체 종료 deadline

**Files:** Extend recorder/store/diagnostics; Create `tests/integration/test_R01_process_lifecycle.py`, `tests/integration/fixtures/observation_runtime.py`; Extend O02. W03 fixture launcher만 새 조합을 선택한다. W05에서 같은 경로를 production main에 연결한다.

**Interfaces:** `start`는 worker에서 `path_factory()->Path`, `state_factory(deadline_ns)->ServerInstanceState`, mkdir/schema/server 등록을 수행한다. State는 W02의 bounded factory로 만든다. `close()`는 최초 deadline을 재사용한다. DB identity는 `(st_dev,st_ino)`와 server ID에 pin한다. Reader 독립성은 W05가 소유한다.

- [ ] **Step 1 — 실제 프로세스와 두 DB 반례를 작성한다.** `test_startup_failure_serves_normal_tools_and_emits_stderr`, `test_late_bootstrap_never_reactivates_disabled_recorder`, `test_replaced_db_with_same_server_id_stays_disabled`, `test_original_db_can_recover_after_transient_absence`, `test_healthy_shutdown_attempts_pending_flush`, `test_full_queue_and_blocked_io_do_not_prevent_process_exit`를 작성한다.

```python
def test_replaced_db_with_same_server_id_stays_disabled(runtime_case):
    runtime_case.replace_with_other_database_same_server_id()
    assert runtime_case.call_neutral_tool() == {"ok": True}
    runtime_case.wait_until_replacement_is_latched()
    runtime_case.restore_original_database()
    assert runtime_case.call_neutral_tool() == {"ok": True}
    runtime_case.wait_until_worker_is_settled()
    assert runtime_case.no_new_rows_in_either_database()
    assert runtime_case.stderr_has_failure_witness()


def test_shutdown_returns_without_test_harness_kill(child_case):
    child_case.block_writer_and_fill_queue()
    child_case.close_stdin()
    assert child_case.wait_for_exit(timeout=5) == 0
    assert not child_case.cleanup_kill_used
```

Test child는 shutdown 0.2s, 외부 상한 5s를 쓴다. Parent가 stdin EOF 후 자발적 종료/exit code를 관찰하며 SDK cleanup kill은 PASS가 아니다. Kill은 실패 후 cleanup에서만 허용한다. Stderr case는 pipe를 실제로 채우고 diagnostic write 진입 handshake 뒤 종료를 요청한다. 단지 짧은 로그를 읽지 않는 것으로 정체를 증명하지 않는다. stdout은 MCP 메시지로만 파싱한다.

별도 unit은 시작 snapshot 생성 뒤 원래 nested 설정을 바꿔도 저장 state가 변하지 않는지 확인한다. 서로 다른 정상 시작의 server ID는 W05 실제 main에서 확인한다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/integration/test_R01_process_lifecycle.py tests/integration/observation/test_O02_writer_store.py`의 새 cases.
- [ ] **Step 3 — lifecycle을 구현한다.** Bootstrap timeout/실패는 Disabled로 latch하고 늦게 도착한 성공 결과를 활성 바인딩으로 붙이지 않는다. 파일 identity를 open 전후와 batch/reopen 때 확인한다. 재연결은 URI `mode=rw`로 기존 DB만 열고 원래 server 행을 확인한다. Missing/stat 오류는 일시 실패, 다른 identity 확인은 permanent disable이다. 동일 숫자 ID가 있어도 새 DB에 쓰거나 새 server 행을 등록하지 않는다.

Close는 인입을 닫고 control flag와 wake를 사용한다. 가득 찬 큐에 blocking sentinel을 넣지 않는다. Lock 획득, busy wait, flush, stop time 저장, worker/diagnostic join 모두 남은 deadline만 쓴다. Worker가 소유한 SQLite connection의 close를 호출 thread에서 기다리지 않는다. 정상 배출 뒤 시간이 남으면 matched binding에 `stopped_at`을 기록한다. 재시작은 새 server 행이다.

Daemon worker를 사용하고 무한 대기하는 ThreadPoolExecutor/atexit join은 추가하지 않는다. 이미 들어간 OS I/O는 Python deadline이나 `Connection.interrupt()`가 강제로 취소한다고 보장할 수 없다. 그 I/O가 deadline 뒤 끝나거나 이미 시작한 bootstrap commit이 빈 server 행을 남길 수 있지만, 늦은 새 인입/재바인딩은 금지한다. Timeout 시 in-flight의 정확한 영구 유실 수를 단정하지 않는다. P1은 유한 종료 경로와 손실 가능성을 선택한 것이다.

- [ ] **Step 4 — GREEN을 확인한다.** 위 cases + O01/O02. 정상, 실패, 반복 close, 일시 회복, 교체 latch를 검증하고 default main은 아직 v2임을 기록한다. Full queue/stuck I/O/blocked stderr가 각각 단독으로 무한 대기를 만들지 못하는지 확인한다.
- [ ] **Step 5 — 커밋한다.** `feat: bound observation startup and shutdown lifecycle`.

## W03 완료 gate

새 컴포넌트의 O01/O02/R01이 통과해야 한다. 기존 v2 기본 경로의 tests를 새 경계로 잘못 대체해 지우지 않는다. Fixed WAL·정확한 연결/로그 수 assertion은 대체 정책이 검증된 범위에서 제거하고, 옛 pair/identity tests의 최종 제거는 W05다. [threading](https://docs.python.org/3.15/library/threading.html)과 [sqlite3 interrupt](https://docs.python.org/3.15/library/sqlite3.html#sqlite3.Connection.interrupt)의 한계를 적용하며, daemon 설정 하나로 실제 종료 검증을 대체하지 않는다.
