# ADR 0002 — 행위별 MCP endpoint와 공개 오류 계약

- 날짜: 2026-12-07
- 상태: Proposed — 기존 합의의 명세 검토본; 제품 구현 미수행
- 적용: W01 / B01, B02, B03, C01
- 연관: [ADR 0001](0001-boundary-policy-and-incremental-delivery.md), [ADR 0004](0004-bounded-observation-writer.md)

## 상황

현재 서버는 `list_tools`, `exec_tool`, `exec_read_tool`, `exec_write_tool`을 노출한다. Catalog의 Effect 정보는 다섯 행위를 구분하지만 실제 endpoint 접근 검사는 READ/WRITE 수준이다. 새 목표는 각 도구가 요구하는 호출 방식을 discovery에서 명확히 안내하고, 서버가 그 방식을 강제하는 것이다.

MCP annotation은 힌트다. 서버가 직접 검증하는 실행 정책과 구분해야 한다. `readOnlyHint=true`이면 destructive/idempotent 두 힌트의 의미가 사라지므로, 의미상 조합은 `(읽기 1 + 쓰기 4) × world 2 = 10`개다. 현재 범위는 closed world의 다섯 행위다.[1]

## 결정

### 1. 명시적 행위 매핑

**합의:** 도구 descriptor와 실행 endpoint의 Effect × World를 명시적으로 일치시킨다. 다른 행위 endpoint로의 암묵적 fallback은 없다. 매핑 불일치는 handler 호출 전에 거절한다.

| Effect | 행위 의미 | readOnlyHint | destructiveHint | idempotentHint | openWorldHint |
| --- | --- | --- | --- | --- | --- |
| READ | 상태를 변경하지 않음 | true | 의미 없음 | 의미 없음 | false |
| APPEND | 추가하는 변경, 반복하면 추가 효과 가능 | false | false | false | false |
| ENSURE | 추가하는 변경, 같은 인자로 반복해도 추가 효과 없음 | false | false | true | false |
| MUTATE | 파괴적 변경 가능, 반복 효과 가능 | false | true | false | false |
| RECONCILE | 파괴적 변경 가능, 같은 인자로 반복해도 추가 효과 없음 | false | true | true | false |

READ의 무의미한 두 bool 조합을 별도 제품 정책으로 검사하지 않는다. 직렬화 시 값을 생략하거나 일관된 값을 고르는 것은 adapter의 표현 선택이다. 힌트의 유효한 의미와 실제 endpoint 정책이 일치하는지는 B01에서 확인한다.

파일 append는 기존 내용을 파괴하지 않는다면 APPEND 후보이고, 심볼 치환은 실제 반복 효과가 없음을 보장할 때만 RECONCILE 후보다. 파일을 쓴다는 사실이나 심볼을 지정했다는 사실만으로 행위를 추론하지 않는다. closed world도 단순한 로컬 경로 여부와 동일하지 않다.

도구별 행위 선언은 도구 단위 테스트에서 검증한다. 프로젝트가 허용하지 않는 World/Effect 조합을 descriptor가 요청하면 구성 단계에서 명시적으로 거절한다. 아직 지원하지 않는 open world endpoint를 미리 노출하지 않는다.

### 2. 공개 표면과 discovery

**합의:** 목표 표면은 discovery endpoint와 다섯 closed-world 실행 endpoint다. 활성 도구 목록이나 allowlist의 정상·손상 여부가 이 표면을 바꾸지 않는다. 행위 endpoint 도입 이후 범용 `exec_tool`을 폐기한다.

**설계 기본값 / 공개 명칭 검토 대상:**

| 역할 | 후보 이름 |
| --- | --- |
| discovery | `list_tools` 유지 |
| READ | `read_local` |
| APPEND | `append_local` |
| ENSURE | `ensure_local` |
| MUTATE | `mutate_local` |
| RECONCILE | `reconcile_local` |

이 후보 이름들은 아직 사용자가 개별 명칭까지 확정한 계약이 아니다. 이름을 최종 채택하여 공개하는 W01부터 정확한 집합·개수가 제품 계약이 된다. 의미를 더 정확히 표현하는 `_closed` 등의 이름을 선택하더라도 이 ADR의 행위 정책은 같다.

discovery는 도구마다 canonical `tid`, 입력 계약, Effect/World와 **호출할 endpoint**를 반환한다. 후보 필드명은 `endpoint`다. 클라이언트가 bool 조합을 다시 해석하여 endpoint를 추측하게 하지 않는다. 실행 입력은 기존 application envelope 의미를 유지하는 `{tid, args}`를 기본으로 한다.

MCP 프로토콜의 `tools/list`와 애플리케이션 도구 `list_tools`는 구분한다. 전자는 endpoint 표면을, 후자는 활성 내부 도구와 호출 방식을 보여 준다. 관측 범위는 후자의 실제 application 호출을 포함하며, SDK의 모든 프로토콜 메시지까지 확대하지 않는다.

### 3. 이전 endpoint·TID와의 관계

**합의:** `exec_tool`을 새 정책을 우회하는 통로로 영구 유지하지 않는다. Q11의 최종 결정은 canonical-only이며, 이름 변경을 가로지르는 영구 tool identity와 과거 TID 호출 호환을 제품 보장으로 유지하지 않는다. 과거 관측의 실제 TID 문자열은 수정하지 않는다.

**작성자 제안:** 기존 `exec_read_tool`, `exec_write_tool`도 W01에서 새 표면으로 함께 교체한다. 잠정 alias를 추가하면 고정 표면과 엄격한 Effect 의미가 흐려지므로 초기 구현에서는 호환 endpoint를 두지 않는 안이다. 이는 범용 `exec_tool` 폐기에 더해 제시하는 이행 선택이며, 이미 사용자가 명시적으로 승인한 일정으로 기록하지 않는다.

변경을 적용할 때 discovery 소비자·문서·예제·benchmark 호출도 함께 바꾼다. 호환 기간이 실제로 필요해지면 기간과 종료 조건을 별도 결정한다. 내부 Python 함수명까지 공개 호환 대상으로 승격하지 않는다.

### 4. 오류 계약

**합의:** 공개 오류 코드와 의미를 안정적인 제품 계약으로 유지한다. 다음은 현재 코드가 제공하는 주요 계약이며, 프로젝트의 모든 도구별 코드를 이 표로 제한하는 것은 아니다.

| 코드 | 보존할 의미 |
| --- | --- |
| `unknown_tool` | 사용할 수 있는 등록 도구를 찾지 못함. disabled/unknown 구분을 새로 노출하지 않음 |
| `invalid_args` | application의 도구 입력 계약 위반 |
| `access_denied` | 선택한 실행 정책 또는 서버가 허용한 조회 확장 정책을 위반 |
| `registry_unavailable` | Catalog 구성/활성화 정보를 사용할 수 없음 |
| `tool_execution_failed` | handler 또는 실행 결과 처리의 실패 |
| `tool_execution_interrupted` | 애플리케이션이 관측한 실행 중단 |

도구별 공개 오류 코드는 해당 도구 단위 테스트에서 의미를 소유한다. 코드 추가는 가능하지만 기존 코드의 삭제·의미 변경은 명시적 계약 변경이다. 내부 exception 클래스, 설명 문자열, catch 위치는 고정하지 않는다.

handler 내부 `KeyError`나 validation exception을 registry/입력 계층 실패로 오분류하지 않는다. non-finite 결과의 직렬화 실패도 실행 결과 처리 실패로 정규화한다. JSON-RPC 프로토콜 오류와 여기의 application tool-result 오류 코드는 같은 체계가 아니다.

관측 장애는 실행 오류 코드로 바꾸지 않는다. 실행 오류는 정상적으로 기록할 관측 결과다. 기록 기능이 동작한다면 caller가 받은 코드와 저장된 코드가 일치해야 한다. 오류 분류의 세부 조합은 단위 테스트, 실제 경계에서 혼동될 수 있는 대표 반례는 B03/O01이 검증한다.

### 5. 검증의 책임 분리

| 수용 기준 | 주된 소유자 |
| --- | --- |
| 현재 다섯 Effect의 허용/거절 전체 행렬 | registry/정책 단위 테스트 |
| 공개 endpoint 집합과 유효한 annotation 의미 | B01 |
| endpoint가 선언한 Effect/World를 실제 dispatcher에 전달 | B02 |
| 거절 시 handler 부작용 없음, 허용 positive control 성공 | B03; B02는 전달 오류를 잡는 대표 사례 |
| 실제 handler 예외를 application 코드로 분류 | B03 + 오류 분류 단위 테스트 |
| 오류 한 번 뒤 같은 MCP 세션에서 다음 호출 가능 | B01 |
| allowlist 변경·손상·복구가 Catalog에 반영됨 | C01 |
| 오류 코드가 observation에 보존됨 | O01 |

고정 표면의 expected 집합은 별도 기대 데이터로 명시한다. production endpoint registry를 읽어서 expected로 재사용하지 않는다. schema title, property title, 특정 키의 생략 형식은 검사하지 않는다. 최상위 추가 인자 처리 테스트는 FastMCP 위임으로 제거하고, 내부 `args` schema 테스트는 유지한다.

## 대안과 결과

범용 endpoint 유지안은 클라이언트 변경이 적지만 행위 제약을 우회할 수 있다. READ/WRITE 두 endpoint안은 간단하지만 non-destructive/idempotent 의미를 실행 경로에 반영하지 못한다. bool 조합으로 endpoint를 동적으로 생성하면 지원하지 않을 조합까지 공개하기 쉽다. 명시적 다섯 행위 매핑은 제한이 강한 대신 도구 등록·discovery·실행의 의미를 함께 검토할 수 있다.

공개 표면 교체는 호환성 변경이다. fixed endpoint 테스트를 기존 네 이름에 그대로 유지하면 새로운 결정을 막게 되므로 W01에서 새 표면과 함께 교체한다. 이름 변경을 추적하는 별도 DB 모델은 제거되며, 과거 관측 조회는 당시 문자열에 의존한다.

## 재평가 조건과 근거

open world 기능, 실제 클라이언트 호환 요구, 새 Effect가 생길 때 후속 ADR을 작성한다. annotation 힌트를 권한 검사 대신 사용하는 방향으로 완화하지 않는다.

1. [MCP ToolAnnotations](https://modelcontextprotocol.io/specification/2026-07-28/schema#toolannotations): 힌트의 의미와 read-only 예외. 이 명세를 참고하는 것이 프로젝트의 MCP 협상 버전을 자동 업그레이드한다는 뜻은 아니다.
2. [FastMCP middleware](https://gofastmcp.com/docs/servers/middleware): 실행 흐름과 프로젝트 오류 정규화 책임을 구분하는 참고 자료.
3. 현행 근거: `src/utility_mcp/server.py`, `registry.py`, `execution.py`; 확인 버전은 [ADR 인덱스](README.md)에 기록했다.
