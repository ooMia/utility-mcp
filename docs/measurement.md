# 호출 계측

`list_tools`와 `exec_tool`은 핸들러를 실행하기 전에 요청 이벤트를, 결과를 반환하기 전에 응답 이벤트를 제출한다. 두 이벤트는 같은 `call_id`로 연결한다. writer는 호출 경로와 독립적으로 SQLite에 기록하므로 도구 응답은 커밋 완료를 기다리지 않는다.

```mermaid
sequenceDiagram
    participant C as 호출자
    participant S as MCP 서버
    participant Q as FIFO 큐 (1,024개)
    participant W as 단일 writer
    participant D as SQLite

    C->>S: list_tools 또는 exec_tool
    par 호출 경로
        S->>Q: 요청 제출 시도
        S->>S: 핸들러 실행
        opt 요청 제출이 수락됨
            S->>Q: 같은 call_id로 응답 제출 시도
        end
        S-->>C: 도구 결과 반환
    and 저장 경로
        loop 수락된 이벤트
            Q->>W: 제출 순서로 전달
            W->>D: 이벤트별 INSERT 및 커밋 (WAL/FULL)
        end
    end
```

## writer 연결 수명

```mermaid
flowchart TD
    take{"큐에서 꺼낸 항목"}
    take -->|종료 표식| stop["연결 닫기 · writer 종료"]
    take -->|큐가 비어 있음| idle["연결 닫기 · 항목 대기"]
    idle -->|항목 도착| take
    take -->|이벤트| check{"DB 파일과 연결 상태 확인"}
    check -->|같은 파일 · 연결 사용 가능| write["이벤트 1개 INSERT 및 커밋"]
    check -->|연결 없음 · 64개 커밋 · 파일 교체| open["필요 시 기존 연결 닫기 · 새 연결 열기"]
    open --> write
    check -->|파일 확인 실패| failed["실패 집계 · 연결 닫기"]
    open -->|연결 실패| failed
    write -->|쓰기 실패| failed
    write -->|커밋 성공| take
    failed --> take
```

writer는 대기 없는 큐 조회에서 이벤트를 꺼낼 수 있는 동안 연결을 재사용한다. 64개는 연결당 성공한 커밋의 상한이다. 새 연결에도 WAL, `synchronous=FULL`, 외래 키 검사를 적용한다. 정상 종료의 표식은 이미 수락된 이벤트가 처리된 뒤 읽힌다.

## 누락과 조회

| 상황 | 현재 동작 |
| --- | --- |
| 요청 제출 시 큐 포화 | 요청 이벤트를 버리고 해당 호출의 응답 제출을 생략한다. 도구는 계속 실행된다. |
| 응답 제출 시 큐 포화 | 응답 이벤트를 버린다. 요청 쓰기가 성공하면 요청만 남는다. |
| 요청 쓰기 실패 | 이미 수락된 응답은 writer가 처리하지만 대응하는 요청 행이 없으므로 SQLite 외래 키 제약에 의해 응답 INSERT도 실패한다. |
| 응답 쓰기 실패 | 요청 커밋은 별도 트랜잭션이므로 이미 저장된 요청이 남는다. writer는 집계 대상 오류를 세고 후속 이벤트를 계속 처리한다. |

조회에는 커밋된 행만 보인다. 응답 행이 없는 요청은 아직 처리를 기다리는 중일 수도 있고, 응답 이벤트가 누락됐을 수도 있다. 요청 행이나 응답 행의 유무만으로 도구의 실행 또는 실패 여부를 판정할 수 없다.

## 종료 시 보장 범위

- **정상 stdio 종료**에서는 서버 실행이 끝나면 `main()`의 `finally`가 `Measurement.close()`를 호출한다. `close()`는 새 제출을 닫고 큐 끝에 종료 표식을 넣은 뒤 writer가 끝날 때까지 기다린다. 보장 범위는 정상적으로 동작하는 writer가 수락된 이벤트의 **쓰기를 시도**하는 데까지다. 쓰기 실패를 재시도하지 않으므로 모든 이벤트의 커밋을 보장하지 않는다. 큐 포화 건수와 쓰기 실패 건수는 종료 시 집계해 로그에 남긴다. 종료 대기에는 별도 제한 시간이 없다.
- **강제 종료**로 정리 코드가 끝까지 실행되지 않으면 큐를 비울 기회가 보장되지 않는다. 메모리 큐에 대기 중인 이벤트와 커밋되지 않은 이벤트는 유실될 수 있다. 요청만 커밋된 상태에서 종료되면 요청 행만 남는다.

반복 요청은 새 `call_id`를 받는다. 같은 `call_id`의 응답 이벤트를 다시 제출하면 기존 PK 제약에 따라 첫 커밋을 보존하고 중복 INSERT를 쓰기 실패로 집계한다. [SQLite writer 비교](../lab/performance/archive/README.md)
