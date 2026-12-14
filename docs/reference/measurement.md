# 호출 계측: 현재 v2 구현

[개발용 HMR](development-hmr.md)에서는 `catalog_calls`에 호출 시점의 세대와 소스 해시를 함께 기록한다. 이 보조 테이블은 개발 HMR에서만 생성하며 운영 DB의 스키마 버전은 유지한다.

> v2 저장 계약 기준: `a44d945`; 호출 경계는 아래 FastMCP middleware 절을 따른다. [완료 관측 모델](../adr/0003-completed-observations-and-legacy-archive.md), [배치 writer](../adr/0004-bounded-observation-writer.md), [요청 CAS](../adr/0005-opt-in-request-cas.md), [관측 조회](../adr/0006-observation-query-and-bounded-expansion.md)는 Proposed 명세이며 이 문서의 현행 동작을 아직 대체하지 않았다.

`list_tools`, `exec_read_tool`, `exec_write_tool`, `exec_tool`의 application 호출은 핸들러를 실행하기 전에 요청 이벤트를, 결과를 반환하기 전에 응답 이벤트를 제출한다. 두 이벤트는 같은 `call_id`로 연결한다. writer는 호출 경로와 독립적으로 SQLite에 기록하므로 도구 응답은 커밋 완료를 기다리지 않는다.

```mermaid
sequenceDiagram
    participant C as 호출자
    participant S as MCP 서버
    participant Q as FIFO 큐 (1,024개)
    participant W as 단일 writer
    participant D as SQLite

    C->>S: application endpoint 호출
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

현재 DB에는 `tool_identities`, `tool_names`, `tool_renames`, `calls`, `responses`가 있다. 호출의 식별자·대상·시각·결과·오류 코드와 직렬화 바이트 수를 기록하며 요청·응답 원문은 보존하지 않는다. SDK의 `tools/list`로 MCP endpoint 목록을 조회하는 것은 application `list_tools` 호출과 다르며 이 호출 계측의 대상이 아니다.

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

반복 요청은 새 `call_id`를 받는다. 같은 `call_id`의 응답 이벤트를 다시 제출하면 기존 PK 제약에 따라 첫 커밋을 보존하고 중복 INSERT를 쓰기 실패로 집계한다. [SQLite writer 비교](../../lab/performance/archive/README.md)

## 기존 계측 DB 업그레이드

서버는 시작할 때 v1 계측 DB를 v2로 올린다. 이름 테이블만 다시 만들고,
기존 도구 ID·별칭·호출·응답은 보존한다. v1에는 대표 이름과 이름 등록 시각이
없으므로 각 ID에서 가장 먼저 저장된 이름을 초기 대표 이름으로 사용하고,
이전한 이름의 등록 시각에는 마이그레이션 시각을 기록한다. 기존 이름 변경
이력은 추정해서 추가하지 않는다.

변경과 스키마 버전 갱신은 한 트랜잭션에서 처리한다. 실패하면 v1 스키마와
데이터가 그대로 남는다. 배포 전에는 서버를 종료하고 DB 백업을 보관한다.
버전 표기가 없는 구형 DB는 자동 변환하지 않는다.

## FastMCP middleware 관측 경계

현재 네 endpoint의 production 계측은 MeasurementMiddleware.on_call_tool이 관리한다.
execution.discover/dispatch는 Measurement를 받지 않고 _invoke의 오류 정규화만 유지한다.
server.observe_call/result는 과거 sqlite_writer.py ASV import를 위해 유지되며
production endpoint는 observe_call을 호출하지 않는다.

on_call_tool은 FastMCP 인자 검증보다 먼저 실행된다. 따라서 요청 원문을 즉시 기록하지
않고, 검증을 통과한 endpoint가 start_call로 전달하는 정규화된 인자에서 시작한다.
생략한 query와 명시한 query="" 및 ignored extra 인자는 모두 {"query":""}로 계산한다.
FastMCP 검증 실패와 미등록 endpoint는 종전처럼 기록하지 않는다. application의
list_tools는 대상이지만 protocol tools/list, ping, initialize는 대상이 아니다.

ContextVar에 호출별 scope를 두고 중첩 호출 후 이전 문맥을 복원한다. scope는 시작을
한 번만 수락하고 종료 후 늦은 시작을 무시한다. 반환 ToolResult의 is_error와
structured_content로 결과·오류 코드·응답 크기를 판단하며 예외와 취소는 다시 던진다.
request/response 제출 및 clock의 일반 예외는 로그를 남기고 실제 결과를 보존한다.

duration_ns는 검증된 endpoint 진입의 요청 제출 직후부터 middleware가 ToolResult를
받을 때까지다. 기존 실행 정규화 외에 FastMCP 결과 변환 구간이 추가된다. 검증 전 대기,
wire 전송과 SQLite commit은 포함하지 않는다. 과거 duration_ns와 직접 비교해 성능
개선을 주장하지 않으며, 동일한 server.call_tool 경계 ASV를 비교한다.

SQLite schema, writer, queue, sqlite_utils 및 config.toml은 이 전환에서 바꾸지 않았다.
Proposed 완료 observation/새 endpoint ADR은 별도 작업이며 이번 변경으로 구현하지 않는다.

## 계측 비교 가이드

- **경계와 단위** — DB의 `duration_ns`는 요청별 나노초다. 과거 `observe_call`은 내부 실행과 오류 정규화를, 현재 middleware는 FastMCP 결과 변환까지 포함한다. 전환 전후에는 동일한 `server.call_tool` 경계에서 다시 측정한다. [Middleware benchmark](../../lab/performance/benchmarks/measurement_middleware.py)의 지연 시간은 32회 호출 한 묶음의 시간이다. 보고서의 묶음당 ms와 DB의 요청당 ns를 구분한다. 준비, priming, 종료 시 drain, wire 전송은 ASV 지연 시간 밖에 있다. 포화 workload의 누락 수는 지연 시간과 별도로 보고한다.
- **실행 조건** — 기준과 후보의 전체 Git SHA, harness SHA 또는 해시, workload와 fixture(입력·endpoint, 순차/동시, 호출 수, 계측 활성 여부, DB 초기 상태), 반복·round·warmup·실행 순서를 남긴다. 양쪽의 Python 버전과 free-threaded 여부, lock 및 실제 설치 의존성, ASV·SQLite 버전, OS·CPU·임시 DB 파일시스템과 실행 조건을 맞추고 차이는 기록한다.
- **실행 식별자** — `UTILITY_MCP_RUN_ID`가 없거나 빈 문자열이면 환경에서 시작한 서버의 `run_id`는 SQL `NULL`이다. 이는 실행 라벨이 없다는 뜻이며 같은 실행이나 특정 리비전을 가리키지 않는다. 조회에서 `run_id` 인자를 생략하면 전체 실행이 대상이고, 문자열을 지정하면 그 값과 일치하는 행으로 좁힌다. 실행별로 식별 가능한 라벨을 부여하고 기존 `NULL` 행은 별도로 취급한다.
- **증거 보존** — 원본 ASV JSON과 samples, stdout/stderr, 사용한 설정과 benchmark, 환경 정보, 명령·종료 코드 및 파일 SHA-256을 같은 실행 ID의 manifest로 연결한다. 고유 경로에 보관하고 요약에서 상대 경로와 해시로 원본을 가리킨다. [기존 middleware 기록](../../lab/performance/measurement-middleware-2026-12-07/README.md)의 `raw/`, `metadata.json`, `summary.json`이 예다. [고정 profile runner](../../lab/performance/run_asv.py)는 `lab/performance/.asv/runs/<run_id>/manifest.json`을 쓰고 `lab/performance/archive/runs/<run_id>/`에 증거를 보존한다. 직접 ASV를 실행할 때는 manifest와 원본 보존을 별도로 준비한다.

[활성 ASV 설정](../../lab/performance/asv.conf.jsonc)의 `benchmark_dir`에는
`measurement_middleware`가 있다. 고정 runner의 `check`는 suite 전체의 발견·설정을
검사한다. `baseline*`, `target*`, `sdk-*` 실행 profile의 선택식에는
`measurement_middleware`가 없으므로 이 suite의 실행에는 ASV CLI의
`--bench '^measurement_middleware[.]'`를 명시한다.

- **Smoke** — 지원되는 `asv run` 옵션인 `--quick --dry-run --show-stderr`로 실행 가능 여부를 확인한다. 최소 실행은 `--bench '^measurement_middleware[.]MiddlewareCalls[.]time_sequential_calls'`로 한 benchmark method를 선택한다. 이미 대상 제품을 설치한 환경은 `-E existing:<python>`으로 지정할 수 있다. smoke 출력은 성능 비교 자료로 사용하지 않는다.
- **정식 측정** — 양쪽 리비전에 동일한 harness와 조건을 적용하고 실제 import 대상을 확인한다. 고유 결과 경로에서 smoke 옵션을 빼고 `--record-samples`를 사용한다. 기존 환경을 사용한 [과거 recipe](../../lab/performance/measurement-middleware-2026-12-07/README.md#asv-method)는 검증한 전체 SHA를 `--set-commit-hash`로 연결하고 기준–후보–후보–기준 순서로 반복했다. 비교에는 같은 단위의 sample 수, 중앙값과 사분위수 및 기록 누락 여부를 함께 제시한다.
