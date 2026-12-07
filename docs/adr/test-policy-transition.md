# 테스트 정책 이관표

작성일: 2026-12-07. [ADR 0001](0001-boundary-policy-and-incremental-delivery.md)의 부속 명세다.

이 표는 현재 테스트를 삭제·유지·이관할 때의 근거다. **이번 문서 작성에서 테스트를 수정하거나 아래 장애를 실행한 것은 아니다.** “실패 상황”은 해당 검증이 사라졌을 때 생길 수 있는 논리적 반례다. W01–W07에서 실제 fault injection과 새 계약 검증을 수행한 뒤 결과를 남긴다.

## 1. 제거할 assertion 또는 테스트

| 현재 검증 | 처리 시점·방식 | 사라져도 되는 이유 / 남겨야 할 검증 |
| --- | --- | --- |
| `test_tool_calls_ignore_extra_top_level_arguments` | W01 삭제 | FastMCP 위임. 대체 테스트 없음. 내부 args 검증은 유지 |
| `test_mcp_input_schema_preserves_client_contract`의 정확한 title/property title/`additionalProperties` 부재 | W01 assertion 삭제 | SDK 표현 변화는 제품 실패가 아님. 공개 입력 이름·타입·required 의미는 B01에 유지 |
| `test_measurement_database_uses_wal` | W03 삭제 | 기본 WAL/NORMAL은 튜닝. 논리 무결성은 O02, helper의 명시적 옵션은 S01 |
| `test_dispatch_records_normalized_handler_error`의 고정 25ns·clock 경로 문자열 patch | W03 제거 | duration 산술은 `test_observation_order_and_duration` 등 단위가 소유. 실제 오류 전달은 O01 |
| `test_tool_returns_while_writer_is_blocked`의 열린 연결 1개·정확한 잔여 2행/성공 1행 | W03 제거 | 연결 전략·pair 분포는 구현 세부. gate가 막혀도 호출 완료 + 유실 신호는 유지 |
| `test_response_recording_failure_preserves_tool_result`의 `write_failures=1` | W03 제거 | exact 로그 count는 P1 계약 아님. 원래 결과·무결성·후속 진행·독립 신호는 유지 |
| `test_observation_store_failure_preserves_result`의 `write_failures=2` | W03 제거 | 일시 실패와 교체 시 latch를 새 정책으로 분리. exact 문구는 제거 |

위 삭제는 이미 수용한 명확한 후보의 명세화다. 다음 두 항목은 **작성자 추천**으로 구분한다.

| 추가 후보 | 반례와 판단 |
| --- | --- |
| `test_historical_benchmark_imports_preserve_identity` | 내부 함수의 import/re-export identity가 바뀌어도 제품 동작은 보존될 수 있다. benchmark 소비자를 새 공개/측정 인터페이스로 갱신한 뒤 삭제하고 ASV 로딩·실행으로 확인 |
| `test_write_endpoint_rejects_disabled_tool` | 단위에서 allowlist 전체 규칙, B02에서 실제 strict 정책 전달, C01에서 활성화 반영을 소유한 뒤 중복 부분을 합친다. 새 배선 검증 전에 자동 삭제하지 않음 |

## 2. 폐기한 정책의 테스트를 새 계약으로 교체

| 현재 테스트 | 새 책임 | 빠졌을 때 놓칠 실패 상황 |
| --- | --- | --- |
| `test_database_assigns_and_preserves_tool_identities` | 영구 tool identity 검증 삭제. O01/O02의 invocation 정체성 | 서로 다른 호출이 한 observation으로 합쳐짐 |
| `test_database_alias_preserves_existing_identity` | identity 연속성 삭제. 실제 요청 TID 보존 | 과거 TID가 현재 canonical 이름으로 덮임 |
| `test_alias_cannot_rebind_an_existing_name` | 이름 이력 DB 정책 삭제 | 새 schema에는 이 책임이 없음. 제품 Catalog의 등록 충돌 규칙은 별도 단위 책임 |
| `test_renamed_identity_preserves_persisted_history` | rename 연속성 삭제. archive에서 구형 이력 보존 검증 | 운영 schema 단순화 과정에서 archive 원본까지 사라짐 |
| `test_catalog_registration_links_aliases_to_history` | O01의 실제 TID/endpoint/server 문맥 전달 | endpoint가 요청과 다른 대상 정보를 기록 |
| `test_writer_drains_concurrent_calls_and_preserves_first_response` | O02의 동시 완료 이벤트·불변 기존 행·선택한 중복 처리 | 동시 제출이 기록을 덮거나 한 호출을 분리함. 고아 응답/첫 응답 정책은 삭제 |
| `test_close_drains_pending_pairs` | O02 정상 flush + R01 deadline 반례 | 정상 배출을 시도하지 않거나 stuck writer 때문에 무한 종료 대기 |
| `test_normal_shutdown_persists_accepted_calls` | R01 실제 main의 제한된 종료와 완료 관측 | helper close만 검사하여 production finally 연결 누락을 놓침 |
| `test_v1_migration_preserves_history_and_aliases` | O04 archive/완료 변환/unknown 표현 | 미완료를 성공으로 만들거나 없는 payload·시작 상태를 조작 |
| `test_v1_migration_rolls_back_failed_copy` | O04 실패한 변환의 source/archive 보존·미공개 target | 부분 DB를 활성화하거나 실패 중 원본을 잃음 |

이 테스트들은 이름만 새 모델에 맞춰 옮기지 않는다. 제거된 stable identity·pair·무제한 drain 정책을 새 assertion에 다시 넣지 않는다.

## 3. 유지하되 주된 경계와 검증 범위를 정리

| 현재 테스트/정책 | 주 소유자·정리 | 사라졌을 때의 실패 상황 |
| --- | --- | --- |
| `test_configuration_profile_preserves_mcp_surface`, `test_registry_reload_preserves_mcp_tool_names`, `test_invalid_registry_preserves_mcp_tool_names` | B01. 정상·빈 목록·변경·손상 상태의 의미 있는 대표를 합쳐 새 표면 확인 | 설정 상태에 따라 endpoint가 추가/삭제되거나 protocol discovery가 고장남 |
| `test_mcp_annotations_describe_endpoint_behavior` | B01 실제 전달 + 단위 annotation 매핑 | 광고한 행위와 실제 enforced Effect가 다름 |
| `test_read_endpoint_denies_before_handler_invocation` | B02 정책 전달, B03 실제 거절 부작용 | 거절 응답 전에 파일/상태가 이미 변경됨. 허용 positive control도 유지 |
| `test_unavailable_tool_returns_unknown_tool` | B02 대표 공개 전달 + 단위 unavailable 분류 | 비활성 도구가 실행되거나 공개 오류 의미가 바뀜 |
| `test_schema_failure_is_invalid_args` | B03 schema 경계 + 단위 입력 행렬 | handler가 잘못된 입력으로 실행되거나 오류 코드가 흐려짐 |
| `test_handler_failure_is_not_catalog_failure` | B03 대표 내부 예외 + 단위 분류 행렬 | handler KeyError/validation 오류가 registry/input 오류로 바뀜 |
| `test_nonfinite_handler_output_is_tool_error` | 결과 처리 단위 + B03 실제 반환 경계 대표 | 직렬화 실패가 세션을 깨거나 정상으로 표시됨 |
| `test_session_accepts_calls_after_handler_failure` | B01 | 한 번의 handler 실패 후 같은 연결의 후속 호출이 불가능 |
| `test_discovery_returns_registered_fixture`, `test_manifest_reaches_client_unchanged`, `test_advertised_fixture_example_dispatches` | B02. 입력·manifest·advertised endpoint의 연결로 중복 정리 | discovery의 endpoint로 같은 도구를 실행할 수 없음 |
| `test_registry_reload_updates_discovery`, `test_registry_reload_updates_execution` | C01, 각각 외부 조회와 실제 허용 결과 | 변경 목록은 보이지만 실행 권한은 갱신되지 않는 등 반쪽 reload |
| `test_invalid_registry_rejects_catalog_calls`, `test_repaired_registry_restores_catalog_calls` | C01 | 손상 설정을 무시해 fail-open하거나 복구 후에도 계속 불능 |
| `test_dispatch_records_call_identity_and_outcome` | O01, actual TID/endpoint/server/error_code로 교체 | 응답과 다른 호출 정체성·성공/실패를 기록 |
| `test_dispatch_records_serialized_envelope_sizes` | O01 전달 + 단위 UTF-8 산술 | args-only size나 문자 수를 application envelope size로 기록 |
| `test_commit_and_close`, `test_rollback_and_close` | S01, helper API가 존재하는 동안 유지 | 실제 helper가 commit/rollback/close 책임을 빠뜨림 |
| `test_foreign_key_violation_rolls_back`, `test_schema_failure_rolls_back` | S01 공용 helper; O02는 실제 관측 batch 관계 | 요청한 FK/DDL transaction을 engine에 적용하지 않음 |
| `test_wal_configuration`, `test_wal_requirement_does_not_enable_wal` | S01, 명시적 옵션의 의미만 유지 | REQUIRE가 뜻밖에 DB를 변경하거나 요청한 설정을 무시 |
| `test_default_transaction_supports_memory_database`, `test_wal_enable_rejects_memory_database` | S01, helper의 지원 범위 | 메모리 DB 사용이나 불가능한 옵션의 오류 처리가 바뀜 |
| `test_json_process_exchange`, `test_generated_artifact_exchange`, `test_binding_coordinate_exchange` | E01, 실제 CLI/FFI 왕복 대표만 | 외부 출력·산출물·좌표 해석이 달라져 adapter가 고장남 |

중복 여부는 이름이나 assertion 모양이 아니라 **같은 결함을 잡는지**로 판단한다. 발견 목록 갱신과 실행 권한 갱신, 오류 분류와 세션 회복, helper FK 옵션과 실제 관측 참조 원자성은 서로 다른 실패 원인이라 무조건 합치지 않는다.

## 4. 새 계약에 필요한 최소 반례

| 새 정책 | 반례 | 주 소유자 |
| --- | --- | --- |
| strict Effect × World | wrapper가 모든 쓰기를 MUTATE로 보내거나 더 넓은 endpoint로 fallback | 단위 행렬 + B02 대표 |
| 완료 모델·NULL 성공 | 오류 결과인데 코드가 없어 성공으로 저장 | 정규화 단위 + O01 |
| P1 실패 격리 | 크기 계산/캡처/제출 예외가 원래 오류를 덮음 | O01 |
| batch 무결성·후속 진행 | 중간 INSERT 실패 후 일부만 commit 또는 worker 영구 중단 | O02 |
| P1 startup binding | 관측 경로 권한 오류가 서버 시작을 중단 | R01 |
| P1 DB replacement | 새 DB의 같은 server 정수 ID에 기존 시작의 기록을 연결 | O02/R01 각각 store 판단·실제 wiring |
| 전체 shutdown deadline | full queue stop 삽입 또는 DB lock에서 무한 대기 | R01 |
| opt-in | 불허 도구가 다른 도구의 기존 CAS를 참조 | 정책 단위 + O01 |
| JCS 동일성 | UTF-16 키 순서/숫자 처리 차이로 같은 내용의 hash가 달라짐 | 단위 표준 벡터 |
| hash-only·단방향 보완 | body 초과를 통째로 숨기거나 후속 보완이 과거 상태를 변경 | O02 |
| decode 자원 제한 | 다중 호출 누적 출력·큰 window·추가 frame을 놓침 | codec 단위 |
| 고정 query envelope | include 옵션이 기본 observation 페이지를 바꿈 | O03 |
| bounded expansion | 큰 body를 중간 절단하거나 omitted ID를 숨김 | O03 |
| query 계측 | query만 예외적으로 기록하지 않거나 자기 진행 중 행을 요구 | O01 대표 |

단위 테스트로 이미 입력 조합 전체를 확인한 정책은 통합에서 동일 행렬을 반복하지 않는다. integration 파일·docstring의 문자열 검사나 제품 소스 검색을 새로운 “정책 테스트”로 추가하지 않는다.

## 5. 단계 완료 시 남길 증거

각 W 단계에서 새 계약의 실패 반례가 실제로 실패를 드러내는지, 정상 구현에서 통과하는지 확인한다. 삭제한 테스트의 책임을 제거한 것인지 다른 곳으로 옮긴 것인지 변경 설명에 남긴다. 운영 DB나 개인 요청 body를 테스트 fixture로 복사하지 않는다.

문서 변경만 수행한 이번 작업의 검증은 ADR 간 일관성·참조·결정 대체 관계를 대상으로 한다. 후속 구현의 pytest·ASV·migration 결과로 대체하여 보고하지 않는다.
