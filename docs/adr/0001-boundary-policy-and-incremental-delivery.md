# ADR 0001 — 경계와 정책 중심 테스트 및 점진적 적용

- 날짜: 2026-12-07
- 상태: Proposed — 기존 합의의 명세 검토본; 제품 구현 미수행
- 범위: 통합 테스트 구조, 책임 이관, B안 적용 순서
- 연관: [ADR 인덱스](README.md), [테스트 정책 이관표](test-policy-transition.md)

## 상황

초기 느린 테스트 출력에는 약 1초의 서버 준비 비용과 종료 비용이 반복됐다. 후속 측정에서 특정 오류 사례의 setup은 거의 0초지만 call은 약 1.4–1.6초였다. 이것만으로 handler 자체가 느리다고 결론 내릴 수 없다. 서버 수명주기를 테스트 본문에서 수행하면 그 비용도 call에 포함된다. 제품 실행 계측의 duration과 pytest 단계별 시간은 서로 다른 측정이다.

현재 경계 SVG는 B01 Client ↔ FastMCP, B02 FastMCP ↔ Dispatcher, B03 Dispatcher ↔ Tool을 구분한다. 기존 한 통합 파일은 여러 경계를 통과하고, 관측·DB·수명주기 검증에는 독립적인 책임이 있다. 파일 이동만으로 테스트가 보호하는 정책이 명확해지지는 않는다.

## 결정

### 1. 검증 책임

**합의:** 특정 도구의 기능은 단위 테스트가 소유한다. 통합 테스트 파일명은 실제 경계를, 테스트 메서드는 유지할 제품 정책을 표현한다. 소스의 경로·내부 이름·표현 형식을 검사하는 테스트는 제품 계약으로 유지하지 않는다.

| 검증 수단 | 소유하는 내용 | 예 |
| --- | --- | --- |
| 정적 분석 | 선언된 타입과 정적 제약, 코드 품질 | 호출 인자 타입, 도달 가능한 타입 오류 |
| 도구/컴포넌트 단위 테스트 | 기능·정책 조합·분류·변환 | 날짜 계산, 심볼 편집, Effect 매핑, JCS 입력, 오류 분류 |
| 경계 통합 테스트 | 실제 양쪽 컴포넌트의 연결 결과 | endpoint 정책 전달, 오류 기록, transaction, 실제 종료 |
| Benchmark | 환경과 부하에 의존하는 성능 | 처리량, 지연 분포, 압축률, SQLite 페이지 사용량 |
| 리뷰·문서 | 테스트 구조와 정책의 적절성 | 파일별 경계 선언, 테스트 삭제 이유 |

정적 타입은 실제 DB commit, 거절 전 부작용, stderr와 stdout 분리, 프로세스 종료를 대신 증명하지 않는다. 반대로 타입 선언이나 SDK가 보장하는 표현을 실행 테스트로 반복 확인할 필요도 없다.

공개 endpoint 이름·오류 코드·입출력 의미는 의도적으로 선택한 제품 계약이므로 검증한다. 필요한 import 자체를 금지하지 않는다. 내부 모듈 경로, 함수 재수출 identity, 소스 문자열을 성공 조건으로 삼지 않는다.

### 2. 경계 지도와 파일 배치

다음 번호·경로는 **설계 기본값**이다. B01–B03는 기존 SVG의 의미를 유지한다. 나머지 번호는 프로젝트 안에서 책임을 참조하기 위한 것이며 MCP 표준 번호가 아니다.

| 경계 | 양쪽 컴포넌트 | 제안 파일: `tests/integration/` 기준 |
| --- | --- | --- |
| B01 | MCP client ↔ FastMCP server | `test_B01_client_server.py` |
| B02 | FastMCP endpoint ↔ application dispatcher | `test_B02_server_dispatcher.py` |
| B03 | dispatcher/Catalog ↔ handler | `test_B03_dispatcher_handler.py` |
| C01 | 설정 원천 ↔ live Catalog | `test_C01_configuration_catalog.py` |
| O01 | 실행 결과 ↔ observation recorder | `observation/test_O01_execution_recorder.py` |
| O02 | batch writer ↔ SQLite 저장소 | `observation/test_O02_writer_store.py` |
| O03 | observation query ↔ 저장소 | `observation/test_O03_query_store.py` |
| O04 | legacy archive/converter ↔ 구·신 저장소 | `observation/test_O04_archive_migration.py` |
| R01 | OS process/main ↔ recorder 수명주기 | `test_R01_process_lifecycle.py` |
| S01 | 프로젝트 SQLite helper ↔ SQLite engine | `test_S01_sqlite_engine.py` |
| E01 | adapter ↔ 실제 외부 CLI/FFI engine | `test_E01_adapter_engine.py` |

관측은 네 하위 경계가 있어 한 폴더로 묶는다. C/R/S/E는 하위 파일이 적으므로 별도 폴더를 만들지 않는다. fixture를 공유한다는 사실만으로 폴더를 나누지 않는다. 실제 경계가 생기기 전에는 middleware용 빈 폴더를 만들지 않는다.

한 테스트는 여러 경계를 통과할 수 있지만 **주된 실패 판정 책임은 하나**로 기록한다. dispatcher를 직접 호출한 검사는 B02 endpoint 전달 검사가 아니다. O02는 관측 배치의 원자성과 참조 관계를, S01은 공용 SQLite helper가 요청받은 transaction/FK 옵션을 실제 engine에 적용하는지를 소유한다.

### 3. 통합 테스트 작성 계약

- 파일 첫 설명에 `Boundary`, `Real components`, `Fixture assets`, `Owns`를 명시한다. 이 문구 자체를 검사하는 메타 테스트는 만들지 않는다.
- 경계 양쪽의 실제 컴포넌트를 연결한다. 대상 경계를 mock으로 대체해 통합 성공을 주장하지 않는다.
- 도구 자산은 중립적인 읽기·변경·실패 handler로 구성한다. 달력·Python 심볼 등의 도메인 기능을 fixture에 숨겨 반복 검사하지 않는다.
- fixture는 준비·정리·입력·관측 가능한 부작용을 제공한다. 실제 정책 assertion은 테스트 본문에 남긴다.
- 기대 endpoint 집합이나 예상 바이트를 검증 대상의 production factory로 다시 만들지 않는다.
- 거절 테스트에는 handler 부작용이 없다는 확인과 동일 자산의 허용 호출이 작동한다는 positive control을 함께 둔다.
- 한 정책에 필요한 여러 assertion은 허용한다. assertion 수를 하나로 제한하지 않는다.
- 주입 가능한 clock·writer gate·fault collaborator로 실패 조건을 통제한다. 임의 sleep과 소스 문자열 monkeypatch에 의존하지 않는다.
- 전체 정책 행렬은 단위 테스트에 두고, 실제 전달에서 빠질 수 있는 서로 다른 경로만 통합으로 확인한다.

메서드 이름 예시는 `test_rejected_effect_does_not_invoke_handler`, `test_failed_batch_preserves_prior_rows_and_allows_next_batch`, `test_payload_expansion_preserves_base_observations`이다. 이름이 정책을 드러내는 것이 목적이며 이름 문자열 자체는 계약이 아니다.

### 4. FastMCP와 프로젝트의 책임

**합의:** 외부 최상위 추가 인자의 취급은 FastMCP에 위임한다. 이를 고정한 프로젝트 테스트는 삭제하며 다른 이름으로 대체하지 않는다. 내부 `args`의 도구 schema 검증과 프로젝트 공개 오류 계약은 유지한다.

B01은 공개 MCP 도구 표면·힌트 전달·실패 후 세션 사용 가능성을 확인한다. B02는 endpoint가 정확한 실행 정책과 입력을 application에 전달하는지를 확인한다. B03는 정책 거절·handler 결과·오류 분류가 실제 연결에서 보존되는지를 확인한다.

일반 경계 검증은 가능한 경우 실제 서버를 통한 in-process 왕복을 사용한다. stdio framing, 환경 주입, main의 종료와 같은 transport/process 책임만 실제 자식 프로세스를 사용한다. 이 선택은 경계 생략을 허용하지 않는다.

### 5. B안: 독립적으로 검증하는 적용 순서

| 단계 | 완료 시 제공하는 결과 | 의존성과 단계별 종료 기준 |
| --- | --- | --- |
| W01 | 행위 endpoint와 안정 오류 계약 | endpoint 명칭·이행 방침 확정. B01–B03 대표 전달 + 단위 정책 행렬 통과 |
| W02 | 새 스키마·변환기·archive 검증 | 새 store 모델과 migration fixture를 검증. 운영 전환은 아직 하지 않음 |
| W03 | 완료 관측을 저장하는 bounded writer | O01/O02/R01 통과. 임시 저장소로 검증하며 production 활성화는 전환 gate 뒤 |
| W04 | opt-in 요청 CAS | W02/W03 위에 캡처·참조·단방향 보완 추가. payload 없는 관측도 정상 작동 |
| W05 | 관측 중심 조회 | O03와 대표 공개 연결 검증. include 비활성 기본형부터 작동 |
| W06 | 경계별 파일 구조와 중복 정리 완료 | 이관표의 보호 책임 확인. 제품 도구별 통합 시나리오와 폐기 정책 제거 |
| W07 | 동일 조건의 성능 비교와 초기값 조정 | ASV 원시 자료·환경·기준선 보존. 성능 채택 근거 작성 |

각 단계에서 **구현과 해당 계약 테스트를 함께 교체**한다. W06까지 모든 테스트 이동을 미루거나, W01 전에 기존 테스트를 일괄 삭제하지 않는다. W02와 W01의 구현 의존은 약하지만, 첫 적용 순서는 검토 비용을 줄이기 위해 표 순서를 사용한다.

성능을 바꾸는 단계는 변경 전에 동일 환경의 baseline을 확보한다. W07은 그 전후 자료를 종합하고 초기값을 조정하는 단계이며, 모든 변경이 끝난 뒤 과거 baseline을 추정하여 만드는 단계가 아니다.

W02의 독립 검증은 변환기/저장소 자체가 작동한다는 뜻이다. 아직 새 writer·query가 없는 상태에서 운영 DB를 바꾸는 뜻은 아니다. 실제 전환은 ADR 0003의 gate를 충족하고 서버를 중지한 상태에서 한 번 수행한다. 임시 feature flag나 영구 dual-write를 제품 기능으로 추가하지 않는다.

### 6. 테스트 삭제의 판정

삭제 전 질문은 “이 테스트가 없어지면 어떤 사용자 피해를 놓치는가?”이다. 피해가 채택하지 않은 정책, upstream 책임, 동일 원인의 중복이면 삭제한다. 유지할 제품 계약이라면 그 계약을 소유할 경계/단위 테스트가 먼저 있어야 한다.

구체적인 원래 메서드와 반례는 [이관표](test-policy-transition.md)에 남긴다. 반례는 설계상 실패 상황이며, 이번 ADR 작성에서 실행한 fault injection으로 표현하지 않는다. 테스트 개수 감소율이나 고정된 전체 case 수는 완료 기준이 아니다.

## 대안과 선택 이유

| 대안 | 장점 | 채택하지 않은 이유 |
| --- | --- | --- |
| A 전체 구현을 한 번에 변경 | 최종 구조를 즉시 맞출 수 있음 | endpoint·기록·이관·조회 실패의 원인을 분리하기 어려움 |
| B 경계별 구현과 검증을 함께 변경 | 검토와 회귀 원인이 작고 단계별로 확인 가능 | 선택. 중간 산출물과 production 전환을 구분해야 함 |
| C 테스트부터 일괄 삭제/재배치 | 빠르게 목록을 정리 | 아직 구현되지 않은 새 계약 때문에 보호 책임이 비는 위험 |

## 수용 기준과 결과

공개 정책마다 주된 검증 소유자가 있고, 각 통합 파일의 이름으로 대상 경계를 찾을 수 있어야 한다. 도구 기능은 단위 테스트가 설명해야 한다. 테스트 실행 속도 개선은 실측으로 보고하며 파일 이동만으로 개선했다고 주장하지 않는다.

W07에서는 pytest의 setup/call/teardown을 분리하고, application `duration_ns`와 별도로 읽는다. 재현용 CLI는 기존 방식인 `uv run --locked pytest --durations=0 --durations-min=0`를 사용하며 필요할 때 파일·`-k`로 범위를 줄인다. 이 명령을 ADR 작성 중 실행했다는 의미는 아니다. ASV 실행·기록 절차는 [프로젝트 성능 안내](../../lab/performance/benchmarks/README.md)를 따른다.

## 재평가 조건과 근거

실제 middleware 도입, 새 transport, 독립적인 관측 하위 컴포넌트가 생기면 경계 지도를 갱신한다. 폴더 구조를 맞추기 위해 제품을 쪼개지 않는다.

- [MCP Python SDK interaction testing](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/tests/interaction/README.md): 실제 왕복·행동 중심 이름·작은 fixture를 참고한다. upstream의 전체 메타 검증 체계를 복제하지 않는다.
- [FastMCP middleware](https://gofastmcp.com/docs/servers/middleware): 횡단 처리는 별도 책임으로 설명할 수 있지만 middleware는 MCP 자체의 표준 계층이 아니다.
- [현재 경계 SVG](../assets/test-boundaries.svg), [현재 통합 테스트 목록](../reference/integration-tests.md): 현행 구조와 대조하는 근거다.
