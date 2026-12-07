# ADR 0003 — 완료 관측, 서버 시작 상태와 Legacy Archive

- 날짜: 2026-12-07
- 상태: Proposed — 기존 합의의 명세 검토본; 실제 archive·이관 미수행
- 적용: W02 / O02, O04, R01
- 연관: [writer](0004-bounded-observation-writer.md), [요청 CAS](0005-opt-in-request-cas.md), [조회](0006-observation-query-and-bounded-expansion.md)

## 상황

현재 v2는 tool identity/name/rename 세 테이블과 calls/responses를 분리하고 session_id/run_id를 저장한다. 새 정책은 이름 변경 연속성보다 실제 호출의 정체성과 실행 상태 설명을 중시한다. 관측은 보조 기능이므로 durable in-progress, 최근 모든 commit의 전원 장애 영속성, 완전한 실행 재현까지 보장하지 않는다.

## 결정

### 1. 완료한 호출당 한 observation

**합의:** application invocation의 최종 결과를 알게 되면 메모리 문맥을 하나의 완료 이벤트로 만들어 제출한다. 정상 결과, 정규화된 오류, 애플리케이션이 관측한 중단이 포함된다. 강제 종료 전에 최종 결과를 관측하지 못한 호출은 새 DB에 남지 않을 수 있다.

`error_code IS NULL`은 성공이다. 실패는 비어 있지 않은 안정적인 application 코드로 표현한다. 별도 outcome 컬럼과 durable in-progress 행은 두지 않는다. 요청/응답 pair의 고아 관계도 새 모델에 만들지 않는다.

**합의:** invocation ID는 UUIDv7 BLOB16으로 저장한다. `started_at`은 별도로 유지하며 UUID 시각으로 대체하지 않는다. elapsed duration은 monotonic clock으로 측정한다. UUID 순서, 시작 시각, 완료 순서, commit 순서는 동일하지 않다.[1]

**설계 기본값:** duration은 application 실행 진입부터 검증·handler·결과 정규화까지의 경과 시간으로 정의한다. 이 구간 안의 동기 캡처 비용은 포함하며, 비동기 큐 대기·DB commit·MCP wire 전송 시간은 포함하지 않는다. handler 함수만의 CPU 시간으로 해석하지 않는다. clock 값이 실패해 유효한 완료 이벤트를 만들지 못하면 유실 신호를 내고 실행 결과를 유지한다.

### 2. 세 테이블과 관계

```mermaid
erDiagram
    server_instances ||--o{ observations : describes
    request_payloads o|--o{ observations : referenced_by
    server_instances {
        INTEGER id PK
        INTEGER started_at
        INTEGER stopped_at
        TEXT git_revision
        TEXT state
    }
    observations {
        BLOB id PK
        INTEGER server_instance_id FK
        TEXT endpoint
        TEXT tid
        INTEGER started_at
        INTEGER duration_ns
        INTEGER request_bytes
        INTEGER response_bytes
        TEXT error_code
        BLOB request_payload_id FK
        TEXT request_capture_status
    }
    request_payloads {
        BLOB id PK
        INTEGER codec
        BLOB data
    }
```

**설계 기본값:** 실제 SQLite 저장형과 nullability는 다음과 같이 정한다. `started_at`/`stopped_at`은 UTC epoch microseconds INTEGER다. 공개 조회의 변환은 ADR 0006이 정의한다.

| 테이블·컬럼 | 저장 계약 |
| --- | --- |
| server_instances.id | `INTEGER PRIMARY KEY`, DB가 할당. 별도 UUID·run_id 없음 |
| server_instances.started_at | 새 시작은 실제 UTC 시각. legacy의 알 수 없는 시작은 NULL 허용 |
| server_instances.stopped_at | 종료 정보를 기록할 수 있을 때만 저장. NULL은 생존 증거가 아님 |
| server_instances.git_revision | 확인 가능한 revision, legacy/확인 불가이면 NULL |
| server_instances.state | NOT NULL JSON object를 담은 TEXT. 유효한 JSON 검사 |
| observations.id | NOT NULL BLOB16 PK, UUIDv7의 표준 byte order |
| observations.server_instance_id | NOT NULL FK → server_instances.id |
| observations.endpoint | NOT NULL, 실제 호출한 공개 endpoint 문자열 |
| observations.tid | 실제 요청 TID. discovery 등 대상 TID가 없는 호출은 NULL |
| observations.started_at | NOT NULL, 실제 시작 시각 |
| observations.duration_ns | NOT NULL, 0 이상 INTEGER |
| observations.request_bytes / response_bytes | 0 이상 INTEGER 또는 안전하게 계산하지 못했을 때 NULL |
| observations.error_code | 성공 NULL, 오류는 빈 문자열이 아닌 TEXT |
| observations.request_payload_id | NULL 또는 request_payloads.id FK |
| observations.request_capture_status | NOT NULL, ADR 0005의 호출별 캡처 결과 |
| request_payloads.* | ADR 0005의 hash-only/RAW/ZSTD 계약 |

세 테이블은 STRICT를 기본으로 한다. payload table은 일반 ROWID table을 사용한다. observation·server의 물리 인덱스 선택은 조회 계획과 실측에 따라 정한다. 모든 오류 코드를 DB CHECK의 고정 enum으로 나열하지 않는다. schema version 관리 방법은 현행 store 관례를 활용하되 변경을 transaction과 함께 적용한다.[2]

삭제하는 컬럼/책임은 run_id, observation의 session_id, outcome, tool_id/target_id 기반 영구 identity, state_hash, 별도 response 원문, 별도 finished_at이다. finished_at이 필요해지면 실제 측정 의미를 먼저 정한다. started_at에 monotonic duration을 더한 값을 실제 wall-clock 종료 시각이라고 주장하지 않는다.

### 3. 서버 시작 상태: P1 Explanation

**합의:** 한 서버 시작에 하나의 server_instances 행을 연결한다. 애플리케이션의 바인딩과 시작 상태는 재시작 전까지 고정한다. 기록 도중 server_instance_id를 새 값으로 바꾸지 않는다. 시작 실패·DB 교체 시 정책은 ADR 0004를 따른다.

관측 행은 INSERT 후 수정·삭제하지 않는다. 서버 행은 등록 후 `stopped_at` 외에 시작 정보를 갱신하지 않는다. payload의 단방향 보완은 ADR 0005의 명시적 예외다. 이 append-only 정책은 애플리케이션 운용 계약이며, 외부 DB 관리자의 임의 변경을 방어하는 감사 원장 수준의 보장은 아니다.

git revision으로 설명 가능한 항목을 별도 컬럼으로 중복 저장하지 않는다. 다만 revision만으로 설명할 수 없는 dirty 내용, 유효 설정, 필요한 실행 환경 정보는 state에 담는다. state_hash 컬럼은 두지 않는다.

**설계 기본값:** state는 `schema_version`을 가진 JSON object로 저장하고, 선택된 유효 설정과 필요한 코드/입력 집합의 fingerprint를 담는다. 모든 환경 변수나 비밀값을 복사하지 않는다. 별도 `.env` 사용을 강제하지 않으며, digest는 당시 내용을 재현할 수 있는 소스 아카이브가 아니다. 저장 전에 불변 값 또는 직렬화한 snapshot으로 고정하여 nested mutable 객체의 사후 변경도 피한다.

SQLite에 JSON 전용 컬럼형을 요구하지 않고 TEXT와 JSON 유효성 검사로 시작한다. 자주 갱신·조회하지 않는 시작 상태이므로 JSONB 최적화를 선행하지 않는다. 애플리케이션의 frozen 상태는 DB 참조 무결성을 대신하지 않으므로 FK를 유지하며, 각 연결에서 FK enforcement를 명시적으로 적용한다.[3][4]

INTEGER PRIMARY KEY로 증가 ID를 할당하고 AUTOINCREMENT는 요구하지 않는다. 현재 append-only 운용에서는 최대 ID 행을 지우지 않는다. 이 ID는 해당 DB 안의 연결 키다. 향후 DB 병합 시 server ID와 FK를 재매핑하고 observation UUID는 보존한다. state가 같다는 이유로 별개의 서버 시작을 합치지 않는다.[5]

### 4. 시작 snapshot의 한계와 HMR

**합의:** 현재는 A안인 startup snapshot이다. 실행 당시 전체 상태의 완전한 재현을 보장하지 않는다. 특히 현재 allowlist reload 이후의 내용까지 시작 state 하나가 설명한다고 약속하지 않는다.

미래 HMR에서는 이전 상태의 호출이 실행 중일 때 새 상태가 활성화될 수 있다. 따라서 그때는 호출 진입 시 세대를 고정하고, 오래 대기한 관측도 원래 세대에 연결해야 한다. reload 실패는 이전 세대를 유지해야 하며, A→B→A에서도 마지막 A는 별개의 활성화 사건이다. 이러한 반례는 향후 generation 모델의 재평가 근거이며 이번에 테이블·HMR 코드를 선구현하지 않는다.

### 5. Legacy Archive와 변환

**합의:** 기존 DB를 일관된 archive로 남긴 뒤 완료된 호출만 새 모델로 옮긴다. 기존 calls/responses/name/rename 정보와 미완료 호출은 archive에 보존한다. 새 모델을 맞추기 위해 과거 정보를 추정하지 않는다.

**설계 기본값:** 현행 프로젝트가 알고 있는 versioned v1/v2를 변환 입력으로 지원한다. 구형 schema는 archive에서 읽어 새 모델로 변환하며 원본에 in-place upgrade를 적용하지 않는다. version 미표기·미지 버전·기대한 구조와 다른 입력은 archive를 보존하고 변환/활성화를 중단한다. 지원 범위를 추측해서 자동 복구하지 않는다.

| 구형 정보 | 새 모델에서의 처리 |
| --- | --- |
| 완료된 call + response | 하나의 observation; 기존 TID·endpoint·시작 시각·duration·크기·코드 보존 |
| response 없는 call | 새 observations에 넣지 않음; archive의 미완료 건수로 검증 |
| 실패인데 error_code가 없음 | 성공 NULL로 옮기지 않음. `tool_execution_failed`로 정규화하고 변환 보고서에 건수 기록 |
| UUIDv4 call_id + started_at | 아래의 버전 있는 변환 규칙으로 v7 BLOB16 생성 |
| session_id | 동일 구형 session을 하나의 legacy server 행에 매핑. 원래 session 문자열은 archive/변환 manifest에 남김 |
| 알 수 없는 실제 서버 시작/종료·revision | NULL; 첫/마지막 관측 시각으로 꾸미지 않음 |
| 과거 effective state | `origin: legacy_archive`와 unknown 항목을 가진 JSON. 현재 설정을 과거 설정으로 복사하지 않음 |
| 요청 body 부재 | payload 참조 NULL, `legacy_unavailable` |
| tool identity/name/rename, run_id | archive만 보존. 새 운영 schema로 복원하지 않음 |

**설계 기본값: legacy UUID 변환 v1.** UTC started_at을 microseconds로 검증하고 millisecond 부분을 v7의 48bit 시각에 둔다. 나머지 74bit는 `SHA-256("utility-mcp/legacy-observation/v1" + NUL + old_uuid_bytes)`의 상위 74bit에서 취하며 version/variant를 v7 형식으로 설정한다. 변환 manifest에 규칙 버전과 old→new ID 매핑을 남긴다. 같은 입력은 재변환해도 같은 ID가 된다.

이는 RFC가 정의한 UUIDv4→v7 표준 변환이 아니라 **프로젝트의 legacy 변환 규칙**이다. 새 실시간 호출의 v7 생성과 분리한다. 해시 절단에 수학적인 무충돌 보장이 있는 것은 아니다. 모든 출력 ID의 중복과 충돌을 확인하며, 내용이 다른 동일 ID를 조용히 overwrite하거나 ignore하지 않는다. 잘못된 UUID·시각·범위나 변환 불가능한 완료 기록이 있으면 전환을 중단하고 manifest에 원인을 남긴다. 원본은 archive에서 보존된다.[1]

대안은 정상 v7을 생성한 뒤 old→new 매핑 자체를 재사용하는 방식이다. 독립적인 재변환에도 같은 결과를 얻으려면 매핑 파일에 의존하므로 결정적 변환을 기본값으로 제안한다. 이 비트 규칙은 이번 명세의 작성자 선택이다.

### 6. 안전한 전환 gate

1. 서버/기존 writer를 중지하여 기록 원천을 고정한다. 활성 DB가 WAL을 쓰면 main 파일만 임의 복사하지 않는다. SQLite backup API 등으로 일관된 archive를 만들고 읽기 검증한다.[6]
2. archive를 변환 입력으로 고정하고, 별도의 새 DB에 schema·legacy server 행·완료 observations를 만든다. 반복 실행은 동일 규칙과 별도 임시 결과를 사용한다.
3. 완료/미완료/정규화/실패 건수, ID 매핑, 선택한 metadata의 동등성, 참조 무결성, 새 query 결과를 검증한다. 비교에서 server 정수 ID 자체가 같아야 한다고 요구하지 않는다.
4. 새 writer·query·종료 정책과 해당 테스트가 준비된 뒤 전환한다. 실패한 임시 DB를 활성 경로로 공개하지 않는다. 같은 파일시스템의 atomic publish 등 구체적인 교체 절차는 구현 계획에 기록한다.
5. archive·변환 manifest를 남기고 새 서버를 시작한다. 원본/archive 삭제나 자동 retention은 이 작업에 포함하지 않는다.

변환 준비 단계와 운영 전환은 구분한다. 부분 변환 실패는 archive/source를 손상시키지 않아야 한다. 전환 후 새 DB에 기록이 추가된 뒤에는 단순 경로 복귀가 새 기록을 되돌려 주지 않으므로, 재전환 시 새 기록도 별도 보존한다. 영구 dual-write를 요구하지 않는다.

## 대안과 결과

현재 pair 모델은 미완료 흔적을 남기지만 큐/트랜잭션 조합과 조회 의미가 복잡하다. 완료 모델은 한 호출의 논리 단위를 명확히 하고 batch에 적합하지만 crash 직전 미완료 호출을 복구하지 못한다. 이 유실은 선택한 관측 수준에 포함된다.

서버 UUID는 향후 병합이 편하지만 사용자는 지역 INTEGER를 선택했다. frozen만 사용하면 외부 DB 변경이나 잘못된 FK 연결을 막지 못하므로 DB 관계 검증을 함께 둔다. in-place 파괴적 이관 대신 archive를 선택하여 미완료와 이름 이력은 운영 schema 밖에서 보존한다.

## 수용 기준

O02는 완료 이벤트의 일관된 한 행 저장, FK, 실패 시 불변성을 확인한다. O04는 일관된 archive, 결정적 UUID 매핑, 완료 기록의 동등성, 알 수 없는 정보의 정직한 표현, 실패 시 비공개 임시 결과를 확인한다. R01은 새 시작이 별도 server 행에 연결되는 실제 startup wiring을 확인한다. UUID 비트·시각 변환의 세부 입력 행렬은 단위 테스트로 소유한다.

raw TID와 endpoint/server_instance_id가 실제 호출 문맥과 일치하는지는 O01이 검증한다. 이름 변경 연속성, 과거 alias로 현재 호출 가능성, 정확한 DB 연결 개수는 수용 기준이 아니다.

## 재평가 조건과 근거

HMR, 자동 retention, 다중 DB import를 실제로 구현할 때 server generation·정수 ID remap·archive 수명을 재평가한다. UUID만으로 commit 순서나 완전한 페이지 탐색을 약속하지 않는다.

1. [RFC 9562 §4, §5.7](https://www.rfc-editor.org/rfc/rfc9562.html#section-5.7): UUID 표현·v7 layout. 표준 migration recipe는 제공하지 않는다.
2. [SQLite STRICT tables](https://sqlite.org/stricttables.html).
3. [SQLite JSON functions](https://sqlite.org/json1.html): TEXT/JSONB는 저장 표현 선택이다.
4. [SQLite foreign keys](https://sqlite.org/foreignkeys.html): 연결별 enforcement 설정.
5. [SQLite AUTOINCREMENT](https://sqlite.org/autoinc.html): INTEGER PRIMARY KEY와 non-reuse 요구의 차이.
6. [SQLite Backup API](https://sqlite.org/backup.html): 일관된 별도 DB snapshot.
