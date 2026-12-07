# ADR 0006 — 관측 중심 조회와 제한된 관련 데이터 확장

- 날짜: 2026-12-07
- 상태: Proposed — 기존 합의의 명세 검토본; 제품 구현 미수행
- 적용: W05 / 조회 단위 테스트, O03, 대표 B02/O01
- 연관: [관측 모델](0003-completed-observations-and-legacy-archive.md), [요청 CAS](0005-opt-in-request-cas.md), [writer](0004-bounded-observation-writer.md)

## 상황

현재 조회는 이름 이력과 run_id를 사용한 calls/responses 응답이다. 새 모델은 observation 한 행이 중심이며 필요한 경우에만 서버 상태나 요청 내용을 함께 읽고자 한다. 연관 테이블이 생겼다는 이유로 public TID를 각각 만들거나 범용 리소스/SQL 인터페이스로 확대하지 않는다.

## 결정

### 1. 관측 중심의 단일 TID

**합의:** query는 한 TID로 시작한다. `include_server`와 `include_payload`는 호출자가 명시하며 기본 false다. 플래그를 켜도 기본 observations의 구조·필터·정렬·페이지 의미가 달라지지 않는다.

**설계 기본값:** 공개 TID 후보는 `measurement.read.observations`이고 Effect는 READ, World는 CLOSED다. canonical-only 정책에 맞춰 기존 query TID의 영구 alias를 약속하지 않는다. 명칭과 소비자 갱신은 W05 구현 계획에서 함께 확정한다.

| 입력 | 의미 | 초기 기본값 |
| --- | --- | --- |
| `tid` | 실제 요청 TID의 exact match. 이름 변경 이력을 해석하지 않음 | 필터 없음 |
| `endpoint` | 실제 endpoint exact match | 필터 없음 |
| `server_instance_id` | 해당 DB의 server 시작 ID | 필터 없음 |
| `limit` | observation 개수 | 20, 최대 100 |
| `cursor` | 이전 페이지의 opaque cursor | 없음 |
| `include_server` | 해당 페이지의 서버 상태 요청 | false |
| `include_payload` | 해당 페이지의 요청 내용 요청 | false |

이 표의 구체적인 필드 집합과 초기 개수는 작성자의 최소 인터페이스 선택이다. arbitrary SQL, 임의 projection/join, 집계 DSL, raw payload ID만으로 직접 가져오는 API는 만들지 않는다. error/time 범위 검색은 실제 사용 요구에 따라 추가할 수 있으나 이번 필수 기능은 아니다.

### 2. 고정 응답 envelope

**합의:** related data는 별도 배열로 side-load하고 ID별 중복 제거한다. 한 observation마다 같은 server state나 body를 중복 중첩하지 않는다.

```json
{
  "observations": [],
  "servers": [],
  "payloads": [],
  "omitted": {"servers": [], "payloads": []},
  "next_cursor": null
}
```

include가 false면 해당 배열과 omitted 배열은 비어 있다. 요청하지 않은 확장을 “누락”이라고 표시하지 않는다.

**설계 기본값: 공개 행 표현.**

| 배열 | 요소의 필드/표현 |
| --- | --- |
| observations | `id`, `server_instance_id`, `endpoint`, `tid`, `started_at`, `duration_ns`, `request_bytes`, `response_bytes`, `error_code`, `request_payload_id`, `request_capture_status` |
| servers | `id`, `started_at`, `stopped_at`, `git_revision`, `state` |
| payloads | `id`, `availability`, `args` |

observation ID는 UUID 표준 문자열, payload ID는 소문자 64자리 hex, server ID는 정수로 노출한다. 시각은 UTC ISO 8601 microsecond 문자열이며 모르는 시각은 NULL이다. state/args는 JSON 값으로 반환한다. payload availability는 `stored` 또는 `hash_only`; hash-only의 args는 NULL이다. 응답 body는 저장하지 않으므로 반환하지 않는다.

capture 상태는 **그 호출 당시 결과**, availability는 **현재 CAS의 내용 상태**다. 과거 크기 제한 때문에 hash-only였던 payload가 나중에 보완될 수 있어 두 값은 의도적으로 다를 수 있다.

### 3. P1 서버 수준 확장 허용

**합의:** caller의 include 플래그 외에 서버의 두 독립 허용 설정을 둔다. 금지된 확장을 true로 요청하면 전체 query를 `access_denied`로 거절한다. 요청한 내용을 조용히 빈 배열로 대체하지 않는다. 사용자/역할별 ACL이나 별도 인증 시스템으로 확대하지 않는다.

**설계 기본값:** `allow_server_expansion=true`, `allow_payload_expansion=false`로 시작한다. 두 caller include의 기본값은 항상 false다. 실제 설정 이름은 구현 재량이며, 값은 시작 state에 설명 가능하게 반영한다.

저장 opt-in과 읽기 gate는 별개다. 조회 gate가 열려도 특정 호출의 payload FK가 NULL이면 같은 args의 다른 CAS 행을 추측해서 연결하지 않는다.

### 4. Q35 P1 Bounded Expansion

**합의:** 관련 데이터는 별도 byte 예산 안에서 반환한다. 예산 때문에 기본 observation을 줄이거나, state/args JSON의 중간을 잘라 반환하지 않는다. 반환하지 못한 요청 대상은 ID와 이유로 알린다.

**설계 기본값:** 관련 데이터 예산은 64KiB이며 `servers`, `payloads`, `omitted`를 담은 실제 직렬화 JSON의 UTF-8 byte 수로 계산한다. 기본 observations와 protocol envelope는 이 예산 밖이다. 따라서 전체 MCP 응답이 64KiB 이하라는 계약은 아니다.

dedup한 요청 대상의 누락 ID·이유를 모두 담을 수 있도록 예산/최대 limit 설정을 검증하고 그 공간을 먼저 확보한다. 이후 완전한 항목만 추가한다. 선택 순서는 페이지에서 처음 등장한 server ID, 그 다음 payload ID 순서를 기본으로 하며 같은 입력에 결정적이다. 큰 한 항목이 맞지 않으면 그것을 생략하고 뒤의 작은 항목을 담을 수 있다. 정확한 순서는 구현 설정으로 조정 가능하되 누락은 명시한다.

| 상황 | 결과 |
| --- | --- |
| 포함하면 관련 데이터 예산 초과 | omitted에 ID + `response_budget_exceeded` |
| hash-only CAS 행 | payloads에 availability=hash_only, args=NULL. 저장 실패라고 표시하지 않음 |
| 손상/지원 불가 codec/body | 기본 observation 보존, omitted에 ID + `payload_unavailable`, 독립 진단 |
| FK 대상 행이 실제로 없음 | 정상적인 policy skip으로 취급하지 않음. ID + `related_record_unavailable` 및 무결성 진단 |
| include=false | 확장/누락 배열 비움 |
| 서버 설정상 include 금지 | query 전체 `access_denied` |

body decode의 누적 출력·window·digest 검사는 ADR 0005를 따른다. 서버 state도 byte 예산을 소모하며, state 한 건이 크다고 기본 observation까지 반환하지 못하게 하지 않는다.

### 5. 조회 시점과 페이지 의미

**합의:** query 호출도 다른 도구와 동일하게 계측한다. 자기 요청 원문은 기본 저장하지 않는다. 완료한 observation을 기록하는 모델이므로 자기 자신의 아직 실행 중인 기록을 이번 조회 결과에서 볼 수는 없다.

**설계 기본값:** 한 query 내에서 기본 행과 관련 행은 같은 읽기 snapshot을 사용한다. 여러 페이지를 통틀어 장시간 DB snapshot을 유지하지 않는다. 정렬은 `started_at DESC, id DESC`이고 cursor는 마지막 키와 필터 문맥을 담은 opaque 값이다. 변경된 필터와 맞지 않거나 손상된 cursor는 `invalid_args`다.

이는 **조회 시 commit된 데이터에 대한 best-effort keyset 탐색**이다. 느린 호출은 오래된 시작 시각으로 나중에 commit될 수 있다. 그런 행이 다음 페이지에 새로 보이거나 이미 지나온 범위에 들어와 이번 순회에서는 빠질 수 있다. UUIDv7이나 시작 시각으로 commit 순서·모든 늦은 완료 기록의 무누락을 보장하지 않는다. 완전한 export/change-feed가 필요해질 때 commit 순번이나 명시적 snapshot API를 재평가한다.

DB 교체로 cursor의 저장소 문맥이 달라졌다고 확인되면 기존 cursor를 계속 사용하지 않는다. include 플래그만 바꾸는 것은 base 필터·cursor 의미를 바꾸지 않는다. 테스트에서는 통제된 동일 committed 집합에 대해 base 결과 불변을 검증하여 query의 자기 계측이나 동시 writer 효과와 구분한다.

### 6. 관측 실패와 query 실패의 차이

기록 비활성 상태와 읽기 가능 여부는 별개다. 유효한 저장소에서 읽을 수 있다면 query는 동작할 수 있다. DB를 열거나 기본 observation을 읽을 수 없으면 정상 빈 결과로 위장하지 않고 application 오류로 반환한다. 새 전용 코드가 필요하지 않은 초기안은 기존 `tool_execution_failed`를 사용한다.

이것은 “관측 실패가 일반 도구 결과를 바꾸지 않는다”는 정책의 예외가 아니다. 해당 도구의 본래 기능이 DB 조회이므로 읽기 실패가 그 실행 결과다. query 자신의 기록에 실패하더라도 이미 계산된 조회 결과/오류를 다시 바꾸지 않는다. 실패 로깅이 query를 재호출하여 재귀 계측을 만들지 않는다.

### 7. request_bytes / response_bytes

**합의:** 기존 Application Envelope 크기 의미를 유지한다. 실행 입력은 `{tid,args}`, discovery는 `{query}`, 응답은 structured payload를 기준으로 한다. compact sorted UTF-8 JSON 크기이며 full MCP wire나 args-only JCS 크기와 다르다.

예상 밖 직렬화/자원 문제로 안전하게 계산할 수 없으면 NULL로 둔다. 접두사만 읽고 전체 크기처럼 기록하지 않는다. 새 endpoint의 이름과 wrapper 변경이 크기 비교에 주는 영향은 benchmark에서 설명한다. query 확장이 커지면 이 query의 response_bytes도 달라질 수 있지만 응답 원문은 저장하지 않는다.

## 검증 책임

| 정책/반례 | 주된 검증 |
| --- | --- |
| include를 켰더니 base schema·행·정렬·page가 바뀜 | O03, 고정 committed fixture |
| 같은 parent/body가 여러 번 실림 | O03의 ID별 중복 제거 |
| 예산 때문에 JSON 일부만 실림·누락이 숨겨짐 | O03의 완전 항목 + 명시적 ID/이유 + UTF-8 예산 |
| 접근 불허인데 payload가 반환됨 | gate 단위 행렬 + 대표 B02 전달 |
| body 손상을 정상 args로 반환 | codec 단위 + O03 처리 반례 |
| query만 계측되지 않거나 자기 진행 중 행을 요구 | O01 대표 연결 |
| UTF-8 크기를 문자 수/JCS size와 혼동 | envelope 크기 단위 + O01 전달 |

모든 필터/limit/flag 조합마다 stdio 서버를 다시 띄우지 않는다. 기존 이름 이력·run_id query 테스트를 새 모델의 계약으로 옮기지 않는다. 정확한 초기 20/100/64KiB를 다수 통합 테스트에 복제하지 않고 주입한 예산의 경계 동작을 확인한다.

## 대안·결과·재평가

server/payload별 TID는 각 리소스의 독립 사용성이 높지만 지금은 추가 공개 표면과 권한/오류 계약을 늘린다. 자유로운 resource dispatcher는 유연하지만 query language 설계로 범위가 커진다. 선택안은 한 번의 관측 조회를 중심으로 설명력을 확장하며, default 응답 비용은 작게 유지한다.

완전한 시점 export, 서버 단독 목록, payload 관리, 사용자별 권한이 실제로 필요해질 때 분리 API를 재평가한다. 현재의 best-effort 조회를 감사 원장이나 무누락 동기화로 홍보하지 않는다.

## 근거

- 이 ADR의 조회 envelope·확장 예산·권한 수준은 대화에서 선택한 프로젝트 정책이며 외부 표준이 강제하는 형식이 아니다.
- [SQLite isolation](https://sqlite.org/isolation.html): 한 읽기 transaction의 관측 범위를 설명하는 근거. 여러 API 호출에 자동으로 같은 snapshot이 이어진다는 뜻은 아니다.
- [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html): CAS 내용 크기와 기존 application envelope 크기를 구분하는 근거.
- 현행 query·크기 계산: `src/utility_mcp/measurement.py`, `execution.py`; 확인 버전은 [인덱스](README.md)에 기록.
