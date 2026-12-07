# W05: 관측 조회와 실제 전환 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 단일 query의 선택적 확장과 실제 서버 lifecycle을 연결하고 검증된 DB만 전환한다.
**Architecture:** Writer와 독립적인 read-only query가 한 transaction에서 base/related를 읽는다. Main은 recorder를 한 번 만들고 닫는다. Offline publish는 변환·검증 완료 후 별도 명령으로만 수행한다.
**Tech Stack:** SQLite read snapshot/keyset, FastMCP, W02 migration/W03 recorder/W04 codec.
**Spec:** [ADR 0006](../../adr/0006-observation-query-and-bounded-expansion.md), [ADR 0003](../../adr/0003-completed-observations-and-legacy-archive.md), [공통 계획](README.md).

## Global Constraints

Query TID 후보는 `measurement.read.observations`, READ/CLOSED, capture false다. Limit20/최대100, include 두 개 모두 false, server gate true/payload gate false다. Base와 related는 같은 읽기 transaction이다. 관련 envelope만 64KiB이며 전체 MCP 응답 상한은 아니다. 손상·권한 실패를 정상 빈 결과로 바꾸지 않는다.

## Review Focus

Cursor의 필터/DB 문맥, 늦은 commit, snapshot 중 CAS 보완, omitted 자체의 예산, reader와 writer 장애의 구분, 불완전한 WAL 파일 교체, 전환 후 새 행을 잃는 rollback을 검사한다.

## Task W05.1 — base query, opaque cursor, 확장 권한

**Files:** Create `src/utility_mcp/observation/query.py`, `tests/test_observation_query.py`, `tests/integration/observation/test_O03_query_store.py`, `tests/integration/fixtures/observation_query.py`.

**Interfaces:** `ReadPolicy(allow_server_expansion=True,allow_payload_expansion=False,related_bytes=65536,max_limit=100)` frozen; `ObservationQuery(path_factory:Callable[[],Path],policy,diagnostics).tool()->Tool`와 공통 `read(...)`. 생성자는 I/O하지 않는다. 모든 실패는 W01의 typed `ApplicationError` 또는 일반 실행 실패로 전달한다.

- [ ] **Step 1 — 입력 unit과 실제 keyset 반례를 작성한다.** Unit은 bool/int 혼동, limit1/100/범위 밖, strict flag/cursor, gate 네 조합과 signed64 밖 server ID를 검사한다. O03은 같은 시각/다른 UUID, 늦은 commit, non-NULL cursor에 include/limit만 바꾼 다음 페이지 성공과 마지막 NULL을 확인한다.

```python
def test_keyset_ties_have_no_duplicates_in_a_fixed_committed_set(query_case):
    first = query_case.query(limit=2)
    second = query_case.query(limit=2, cursor=first["next_cursor"])
    ids = [r["id"] for p in (first, second) for r in p["observations"]]
    assert ids == query_case.expected_ordered_ids
    assert len(ids) == len(set(ids))


def test_cursor_rejects_changed_base_filter(query_case):
    first = query_case.query(tid="fixture.read", limit=1)
    with pytest.raises(ApplicationError) as caught:
        query_case.query(tid="fixture.mutate", cursor=first["next_cursor"])
    assert caught.value.code == "invalid_args"
```

Fixture `query_case`는 real v3 DB/read service, 독립 literal 기대 목록과 `query(**args)`를 제공한다. 파일명에 `?`/`#`가 있는 DB도 열려야 하며 없는 DB는 새 파일 없이 실행 실패한다. DB 교체 후 옛 cursor는 거절하지만 cursor 없는 query는 유효한 새 DB를 읽을 수 있다. 완료가 늦어 이미 지나간 범위에 삽입된 행이 이번 순회에서 빠질 수 있음을 한 반례로 문서화한다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_observation_query.py tests/integration/observation/test_O03_query_store.py`.
- [ ] **Step 3 — read service를 구현한다.** 입력/gate 확인 후 독립 path_factory를 호출한다. `path.resolve().as_uri()+"?mode=ro"`, `uri=True`로 열고 live WAL에 `immutable=1`을 쓰지 않는다. Schema 확인 후 명시적 read transaction 하나로 base/related를 읽는다. SQL은 parameter binding과 허용 필터의 정적 SQL을 쓴다. `started_at DESC,id DESC`, tuple `<`, `LIMIT limit+1`로 마지막 반환 키의 cursor를 만든다.

Cursor v1은 최대2048B ASCII의 strict base64url JSON으로 마지막 시각/UUID16, tid·endpoint·server ID 필터 지문, DB identity, 손상 검사용 checksum을 담는다. 인증 수단은 아니다. Parse 전 길이, 이후 필드/type/range를 검증한다. Server ID·cursor 시각은 bool 제외 signed64로 SQLite bind 전에 거절한다. Limit/include는 filter 지문에서 뺀다. Open 전후 identity가 안정된 연결을 사용하며 문맥 변경은 `invalid_args`, DB/base 읽기 실패는 `tool_execution_failed`, 불허 include는 `access_denied`다.

Envelope는 항상 `observations,servers,payloads,omitted,next_cursor`다. UUID 문자열, digest 소문자hex64, INTEGER server ID, UTC ISO8601 microsecond `Z`/unknown NULL, state/args JSON 값으로 ADR의 공개 필드를 변환한다. 임의 SQL/projection·run_id·alias 해석을 추가하지 않는다.

- [ ] **Step 4 — GREEN을 확인한다.** 위 tests. Include false의 두 배열/누락 배열은 비고 기본 행과 페이지는 그대로다. Typed 오류가 B02 dispatch에서 같은 공개 code가 되는 대표 case를 추가한다.
- [ ] **Step 5 — 커밋한다.** `feat: query observations with bounded keyset pagination`.

## Task W05.2 — 완전한 side-load, 누락 예산, 동일 snapshot

**Files:** Extend query/codec unit/O03; Modify `mcp_adapter.py`에 실제 JSON text 직렬화 helper를 추출한다.

**Interfaces:** `mcp_adapter.json_text(content:Object)->str`는 기존 `ensure_ascii=False,allow_nan=False`와 separator 의미를 보존한다. Query의 budget 계산은 이 동일 helper로 `{servers,payloads,omitted}`를 직렬화한 UTF-8 길이다. Compact envelope 계측/JCS와 섞지 않는다.

- [ ] **Step 1 — 예산·동시 보완 반례를 작성한다.** Shared server/payload를 여러 행이 참조해도 한 번만 담는다. 주입한 작은 budget에서 큰 server를 건너뛰고 뒤의 작은 항목을 반환하며 누락 ID·이유가 모두 남아야 한다.

```python
def test_expansion_keeps_base_and_includes_every_omission(query_case):
    plain = query_case.query(limit=3)
    expanded = query_case.query(limit=3, include_server=True, include_payload=True)
    assert expanded["observations"] == plain["observations"]
    assert expanded["next_cursor"] == plain["next_cursor"]
    related = {key: expanded[key] for key in ("servers", "payloads", "omitted")}
    encoded = json.dumps(related, ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert len(encoded) <= query_case.budget
    assert expanded["omitted"] == {
        "servers": [{"id": 7, "reason": "response_budget_exceeded"}],
        "payloads": [],
    }
    assert expanded["servers"] == [query_case.expected_small_server]
    assert expanded["payloads"] == query_case.expected_payloads
```

기대 server/payload는 완전한 literal이다. 작은 주입 budget도 max100의 worst-case omission을 수용해야 한다. 고정 committed 집합에서 base를 비교한다. Snapshot 반례는 base SELECT 뒤 gate 동안 다른 WAL 연결로 hash-only P를 보완하고 새 행을 commit한다. 원래 query는 P를 hash_only로, 다음 query는 stored로 읽는다. 새 행만 넣어 related snapshot 검증을 대신하지 않는다.

- [ ] **Step 2 — RED를 확인한다.** O03의 위 tests, corrupted body/missing FK target/Unicode budget cases를 실행한다.
- [ ] **Step 3 — 선택과 budget을 구현한다.** Max limit의 최악 omission 공간으로 설정 가능성을 검사한다. 실제 페이지의 non-NULL ID를 dedup해 모두 omitted인 임시 envelope를 만들고 server→payload 순으로 해당 omission을 완전 항목으로 바꿔본다. 바꾼 전체 크기가 예산 안일 때 채택한다. 실제 page보다 많은 ID나 이미 포함한 항목의 omission 공간을 계속 차감하지 않는다. 큰 항목 뒤의 작은 항목도 시도한다. 자기 omission을 해제해야 딱 들어가는 경계 case를 추가한다.

아직 판정하지 않은 ID에는 가장 긴 직렬화 reason을 예약한다. 뒤 항목이 missing으로 밝혀져 reason이 길어져도 앞 항목의 채택 때문에 예산을 넘으면 안 된다. 정확히 맞는 앞 항목+뒤 missing 반례와 실제 최종 byte 상한을 검사한다.

Hash-only는 정상 `availability=hash_only,args=NULL` 항목이다. Codec/내용 손상은 `payload_unavailable`, 없는 FK 대상은 `related_record_unavailable`, 예산 부족은 `response_budget_exceeded`로 omitted에 남긴다. 전자의 두 오류는 독립 진단도 낸다. Body는 W04 decode와 `parse_jcs_json`을 사용해 숫자 의미를 보존한다. Server state도 먼저 제한된 크기를 확인해 decode 비용을 억제하며 부분 JSON으로 자르지 않는다. 불허/NULL FK를 기존 CAS 검색으로 보완하지 않는다. 과거 capture status를 현재 availability로 덮지 않는다.

- [ ] **Step 4 — GREEN을 확인한다.** O03와 query/codec unit. Max100개의 서로 다른 server/payload와 긴 누락 이유를 가진 case, 한글 UTF-8, 경계 딱 맞음/초과를 확인한다. Exact64KiB를 여러 tests에 복제하지 않고 주입 budget으로 계산 의미를 검증한다.
- [ ] **Step 5 — 커밋한다.** `feat: expand observation relations within one read snapshot`.

## Task W05.3 — 실제 main의 단일 lifecycle과 자기 계측

**Files:** Modify `server.py`, `execution.py`, neutral fixtures, B01/B02/O01/R01, README와 `docs/reference/measurement.md`; Retire `measurement.py`, old query tests, v2-only runtime tests/old writer benchmark after consumer update. O04 literal legacy fixtures는 유지한다.

**Interfaces:** `build_server(..., recorder:ObservationRecorder, observation_query:ObservationQuery)`의 두 인자는 필수다. 숨은 기본 recorder 생성/close가 없다. Main이 path/state factory로 start하고 try/run/finally close한다. W01 dispatch가 W03 `observe_invocation` 안에서 Catalog를 실행하며 W04의 hook을 넘긴다. Query는 별도 reader를 소유한다.

- [ ] **Step 1 — production wiring 실패 테스트를 작성한다.** R01은 실제 main에서 두 정상 시작의 다른 server ID와 과거 행 보존을 확인한다. Bootstrap 실패 중 일반 도구 성공/stdout protocol/stderr 신호를 검증한다. O01은 query→drain→다음 query에서 직전 query 기록을 확인한다. 첫 응답에 자기 행은 없어야 한다. 별도 B02/O01은 유효 v3+등록 실패/Disabled/자기 submit 실패에도 seeded 행을 읽고, 읽기 실패는 실행 오류, 불허 gate는 DB open 전 거절임을 확인한다.
- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/integration/test_R01_process_lifecycle.py tests/integration/observation/test_O01_execution_recorder.py tests/integration/test_B02_server_dispatcher.py`.
- [ ] **Step 3 — production 경로를 한 번 전환한다.** Query를 catalog에 등록한다. `UTILITY_MCP_ALLOW_SERVER_EXPANSION`(true), `UTILITY_MCP_ALLOW_PAYLOAD_EXPANSION`(false)은 true/false만 허용해 시작 state에 반영한다. 잘못된 제품 설정/이름 충돌은 observer fallback으로 숨기지 않는다. 고정 환경 입력을 가진 path_factory를 writer와 reader에 각각 전달한다. Writer의 path/mkdir/등록은 제한된 bootstrap, reader의 경로 해석은 query 실행에서 수행한다. Writer 실패/timeout 때문에 필수 query 객체를 만들지 못해서는 안 된다.

Reader는 recorder Active/Disabled에 의존하지 않는다. Query 결과/오류가 결정된 뒤 자기 기록이 실패해도 이를 바꾸지 않는다. Query 실패 신호가 query 재호출을 만들지 않는다. V1/v2 DB를 발견하면 stderr로 명시적 이관 필요를 알리고 기록만 중단한다. 자동 upgrade/dual-write는 없다. Import consumer를 이행한 뒤 옛 Measurement·name history·pair query의 제품/테스트를 제거한다. W07의 새 benchmark를 연결하기 전 옛 private API 의존 case를 active discovery에 남기지 않는다.

- [ ] **Step 4 — GREEN과 기본 회귀를 확인한다.** 같은 tests와 unit/integration 전체, production stdio healthy/failure shutdown을 실행한다. SDK cleanup kill 없는 자발적 exit를 다시 확인한다. 새 DB에서 여섯 endpoint·query를 확인하고 v2 파일은 바이트 보존되는지 확인한다.
- [ ] **Step 5 — 현행 reference/ADR 적용 상태를 갱신하고 커밋한다.** `feat: switch server to completed observation recording`. 실제 운영 DB는 아직 교체하지 않는다.

## Task W05.4 — 검증된 candidate publish와 rollback 절차

**Files:** Extend migration.py/O04/CLI unit, `docs/reference/observation-migration.md`.

**Interfaces:** `publish --archive PATH --staging PATH --manifest PATH --active PATH`. Exit 의미는 W02와 같다. 모든 writer/reader를 멈춘 운영자가 명시적으로 실행한다. CLI가 존재만으로 외부 프로세스 정지를 증명할 수 있다고 주장하지 않는다.

- [ ] **Step 1 — publish 실패 반례를 작성한다.** 미검증 manifest, source 변경, 잘못된 경로/filesystem, busy checkpoint는 교체하지 않는다. Smoke 후 다른 유효 v3로 stage를 바꿔도 거절한다. Rename 직전/직후 실패와 stage가 사라진 재실행에서 active를 판별하고 덮어쓰지 않아야 한다. Rollback backup 실패는 v3 active를 유지하며 WAL-only 새 행도 보존 대상이다.
- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/integration/observation/test_O04_archive_migration.py tests/test_observation_migration.py`.
- [ ] **Step 3 — publish와 runbook을 구현한다.** 구 release/config/경로를 기록하고 모든 접근을 중단한다. 최종 archive와 active의 논리 내용이 다르면 archive부터 재생성한다. 일관 backup으로 만든 **candidate 복제 DB**에서 query smoke한다. 실제 finalized stage도 W02 verify로 extra 행까지 대조한다. Candidate에 smoke 관측을 넣지 않는다.

구·신 연결의 checkpoint가 BUSY 없이 끝나고 sidecar가 교체를 오염시키지 않아야 한다. 살아 있는 `-wal/-shm`은 강제 삭제하지 않는다. Stage는 같은 filesystem의 인접 경로다. Finalized stage·pre-active identity/digest와 manifest를 intent에 보존한 뒤 `os.replace`, 새 연결로 version/FK/mapping을 확인한다. 재실행은 stage 존재 조건보다 먼저 intent와 active 내용을 검사해 rename 이후 상태를 복구한다. 알 수 없는 active는 덮어쓰지 않는다. 다중 파일 전체의 전원 차단 원자성은 보장하지 않는다.

전환 전 실패는 active를 유지한다. Rollback은 새 writer/reader도 다시 중단하고 v3를 항상 일관 backup·검증한다. Observation뿐 아니라 새 server/CAS 변화도 보존한다. Backup 실패 시 중단한다. Legacy archive의 새 인접 복사본을 검증하고 같은 checkpoint/sidecar/atomic replace 절차로 구 release/config를 복구한다. V3를 자동 역변환/병합하지 않고 원본 archive도 덮어쓰지 않는다.

- [ ] **Step 4 — GREEN과 임시 경로 리허설을 확인한다.** v1/v2 각각 archive→convert→verify→publish→새 서버 시작/query→종료/재시작과 publish 실패/rollback을 임시 DB에서 실행한다. 실제 운영 전환은 대상 경로·archive·manifest·후보가 구체화된 별도 실행 gate로 둔다.
- [ ] **Step 5 — 커밋한다.** `feat: publish verified observation stores with recovery guidance`.

## W05 완료 gate

새 main·완료 저장·단일 query·자가 계측·확장 권한·snapshot·유한 shutdown과 전환 리허설이 모두 검증되어야 한다. 구현 완료와 실제 운영 DB 전환을 별도 상태로 보고한다. 다음 W06은 남은 테스트 책임 정리다.
