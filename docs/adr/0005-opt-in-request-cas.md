# ADR 0005 — 선택적 요청 캡처와 JCS·Zstandard CAS

- 날짜: 2026-12-07
- 상태: Proposed — 기존 합의의 명세 검토본; 제품 구현 미수행
- 적용: W04 / 캡처 단위 테스트, O01, O02, O03
- 연관: [관측 모델](0003-completed-observations-and-legacy-archive.md), [writer](0004-bounded-observation-writer.md), [조회](0006-observation-query-and-bounded-expansion.md)

## 상황

관측의 요청 내용을 보존하되 저장·처리 비용을 예상할 수 있어야 한다. 응답 본문은 보존하지 않는다. 같은 args를 반복하는 호출은 내용 주소 방식으로 중복 제거하고, 허용하지 않은 도구의 요청이 우연히 다른 호출과 같은 내용이라는 이유로 저장되면 안 된다.

## 결정

### 1. 저장 허용과 캡처 시점

**합의:** 도구 descriptor에서 명시적으로 허용한 요청만 저장한다. 기본은 비활성화다. 후보 필드명은 `capture_request=False`이며 caller의 인자로 우회할 수 없다. 원문 저장 허용과 원문 조회 허용은 독립적이다.

**설계 기본값:** 등록 도구·endpoint 권한·입력 schema 검증을 통과한 뒤, handler가 입력을 변경하거나 기본값을 주입하기 전에 받은 args의 snapshot을 캡처한다. handler가 이후 실패해도 허용된 요청은 저장 대상이다. unknown TID, 거절된 권한/입력, 대상 도구가 없는 discovery는 metadata-only로 시작한다. 조회 도구 자체도 `capture_request=False`로 둔다.

검증 단계가 args를 변경해야 한다면 수신 내용과 검증 후 입력을 분리한다. 캡처 기준을 이미 변형된 입력으로 바꾸지 않으며, snapshot 생성에도 아래 자원 예산을 적용한다.

캡처가 허용되지 않은 호출에는 hash도 만들거나 연결하지 않는다. 다른 허용된 도구를 통해 동일 args의 CAS 행이 이미 있더라도 이 호출의 payload FK는 NULL이다.

### 2. 정규화 내용과 ID

**합의:** 받은 **args만** RFC 8785 JCS로 정규화한 UTF-8 바이트를 보존 대상으로 한다. SHA-256의 32byte digest를 payload ID로 사용한다. TID, endpoint, JSON-RPC request ID는 hash 입력에 넣지 않는다. 호출의 정체성은 observations의 ID·TID·endpoint·server 관계에 남는다.

여기서 원문은 **정규화된 요청 내용**이다. 전송 당시 공백·키 순서·숫자 표기까지 복원하는 wire 원문은 아니다. dict에 도달하기 전에 parser가 버린 중복 키를 복원한다고 주장하지 않는다.

JCS의 UTF-16 키 정렬, 숫자 직렬화, 문자열 규칙을 만족해야 한다. 단순 `json.dumps(sort_keys=True)`를 JCS로 간주하지 않는다. 지원하지 않는 숫자, 비유한 값, 잘못된 Unicode 등을 조용히 반올림·문자열 치환해서 저장하지 않는다. 캡처 실패로 분류하고 원래 도구 입력/결과 계약을 바꾸지 않는다. 정상화된 같은 args는 키 입력 순서와 무관하게 같은 ID를 받으며, 배열 순서는 내용의 일부다.[1]

### 3. 저장 표현과 크기

**합의:** 저장 data의 하드 상한은 **4,096 bytes**다. 압축은 Zstandard를 사용하되 압축이 이득이 없는 작은 요청은 RAW로 보존할 수 있다. hash는 압축 전 JCS 바이트를 기준으로 한다. 이전 16KiB 저장 상한은 이 정책으로 대체된다.

| 항목 | 초기값/방침 | 성격 |
| --- | --- | --- |
| DB data 하드 상한 | 4,096B | 저장 계약 |
| writer의 data 목표 상한 | 3,968B | 행 metadata 여유를 둔 조정값 |
| JCS 처리/복호화 상한 | 40KiB | 초기 자원 예산; 변경 시 codec 읽기 호환 검토 |
| 압축 시도 임계값 | 128B 이상 | 조정값 |
| Zstd compression level | 3 | 조정값 |
| 표현 선택 | 압축이 더 작을 때 ZSTD, 그 외 RAW | 불필요한 팽창 방지 |
| 원문 큐 byte 예산 | 8MiB, 별도 event count 상한 병행 | 조정값 |
| dictionary | 초기 미사용 | 실측 뒤 재평가 |

40KiB는 body 저장 상한이 아니다. capture 입력을 제한된 순회/인코딩으로 다루고 완전한 canonical bytes를 확보할 수 있을 때만 전체 hash를 계산한다. 전체 데이터를 먼저 무제한 생성한 뒤 길이만 검사하는 구현은 캡처 작업의 자원 예산을 증명하지 못한다. 깊이·노드 수·작업 중 임시 버퍼도 구현 계획에서 제한한다. 이미 parser가 만든 입력 객체나 프로세스 전체 메모리까지 8MiB 이하라는 보장은 아니다.

SQLite page가 4KiB여도 body 4KiB가 한 페이지에 들어간다고 약속하지 않는다. 전체 record에는 hash·codec·header가 있고 overflow 조건은 table/index 구조에 따라 다르다. 일반 ROWID와 3,968B 목표는 초기 효율 선택이며 실제 page_size·overflow는 benchmark로 확인한다.[2]

### 4. request_payloads schema와 관계

**설계 기본값:** payload table은 일반 ROWID + STRICT로 두며 다음 논리 제약을 적용한다.

```sql
CREATE TABLE request_payloads (
    id BLOB PRIMARY KEY NOT NULL CHECK (length(id) = 32),
    codec INTEGER CHECK (codec IN (0, 1)),
    data BLOB CHECK (length(data) <= 4096),
    CHECK (
        (codec IS NULL AND data IS NULL)
        OR (codec IS NOT NULL AND data IS NOT NULL)
    )
) STRICT;
```

codec 0은 RAW JCS UTF-8, 1은 ZSTD다. codec/data가 둘 다 NULL이면 완전한 hash는 있지만 body는 저장하지 않은 행이다. 빈 BLOB을 미저장 표현으로 사용하지 않는다.

다음은 저장하지 않는다: 원본·압축 크기 중복 컬럼, 압축률, level, dictionary ID, reference count, created_at. 필요한 크기는 저장된 bytes와 제한된 decode로 계산한다. dictionary를 도입할 때 형식과 수명주기를 별도 설계한다.

### 5. Hash-only와 append-only

**합의:** 완전한 JCS bytes의 hash를 구할 수 있지만 선택한 저장 표현이 운영 상한을 넘으면 hash-only 행을 만들고 observation에서 참조한다. JCS 처리 자체가 상한/입력 문제로 끝나지 않았으면 부분 입력의 hash를 전체 hash처럼 저장하지 않는다.

초기 운용은 append-only다. 자동 retention, 총 DB 크기 상한, 참조 없는 payload 정리 기능을 만들지 않는다. 전체 DB는 계속 증가할 수 있으며 body 개별 상한이 전체 DB 상한을 의미하지 않는다.

예외적으로 hash-only 행에 나중에 정상 body가 확보되면 **NULL → 완전한 body의 단방향 보완**을 허용한다. 이미 저장한 body는 새 압축 level이나 codec으로 덮어쓰지 않는다. 보완은 해당 observation INSERT와 동일 transaction에서 수행하고, 기존 관측의 capture 상태는 바꾸지 않는다.

완전한 body를 수신/복호화했을 때 canonical bytes의 digest가 해당 ID와 일치해야 한다. 같은 hash에 내용이 다르다고 확인되면 기존 데이터를 보존하고 실패로 처리한다. 충돌이 불가능하다고 가정하여 overwrite하지 않는다.

### 6. 호출별 capture 상태와 유실의 구분

**합의:** 원문 미저장 이유는 observations에 남긴다. 실행 오류 코드와 별도다. 상태 이름은 **설계 기본값**이며 숫자 enum을 공개 계약으로 고정하지 않는다.

| request_capture_status | payload FK/body | 의미 |
| --- | --- | --- |
| `stored` | FK 있음, commit 시 body 이용 가능 | 새로 저장하거나 이미 있는 body 재사용 |
| `not_allowed` | FK NULL | opt-in 불허 또는 캡처 대상 단계까지 도달하지 않음 |
| `stored_size_limit` | FK 있음, 해당 시도는 hash-only | 완전한 JCS hash는 확보했으나 저장 body 상한 초과 |
| `source_size_limit` | FK NULL | 캡처 처리 예산을 넘어서 전체 canonical hash 미확보 |
| `canonicalization_failed` | FK NULL | 입력을 JCS로 보존할 수 없음 |
| `resource_exhausted` | 기본 FK NULL | payload 처리/버퍼 예산을 확보하지 못함 |
| `capture_failed` | 기본 FK NULL | 예상 밖 캡처 처리 실패 |
| `legacy_unavailable` | FK NULL | 구형 DB에 원문이 존재하지 않았음 |

기존에 완전한 body가 있고 허용된 호출이 이를 재사용한다면 `stored`로 기록할 수 있다. 반대로 과거 `stored_size_limit` 호출의 payload가 나중에 보완돼도 그 호출 당시 상태는 그대로 남는다. 조회는 호출 상태와 payload의 현재 이용 가능성을 구분한다.

정책상 `not_allowed`, 크기 제한 등은 observation 행 유실로 세지 않는다. JCS 부적합도 요청 내용의 지원 범위를 나타내며 도구 실패를 뜻하지 않는다. 예상 밖 캡처 실패·자원 고갈은 독립 진단을 낼 수 있다. observation 자체가 큐/transaction 실패로 사라지면 capture 상태도 없으므로 ADR 0004의 stderr 신호가 필요하다. 상태를 이용해 실제 저장 실패를 정상적인 미저장으로 바꾸지 않는다.

### 7. 복호화와 손상 처리

복호화는 codec 해석, 누적 출력 40KiB, window 메모리 상한, frame 완전성, digest를 각각 확인한다. **설계 기본값:** ZSTD body는 dictionary 없는 단일 frame이며 trailing bytes/추가 frame을 무시하지 않는다. `max_length` 한 번만 지정했다고 전체 누적 출력과 완전성이 보장되는 것은 아니다.[3]

RAW도 유효한 canonical JSON과 digest를 확인한다. 손상되거나 지원하지 않는 body는 조용히 다른 args로 반환하지 않는다. 조회에서 해당 관련 데이터의 실패를 알리고 기본 observation 결과를 보존하는 정책은 ADR 0006을 따른다.

Python의 `compression.zstd`를 우선 후보로 검토하되 optional module이므로 설치된 런타임에서 지원을 확인한다. 구체적인 JCS package와 Zstandard 구현 선택은 표준 벡터·자원 제한·의존성 비용을 검증하여 구현 계획에서 정한다. 패키지 이름 자체가 정책은 아니다.[3]

## 검증 책임과 삭제할 중복

| 검증 | 소유자 |
| --- | --- |
| opt-in 판정, mutation 전 snapshot, JCS 표준 벡터, codec 선택, 크기 경계 | 단위 테스트 |
| 허용되지 않은 호출이 기존 CAS를 참조하지 않음 | 캡처 정책 단위 + 실제 전달 대표 O01 |
| handler 오류 결과에도 허용된 요청 연결 유지 | O01 |
| 내용 중복 제거, hash-only, 단방향 보완, FK와 관측의 transaction 원자성 | O02 |
| 제한된 decode·손상 탐지 | codec 단위; O03는 조회 결과 처리 대표 사례 |
| 압축률·CPU 비용·page overflow·큐 사용량 | ASV |

같은 JCS 입력 행렬을 전체 MCP subprocess로 반복하지 않는다. 압축률 70% 같은 수치는 보장하지 않는다. 기존 metadata의 request_bytes로 실제 압축률이나 중복 제거율을 추정해 성능 증거로 쓰지 않는다.

## 대안·결과·재평가

매 observation마다 body를 넣는 방식은 단순하지만 반복 요청의 저장 비용이 커진다. 모든 요청을 저장하면 설명력은 늘지만 opt-in 정책과 맞지 않는다. 항상 압축하면 작은 요청이 팽창할 수 있다. hash-only를 버리면 상한 때문에 body를 보관하지 못했다는 동일 내용의 연결 근거가 사라진다.

선택안은 세 테이블의 참조와 capture 상태를 관리하는 비용이 있지만 요청 body 비용을 제한하고 반복 내용을 공유한다. HASH는 권한이 아니며 영구적으로 보존되는 digest도 데이터다. append-only 성장, 실제 작은 요청의 압축 이득, dictionary 운영 비용은 실측 후 재평가한다.

1. [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html): JCS의 입력·정렬·직렬화 규칙.
2. [SQLite file format](https://sqlite.org/fileformat2.html#b_tree_pages), [WITHOUT ROWID](https://sqlite.org/withoutrowid.html): 전체 record와 overflow 조건.
3. [Python 3.15 compression.zstd](https://docs.python.org/3.15/library/compression.zstd.html): optional module, 누적 decode, window와 frame 처리.
