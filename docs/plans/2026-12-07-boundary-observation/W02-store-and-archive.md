# W02: 완료 관측 저장소와 Legacy Archive Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 현재 v1/v2를 보존하면서 새 세 테이블과 결정적인 완료 기록 변환을 검증한다.
**Architecture:** 새 store와 offline migration을 독립 모듈로 추가한다. 기존 Measurement를 변환 중 호출하거나 production DB에 in-place upgrade를 하지 않는다.
**Tech Stack:** sqlite3, UUIDv7/sha256, JSON, pytest; 신규 dependency 없음.
**Spec:** [ADR 0003](../../adr/0003-completed-observations-and-legacy-archive.md), [ADR 0005 schema](../../adr/0005-opt-in-request-cas.md), [공통 계획](README.md).

## Global Constraints

v3 운영 schema는 STRICT 세 테이블이다. UUIDv7 BLOB16, payload digest BLOB32, INTEGER server PK, epoch microseconds, NULL 성공을 사용한다. Payload data `<=4096B`, codec/data는 함께 NULL이거나 함께 존재한다. W02는 archive/convert/verify까지만 구현한다. Publish는 W05다.

## Review Focus

WAL에 있는 최신 commit, 잘못된 구형 UUID, 같은 v4의 다른 표기, 잘못된 schema version, 고아 response, 알 수 없는 서버 상태, 실패한 변환의 비공개 target을 W02.2–3에서 구분한다. 파일 backup의 byte hash가 source main 파일과 같아야 한다는 잘못된 oracle은 사용하지 않는다.

## Task W02.1 — v3 저장 모델과 실제 transaction

**Files:** Create `src/utility_mcp/observation/{__init__,models,state,store}.py`, `tests/test_observation_state.py`; Modify `sqlite_utils.py`; Create `tests/integration/observation/test_O02_writer_store.py`, `tests/integration/fixtures/observation_store.py`; Move `test_sqlite_engine_boundary.py` → `test_S01_sqlite_engine.py`; unit `tests/test_sqlite_utils.py`.

**Interfaces:** 공통 계획의 frozen 모델, `ObservationStore(path: Path)`, `register_start`, `open_writer`, `write_batch`, `mark_stopped`. W02의 capture는 `MetadataOnly`이며 `PendingPayload` 지원은 W04에서 추가한다. `sqlite_utils`에 `SyncMode.PRESERVE/NORMAL/FULL`과 선택 인자 `sync: SyncMode | None=None`, `timeout: float=5.0`, `uri: bool=False`를 추가한다. 기존 `full_sync=True`는 FULL, False는 PRESERVE 의미를 유지한다. `sync`와 `full_sync=True`의 동시 지정은 거절한다.

- [ ] **Step 1 — 실제 DB의 batch 무결성과 참조 테스트를 작성한다.** Fixture `store_case(tmp_path)`는 새 store, JSON state `{"schema_version":1,"fixture":true}`, 등록 binding, 다른 연결로 읽는 `read_rows()`를 제공한다. `event(binding, *, id, error_code=None)`는 literal endpoint `read_local`, tid `fixture.read`, 시작 `1796515200123456`, duration `25`, 크기 `10/12`, capture `not_allowed`인 완료 이벤트를 만든다. 같은 UUID를 가진 행 두 개를 서로 다른 내용으로 제출한다.

```python
def test_failed_batch_preserves_prior_rows_and_allows_next_batch(store_case):
    store_case.write([store_case.event(id=ID_A)])
    before = store_case.read_rows()
    with pytest.raises(sqlite3.IntegrityError):
        store_case.write([store_case.event(id=ID_B), store_case.event(id=ID_A)])
    assert store_case.read_rows() == before
    store_case.write([store_case.event(id=ID_C)])
    assert {row["id"] for row in store_case.read_rows()} == {ID_A.bytes, ID_C.bytes}
    assert store_case.foreign_key_errors() == []
```

`ID_A/B/C`는 테스트의 서로 다른 v7 literal이다. 별도 cases는 잘못된 server FK, 음수 duration/크기, 빈 error code, 15byte ID, invalid/non-object state, payload 4096/+1B와 codec/data 짝을 검사한다. 이는 합의한 저장 계약이며 class 선언 형태 검사가 아니다. S01은 명시적으로 요청한 NORMAL/FULL/FK/timeout·rollback을 실제 connection에서 확인한다.

추가로 실제 존재하는 다른 server ID의 이벤트를 현재 binding에 제출해 batch 전체가 거절되는지 확인한다. FK 통과만으로 시작 바인딩의 정확성을 증명하지 않는다.

State unit은 같은 revision의 다른 dirty 파일이 다른 fingerprint로 설명되고, nested 설정 변경이 만든 snapshot을 바꾸지 않으며, 비밀 환경값이 저장되지 않는지 검사한다. 기대값을 production serializer로 만들지 않는다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_observation_state.py tests/integration/observation/test_O02_writer_store.py tests/integration/test_S01_sqlite_engine.py`.
- [ ] **Step 3 — schema와 store를 구현한다.** `user_version=3`; 비어 있는 신규 DB만 생성하며, 기존 v3는 기대 구조를 검증한다. 비어 있지 않은 version=0, v1/v2, unknown schema에 behavioral PRAGMA/자동 초기화를 먼저 적용하지 않는다. SQLite STRICT/JSON 지원 부재는 명시적 store 준비 실패다. `server_instances.state`는 `json_valid`와 object 조건을 확인한다. Schema 확인 뒤 writer에 WAL·명시적 NORMAL을 적용하고 두 FK를 연결마다 활성화한다. Payload는 일반 ROWID다. 초기 index는 `(started_at DESC,id DESC)` 하나다. 이벤트의 server ID가 binding과 같은지 검증한다. Batch는 한 BEGIN/COMMIT, 실패는 전량 rollback이며 ID 충돌에 IGNORE/UPSERT를 쓰지 않는다. `stopped_at`만 NULL에서 한 번 갱신한다.

`state.capture_start_state(config,source_root,*,clock,deadline_ns,git_runner)`는 W03 worker용 factory다. JSON은 `schema_version=1`, 명시적으로 선택한 effective config(활성 TID·provider root·관측/query 설정), Python/SQLite 실행 버전, source 설명을 담는다. Git revision은 별도 컬럼이며 전체 env·요청·비밀값·별도 state_hash는 넣지 않는다. Code fingerprint 대상은 실제 package의 `.py`와 존재하는 `pyproject.toml/uv.lock`, 선택한 설정 입력으로 명시한다. 상대 경로별 SHA-256과 complete/partial/unavailable 이유를 기록한다. Git 없는 설치는 revision=NULL이다.

Fingerprint는 최대1024파일/합계8MiB 초기 예산과 남은 startup deadline 안에서만 읽고, 미완료 파일에 부분 hash를 만들지 않는다. Git subprocess도 남은 시간으로 제한·정리한다. Source 탐색 실패는 unknown으로 설명하고 정상 config snapshot을 보존한다. 직렬화한 state를 고정하며 완전 재현이나 reload 이후 상태를 설명한다고 주장하지 않는다. 이는 P1 Explanation의 초기 수집 범위다.
- [ ] **Step 4 — GREEN과 이전 helper 소비자를 확인한다.** 동일 tests와 기존 Measurement/SQLite 관련 unit·integration을 실행해 W01의 v2 경로가 유지되는지 확인한다. 신규/기존 store connection은 유한 busy 값을 명시한다. Schema와 version 변경이 함께 rollback되는지 확인한다.
- [ ] **Step 5 — 커밋한다.** `feat: add completed observation storage with atomic batches`.

## Task W02.2 — 일관 archive와 결정적 변환

**Files:** Create `observation/migration.py`, `tests/test_observation_migration.py`, `tests/integration/observation/test_O04_archive_migration.py`, `tests/integration/fixtures/legacy_observations.py`.

**Interfaces:** `create_archive(source: Path, archive: Path) -> ArchiveReport`; `convert_archive(archive: Path, staging: Path, manifest: Path) -> MigrationReport`; `verify_conversion(archive: Path, staging: Path, manifest: Path) -> VerificationReport`; `legacy_uuid_v7(old_id: str, started_at: str) -> UUID`. Report dataclass의 필드는 아래 manifest 계약을 따른다. 출력 경로는 absent-only다.

- [ ] **Step 1 — 독립적인 legacy fixture와 golden vector를 작성한다.** Versioned v1/v2를 각각 literal SQL로 seed한다. 정상 1행, code 없는 오류 1행, 미완료 1행, 다른 session을 넣는다. V1은 실제 이름 바인딩만, v2는 names/rename 이력까지 보존을 검증한다. V1에 없는 rename 테이블을 꾸미지 않는다. 현재 `call-1` fixture는 잘못된 UUID 거부 사례로 옮긴다.

```python
def test_legacy_uuid_mapping_is_deterministic_and_keeps_start_precision():
    actual = legacy_uuid_v7("00112233-4455-4677-8899-aabbccddeeff",
                           "2026-12-06T00:00:00.123456Z")
    assert str(actual) == "01a248a6-7c7b-7a72-bb9c-2e1ac3e6ab6c"

def test_archive_migrates_only_completed_calls(legacy_case):
    report = legacy_case.archive_convert_verify()
    assert (report.completed, report.incomplete, report.normalized_errors) == (2, 1, 1)
    assert legacy_case.target_error_codes() == [None, "tool_execution_failed"]
    assert legacy_case.target_started_at_us()[0] == 1796515200123456
    assert legacy_case.archive_preserves_source_version_history()
    assert legacy_case.target_capture_statuses() == ["legacy_unavailable"] * 2
```

Fixture methods는 읽기 SQL만 제공한다. Stage 생성은 production converter를 사용하지만 expected rows와 UUID는 독립 literal이다. WAL mode에서 producer commit 후 source connection을 유지해 아직 main에 합쳐지지 않은 완료 행도 archive에서 읽히는지 검사한다. 두 번의 독립 변환은 UUID·원래 metadata·session 그룹이 같아야 하며 새 server 정수값 자체의 동등성을 요구하지 않는다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_observation_migration.py tests/integration/observation/test_O04_archive_migration.py`.
- [ ] **Step 3 — backup과 변환을 구현한다.** 기존 source는 URI `mode=ro`로 열고 `Connection.backup`으로 일관 snapshot을 만든다. Live WAL source에 `immutable=1`을 쓰지 않는다. Archive 검증 후 archive만 변환 입력으로 사용한다. `calls.tool/tid`를 그대로 보존하며 alias lookup으로 이름을 다시 쓰지 않는다. `INNER JOIN` 전에 source FK/고아 response를 검사한다. 모든 원래 session을 별도 legacy server로 매핑하고 unknown 시작·종료·revision은 NULL, state는 `origin=legacy_archive`와 unknown 설명을 담는다. 미완료 session에도 observation을 꾸며 넣지 않는다.

결정적 UUID 알고리즘은 ADR 0003 그대로다. UTC microseconds는 정수 산술로 변환하고 48bit millisecond 범위를 확인한다. `SHA256(b"utility-mcp/legacy-observation/v1\0" + UUID(old_id).bytes)`의 상위 74bit를 v7 payload로 나눈다. UUID 생성자의 `version=4`로 잘못된 입력 bit를 덮어써 검증하지 않는다. Compact hex와 dashed v4를 받아 같은 결과를 내되, 같은 정규화 ID가 두 source 행에 있으면 충돌로 보고 변환을 중단한다. 실패 code NULL/빈 문자열만 지정 코드로 정규화하고, success에 nonempty code가 있는 모순은 실패 보고한다.

- [ ] **Step 4 — GREEN과 실패 보존을 확인한다.** 동일 명령. timezone 없음/잘못된 시각·범위·non-v4·변환 ID 충돌·누락 테이블·unknown version·고아 FK 입력에서는 보고서가 원인을 내고 원본/archive가 보존돼야 한다. Partial stage를 정상 결과로 공개하지 않고, 재시도는 새 staging에 수행한다.
- [ ] **Step 5 — 커밋한다.** `feat: archive legacy stores and convert completed observations`.

## Task W02.3 — 운영자가 실행할 bounded CLI와 검증 manifest

**Files:** Modify `observation/migration.py`; Create `docs/reference/observation-migration.md`; O04와 unit CLI parser cases 보강.

**Interfaces:** `python -m utility_mcp.observation.migration archive|convert|verify`. `archive --source PATH --archive PATH`; `convert --archive PATH --staging PATH --manifest PATH`; `verify`는 같은 세 출력 인자를 받는다. Exit 0은 해당 작업 검증 성공, 2는 인자/지원 입력 오류, 1은 처리 실패다. 운영 전환을 자동으로 수행하지 않는다.

Manifest는 JSON summary와 옆의 `<manifest>.ids.jsonl` mapping이다. Summary에는 `format_version=1`, `conversion_rule=legacy-observation/v1`, source schema, archive SHA-256, 완료/미완료/정규화/실패 수, 검증 상태와 mapping SHA-256을 둔다. JSONL은 원래 session→server ID와 old→new invocation ID mapping을 streaming 기록한다. 전체 DB 크기에 비례하는 Python dict를 한 번에 만들지 않는다. 마지막 완료 marker/해시가 없는 출력은 incomplete다.

- [ ] **Step 1 — 실패 exit와 경로 충돌 테스트를 작성한다.** Source/archive/stage/manifest와 자동 생성 `<manifest>.ids.jsonl` 전부를 검사한다. 같은 파일·hardlink이거나 출력이 이미 있으면 바이트를 바꾸지 않는다. Archive를 mapping 출력 경로로 지정한 반례도 둔다. Staging INSERT 실패 후 verify는 성공하지 않아야 한다.

```python
def test_conversion_failure_never_publishes_target(cli_case):
    before = cli_case.source_digest()
    result = cli_case.convert_with_invalid_completed_id()
    assert result.returncode != 0
    assert cli_case.source_digest() == before
    assert cli_case.archive_is_readable()
    assert not cli_case.manifest_is_verified()
    assert cli_case.active_path_still_contains_legacy_schema()
```

`cli_case`는 임시 경로만 사용해 실제 module CLI를 subprocess로 실행한다. 진단을 stdout MCP와 혼동하지 않으며 이 도구는 offline 관리 CLI다.

- [ ] **Step 2 — RED를 확인한다.** O04의 위 case와 같은 파일의 `test_cli_rejects_existing_or_aliased_output_paths`를 실행한다.
- [ ] **Step 3 — manifest streaming·출력 확정·CLI를 구현한다.** 모든 파생 출력까지 입력/출력 alias를 비교하고 exclusive-create한다. 부모가 다른 파일시스템이면 W05 publish에 사용할 수 없음을 기록한다. 실패 이유는 incomplete manifest에 남기되 verified/완료 marker를 쓰지 않는다. verify는 counts뿐 아니라 모든 변환 metadata·ID mapping·FK·archive checksum을 비교한다. 원래 DB에 Measurement를 생성하지 않는다.
- [ ] **Step 4 — GREEN과 실제 임시 DB CLI 왕복을 확인한다.** Archive→convert→verify가 두 source version 모두 exit 0이고, 장애 사례는 nonzero인지 확인한다. 문서에는 quiesce, 명시적 경로, stage 검증, 아직 publish 불가 상태를 설명한다.
- [ ] **Step 5 — 커밋한다.** `feat: provide verified offline observation migration commands`.

## W02 완료 gate

신규 schema·실제 transaction·archive·모든 변환 입력 정책이 검증돼야 한다. 새 query 결과를 통한 대조와 WAL-safe atomic publish는 W05에서 완성한다. 운영 원본, archive, 변환 manifest를 삭제하지 않는다. W02 통과는 운영 DB 전환 완료를 의미하지 않는다.
