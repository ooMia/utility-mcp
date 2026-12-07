# ADR 0004 — 실패를 격리하는 배치 writer와 제한된 수명주기

- 날짜: 2026-12-07
- 상태: Proposed — 기존 합의의 명세 검토본; 제품 구현 미수행
- 적용: W03 / O01, O02, R01, S01
- 연관: [관측 모델](0003-completed-observations-and-legacy-archive.md), [요청 CAS](0005-opt-in-request-cas.md)

## 상황

현재 writer는 SQL 이벤트마다 commit하며, 큐가 비거나 연결당 64개 commit에 도달하면 연결을 닫는다. 요청·응답은 별도 이벤트이고 close는 queue stop marker 삽입과 thread join을 무제한 기다린다. 초기 DB/이름 등록 오류나 계측 코드의 예외가 도구 제공까지 방해할 여지도 있다.

관측의 목적은 실행을 설명하는 것이다. 관측을 위해 도구의 가용성이나 종료 가능성을 희생하지 않는다. 동시에 “best effort”를 이유로 데이터 모순이나 모든 기록 실패의 침묵을 허용하지 않는다.

## 결정

### 1. 보장 수준

| 합의한 정책 | 보장 | 허용하는 한계 |
| --- | --- | --- |
| 실패 격리 | 관측 장애가 원래 도구 성공/오류 결과를 바꾸지 않음 | 일부 또는 전체 호출의 관측 유실 |
| P1 Observable loss | 유실·기록 실패 발생을 독립적으로 확인 가능 | 정확한 개수·세부 원인별 통계는 보장하지 않음 |
| P1 Logical integrity | 실패 transaction이 저장된 정합성을 깨지 않음 | 실패 batch 전체 폐기, 전원/시스템 장애 시 최근 commit 유실 가능 |
| 후속 진행 | 저장소가 정상화되면 이후 정상 batch 저장 가능 | 이전 batch의 개별 정상 행 구제나 무제한 재시도 없음 |
| P1 Bounded graceful shutdown | 정해진 전체 예산 안에서 배출을 시도하고 종료 경로 반환 | 시간 초과 시 미처리 관측 유실 |

dispatch/handler 실패는 유실이 아니라 유효한 실행 결과다. observer가 건강하면 해당 오류 코드를 저장한다. observer도 실패하면 원래 오류 응답을 유지하고 별도의 기록 실패 신호를 낸다.

### 2. 인입과 batch

완료 이벤트에는 invocation ID, 불변 server 바인딩, 실제 TID/endpoint, 시각·경과시간·크기·코드와 선택적 payload 후보를 담는다. 호출 경로는 DB commit이나 큐 공간이 생길 때까지 기다리지 않는다. 큐 인입은 짧고 제한된 작업이며 포화되면 해당 관측을 버릴 수 있다.

항목 수 상한과 payload byte 예산을 함께 적용한다. 캡처한 객체나 입력 참조를 무제한 보유하지 않는다. batch는 건수 도달 또는 첫 대기 이벤트 이후 시간 예산 도달 중 먼저 충족한 조건에서 flush한다. idle이 길어도 소수 이벤트가 무기한 대기하지 않는다. 큐가 비었다고 매번 연결을 닫아야 한다는 계약은 없다.

한 batch의 payload 참조 준비·hash-only 보완·observations INSERT는 하나의 transaction에서 처리한다. 이미 시작 시 확정된 server 행을 참조한다. batch 실패 시 전체를 rollback하고 폐기할 수 있으며 손실 신호를 남긴다. 다음 batch를 처리하는 데 실패한 batch의 상태가 남아서는 안 된다.

관측 ID 충돌 시 다른 내용을 기존 행에 덮어쓰지 않는다. 같은 완료 이벤트의 중복 제출을 허용할지와 재시도 방법은 구현 계획에서 정하되, 서로 다른 호출을 같은 행으로 합치지 않는 것이 계약이다. request/response pair의 “첫 응답 승리” 정책을 새 모델에 이식하지 않는다.

### 3. 실행 경로에서의 실패 격리

관측 생성, 크기 계산, 요청 캡처, 큐 제출, writer 오류 각각을 실행 결과와 분리한다. 오류를 격리한다는 이유로 handler의 cancellation이나 중단 의미를 삼키지 않는다. 관측할 수 있는 중단만 적절한 코드로 제출하며, 종료 시점에 결과를 알 수 없는 호출의 완료 행을 꾸미지 않는다.

startup 격리는 recorder 객체 생성·관측 디렉터리 준비·schema/server 등록까지 포함한다. 반면 잘못된 제품 Catalog 구성이나 서로 충돌하는 도구 등록까지 “관측 실패”로 감싸 숨기지 않는다. 제품 구성 검증과 관측 저장 준비를 분리한다.

### 4. DB 바인딩과 재연결

**합의: Q32 P1, Q33 P1.**

| 상태·사건 | 다음 동작 | 재시작 전 자동 회복 |
| --- | --- | --- |
| 시작 등록 성공 | DB identity와 server_instance_id 고정, 기록 시작 | 정상 운용 |
| 시작 준비/등록 실패 | 기록 비활성화, stderr 실패 출력, 일반 도구 제공 | 없음 |
| 동일 DB의 일시 쓰기/연결 실패 | 실패 batch 정리·진단, 제한된 재연결 후 후속 batch 시도 | 가능 |
| DB 교체가 확인됨 | 기록 비활성 상태로 고정, stderr 실패 출력 | 없음 |
| shutdown | 새 인입 중지, 남은 예산 안에서 flush 시도 | 해당 시작은 종료 |

새 DB에 같은 숫자의 server ID가 존재해도 원래 바인딩이라고 간주하지 않는다. 재연결은 기존 DB와 기존 server 행에만 허용한다. 기록할 곳을 찾았다는 이유로 새 server 행을 만들거나 등록 실패 후 지연 할당하지 않는다.

**설계 기본값:** 파일 기반 저장소의 startup identity를 pin하고 실제 연결 재사용/재개방 시 확인한다. 현재 플랫폼의 device/inode 등으로 확인 가능한 교체를 검출하되, 경로 조회와 사용 사이의 모든 경쟁이나 같은 inode의 임의 overwrite까지 막는 강한 탐지 체계는 이번 P1 범위가 아니다. 확인하지 못한 상태를 “동일 DB 확인”으로 취급해 신규 schema를 자동 생성하지 않는다. 일시 stat/접근 실패와 확인된 교체를 구분한다.

```mermaid
stateDiagram-v2
    [*] --> Starting
    Starting --> Active: 등록 성공
    Starting --> Disabled: 등록 실패
    Active --> Recovering: 일시 저장 실패
    Recovering --> Active: 동일 DB 정상화
    Active --> Disabled: 교체 확인
    Recovering --> Disabled: 교체 확인
    Active --> Closing: 종료
    Recovering --> Closing: 종료
    Disabled --> Closing: 종료
    Closing --> [*]: 유한 예산 종료
```

Disabled에서 Active로 돌아가는 화살표는 없다. 서버 재시작은 새로운 lifecycle이다.

### 5. 독립적인 실패 신호

**합의:** stdio 서버의 진단은 stderr로 출력한다. stdout에는 MCP 프로토콜 메시지만 쓴다. DB에 기록 실패 행을 넣는 것만으로 유실 확인을 구현하지 않는다. 그 DB 자체가 실패할 수 있기 때문이다.

설계 기본값은 시작 등록 실패/DB 교체 시 상태 전환 오류 로그, batch 실패/포화/종료 timeout 시 제한된 빈도의 경고다. 정확한 문자열·로그 필드 순서·유실 count는 제품 테스트로 고정하지 않는다. 반복 실패의 로그 폭주를 방지하되 최초 실패나 상태 전환의 증거를 감추지 않는다.

정책상 요청 원문을 저장하지 않은 것은 정상 capture 상태다. 큐 포화로 observation 자체를 잃은 사건, 캡처 처리의 실제 실패, 저장 실패와 구분한다. payload 내용이나 유효 설정의 비밀값을 진단 메시지에 덤프하지 않는다. 진단 출력 자체도 호출·종료 경로를 무기한 막지 않도록 한다. OS 강제 종료로 프로세스가 어떤 신호도 내보낼 기회가 없는 경우까지 로그 보존을 보장하지 않는다.

### 6. 종료 예산

종료를 시작한 하나의 monotonic deadline을 사용한다. queue stop marker 삽입, lock 획득, DB busy/retry, flush, connection 정리, worker join이 모두 그 남은 예산을 소비한다. `join(timeout)` 하나만 붙이고 그 앞의 큐 삽입에서 무한 대기하면 계약 위반이다.

정상 저장소에서는 대기 중인 완료 이벤트를 저장하려고 시도한다. deadline이 지나면 미처리 이벤트를 유실할 수 있으며 이를 알린다. 새로운 무제한 flush/retry를 시작하지 않는다. 이미 진행 중인 I/O의 취소 가능성과 프로세스 종료를 막지 않는 worker 소유 방식은 구현 계획에서 다루고 실제 process 경계에서 검증한다. `stopped_at` 저장 실패가 종료를 연장해서는 안 된다.

### 7. 초기 설정과 구현 재량

| 항목 | 방침 |
| --- | --- |
| journal/synchronous | WAL + 명시적 NORMAL을 초기 방침으로 사용 |
| transaction | batch 하나를 한 transaction으로 commit |
| batch 건수·flush 주기 | 상호 독립 설정으로 구현 계획과 ASV에서 결정 |
| busy/retry/종료 시간 | 모두 유한하며 전체 deadline에 종속. 정확한 값은 튜닝 |
| 연결 재사용 | 단일 writer 중심. 정확한 연결 횟수는 계약 아님 |
| 원문 큐 예산 | 초기 8MiB 및 별도 event count 상한; ADR 0005 참조 |

WAL/NORMAL은 전원·시스템 crash 후 일부 commit의 durability를 포기할 수 있지만 논리적 transaction 무결성과 성능을 함께 목표로 하는 선택이다. 잃을 수 있는 시간을 “최근 몇 초”나 “항상 마지막 checkpoint 이후만”으로 고정하지 않는다. DEFAULT PRAGMA 문자열을 제품 보장으로 테스트하지 않는다.[1]

현행 `full_sync=False`는 NORMAL을 설정하지 않고 FULL 설정을 생략할 뿐이다. 후속 구현에서는 옵션 의미를 명시적으로 정의하고, 공용 helper의 명시적 옵션 계약은 S01에서 검증한다.

## 수용 기준과 반례

| 누락되면 생길 문제 | 확인할 결과 | 소유자 |
| --- | --- | --- |
| writer가 막혀 도구 응답도 멈춤 | gate가 닫힌 동안에도 호출이 완료됨 | O01 |
| 관측 예외가 원래 오류를 덮어씀 | 성공과 실패 양쪽의 원래 결과 유지 | O01 |
| batch 일부만 남거나 FK가 끊김 | 실패 transaction 전체 rollback, 이전 정상 행 보존 | O02 |
| 실패 후 writer가 계속 실패 상태 | 이후 정상 batch의 commit 확인 | O02 |
| 큐 포화/쓰기 실패를 정상으로 오해 | DB와 독립적인 실패 witness 확인 | O01/O02의 각 원인 경로 |
| startup 관측 실패로 서버가 죽음 | 일반 도구 호출 가능, 기록은 비활성, stderr 신호 | R01 |
| 다른 DB의 같은 server ID에 기록 | 교체 확인 후 기록 중단, 재바인딩 없음 | O02 + 실제 wiring 대표 R01 |
| full queue나 stuck I/O 때문에 종료 불가 | 실제 프로세스가 유한 테스트 상한 안에 종료 | R01 |

정상 shutdown과 timeout 반례를 모두 유지한다. 시간 제약은 무제한 대기를 잡기 위한 충분한 여유를 가진 상한이며 성능 benchmark가 아니다. exact dropped count, 남은 큐 분포, connection open 횟수는 assertion에서 제거한다.

## 대안·결과·재평가

동기 기록은 손실을 줄이지만 도구 지연을 DB와 결합한다. 모든 실패 행을 구제하는 writer는 복잡성과 대기 시간을 늘린다. 무제한 drain은 종료를 저장 장애에 종속시킨다. 선택안은 유실을 허용하되 무결성·실패 가시성·후속 진행을 보호한다.

관측을 회계·감사 원장처럼 사용하거나 엄격한 무손실 요구가 생기면 이 결정을 재평가한다. 현재 P1에 P2 재바인딩이나 정확한 유실 accounting을 조용히 추가하지 않는다.

1. [SQLite synchronous](https://sqlite.org/pragma.html#pragma_synchronous), [WAL](https://sqlite.org/wal.html): NORMAL의 무결성과 durability 범위.
2. 현행 구현: `measurement.py`, `execution.py`, `server.py`, `sqlite_utils.py`; 버전은 [인덱스](README.md)에 기록.
