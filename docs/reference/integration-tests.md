# Integration test requirements

> 현재 구현 기준: `a44d945`. 7개 통합 파일의 51개 함수가 설명하는 계약을 정리한다. [목표 경계·정책 ADR](../adr/0001-boundary-policy-and-incremental-delivery.md)의 이관·삭제는 아직 적용하지 않았다. 현재 목록과 장기적으로 유지할 정책을 구분한다.

![test-boundaries](../assets/test-boundaries.svg)

## 분류와 관리 기준

특정 도구의 기능은 **단위 테스트**로 검증한다. **통합 테스트**는 파일의 module docstring에 명시한 계층·컴포넌트 경계를 실제로 연결하여 검증한다. subprocess 유무와 수행 시간은 분류 기준이 아니다.

- 한 테스트 함수는 하나의 요구사항을 설명한다. 같은 요구사항의 입력 변형은 `parametrize`로 표현하며, 결과와 관련 부수효과는 함께 검사한다.
- 달력 계산·입력 schema, 심볼 편집·replay·stale, Native/CLI/binding 편집 결과는 직접 API를 호출하는 unit이 소유한다. 임시 파일은 입력과 기대 바이트를 제공한다.
- 실제 Catalog/dispatch–Measurement–SQLite 연결, transaction, 환경 구성·종료는 프로세스 내부에서 실행되어도 integration이다. Fixture에 실제 연결이나 기능 assertion을 숨겨 분류를 바꾸지 않는다.
- 각 통합 파일은 `Boundary`, `Real components`, `Fixture assets`, `Owns`를 명시한다. 테스트 docstring은 경계를 건너 보장할 계약을 설명한다.
- 변경 상태와 영속화는 함수 범위로 격리한다. 불변 조회 세션과 runtime profile은 module 범위로 공유할 수 있다. allowlist 변경은 `mutable_registry`의 실행 전·finally 복원을 사용한다.
- `loadgroup`은 공유 fixture와 runtime profile별로 묶는다. 독립적으로 선택한 node도 필요한 상태를 직접 준비해야 한다.
- `client_helpers.call()`은 오류 플래그·structured content·JSON text의 일치를 확인한다. 관측 테스트는 query tool을 oracle로 사용하지 않고 DB 행을 직접 읽는다.
- 외부 엔진은 미설정일 때만 경계 테스트를 skip한다. 설정된 엔진의 등록·실행 실패는 실패다. Binding 기능 unit은 실제 parser가 없으면 명시적으로 skip하며, fake parser를 구현하지 않는다.
- 정적 타입 검사는 외부 JSON, 동적 등록 메타데이터, 파일 바이트, DB 상태의 런타임 계약을 대신하지 않는다.

## 단위 테스트의 소유권

| 파일 | 소유하는 요구사항 |
| --- | --- |
| `tests/test_calendar.py` | 계산 경계값, 실제 descriptor/schema/예제/alias, 11개 잘못된 입력과 4개 필수 필드, 정수값 JSON number |
| `tests/test_python_symbols.py` | 원문·decorator span·중복 참조, 경로 탈출, 문법 검증, receipt, 같은 요청 재실행의 receipt·bytes·inode·mtime 보존, conflict·stale 거부 후 확정된 bytes 보존 |
| `tests/test_independent_rw.py` | Native/CLI/Trail 직접 API의 관측·편집·유효성·stale·범위 밖 바이트 보존. CLI 응답만 fixture로 대체 |
| `tests/test_sg_python.py` | 실제 로컬 binding을 사용하는 SgPython 좌표·traversal·body/overlap·원문 보존 |
| `tests/test_provider_exports.py` | 기본/빈 bundle, 실제 provider의 canonical ID·alias·읽기/쓰기·world, handler 연결·공유 인스턴스·요청 schema, Effect × World hints. 실제 Catalog 합성 제외 |
| `tests/test_registry.py` | Catalog 검색·활성화·JSON 입력·alias·권한·복구 규칙 및 거부 시 handler 미실행 |
| `tests/test_execution.py` | 관측 호출 순서·정확한 시간 계산·중단, 중립 오류의 코드 매핑, benchmark import 호환성 |
| `tests/test_measurement.py` | compact UTF-8 payload 크기 |
| `tests/test_measurement_query_tool.py` | query 도구의 공개 descriptor/schema/alias와 bound callable의 필터 전달 |
| `tests/test_sqlite_utils.py` | 잘못된 버전과 transaction 부재를 SQL 실행 전에 거부 |
| `tests/test_server.py` | main의 환경 인자 변환과 정상·예외 종료 후 close 호출 책임 |

## Fixture와 책임 경계

`tests/integration/fixtures/`의 자산은 준비·정리·입력·기대값을 제공한다. Assertion은 경계 테스트 본문에서 수행한다.

| Fixture module | 책임 |
| --- | --- |
| `tool_assets.py` | 명시적 read/write, disabled, alias, 예외·비유한 결과를 가진 중립 descriptor와 literal manifest |
| `server.py` | 중립 자산을 실제 build_server에 등록하는 stdio 진입점. actual main 종료 검증의 대체가 아님 |
| `observations.py` | 임시 Measurement/Catalog, 직접 DB 조회, writer gate, marker, Unicode 기대 bytes, v1 DB seed |
| `runtime_profiles.py` | default/empty/symbol-root/rw-root 환경과 독립적으로 작성한 기대 ID 목록, 실제 production main 세션 |
| `external_engines.py` | 실제 설정된 CLI/FFI의 최소 JSON·산출물·좌표 교환 및 literal 기대값 |

단위 CLI 응답과 graph 데이터는 `tests/provider_test_assets.py`에서 관리한다. `run_json`/외부 process 경계만 대체하고, adapter와 Workspace의 편집·검증 코드는 실제로 실행한다.

Runtime의 endpoint 표면과 활성 catalog 목록은 서로 다른 함수가 단독으로 소유한다. SDK의 `ClientSession.list_tools()`는 endpoint 조회이며 Measurement 행을 만들지 않는다. application `call_tool("list_tools", {})`와 unknown-ID 실행은 두 쌍의 호출/응답을 만든다. shutdown 검사는 실제 `python -m utility_mcp.server` 종료 후 직접 DB를 확인한다.

## 통합 테스트 함수별 요구사항

아래 목록은 현재 각 함수의 docstring과 대응한다. 입력 매개변수별 수집 사례 수는 `pytest --collect-only`로 확인한다. 원래 48개 통합 함수의 이동·병합·대체 근거와 원문 조회 방법은 [테스트 재편 이력](../history/2026-12-06-test-reorganization.md)에 남긴다.

### [test_mcp_catalog_boundary.py](../../tests/integration/test_mcp_catalog_boundary.py)

**경계:** MCP adapter ↔ Catalog/dispatch

| Test method | Requirement |
| --- | --- |
| `test_statistics_is_discoverable_and_callable_by_read_endpoint` | Check statistics discovery, per-instance views and invalid inputs over stdio. |
| `test_mcp_input_schema_preserves_client_contract` | Each endpoint must advertise its compatible argument schema. |
| `test_mcp_annotations_describe_endpoint_behavior` | Endpoint hints must describe the operations available in this catalog. |
| `test_tool_calls_ignore_extra_top_level_arguments` | Surplus endpoint arguments must not alter catalog dispatch. |
| `test_unavailable_tool_returns_unknown_tool` | Unregistered and disabled catalog names must use the same error contract. |
| `test_write_endpoint_rejects_disabled_tool` | The write endpoint must enforce the operator allowlist. |
| `test_handler_failure_is_not_catalog_failure` | Handler exceptions must map to the tool execution error contract. |
| `test_session_accepts_calls_after_handler_failure` | A failed handler must leave the same MCP session usable. |
| `test_nonfinite_handler_output_is_tool_error` | Non-JSON numeric results must use the structured tool error contract. |
| `test_schema_failure_is_invalid_args` | Catalog validation failures must retain their distinct protocol code. |
| `test_discovery_returns_registered_fixture` | A catalog search must reach the client through the discovery adapter. |
| `test_manifest_reaches_client_unchanged` | The adapter must preserve registered metadata, including aliases and schema. |
| `test_advertised_fixture_example_dispatches` | A published alias and example must be usable at the execution boundary. |
| `test_read_endpoint_denies_before_handler_invocation` | Read authority must reject a writer before its observable side effect. |

### [test_catalog_reload_boundary.py](../../tests/integration/test_catalog_reload_boundary.py)

**경계:** operator allowlist 파일 ↔ 실행 중 Catalog

| Test method | Requirement |
| --- | --- |
| `test_registry_reload_updates_discovery` | Allowlist changes must affect discovery without restarting the session. |
| `test_registry_reload_updates_execution` | Every execution must respect the current allowlist in the same session. |
| `test_registry_reload_preserves_mcp_tool_names` | Enabling or disabling catalog entries must leave MCP endpoints fixed. |
| `test_invalid_registry_rejects_catalog_calls` | Invalid allowlists must fail closed with registry_unavailable. |
| `test_repaired_registry_restores_catalog_calls` | Repairing an invalid allowlist must restore calls without a restart. |
| `test_invalid_registry_preserves_mcp_tool_names` | MCP endpoint discovery must remain available when the allowlist fails. |

### [test_execution_observation_boundary.py](../../tests/integration/test_execution_observation_boundary.py)

**경계:** catalog 이름 등록·실행 ↔ Measurement

| Test method | Requirement |
| --- | --- |
| `test_dispatch_records_normalized_handler_error` | Handler and serialization errors must reach storage after normalization. |
| `test_dispatch_records_call_identity_and_outcome` | Each executed request retains its target, session, run and final outcome. |
| `test_dispatch_records_serialized_envelope_sizes` | Observation receives the full request envelope and compact UTF-8 responses. |
| `test_catalog_registration_links_aliases_to_history` | Server registration must forward canonical and historical names to one identity. |
| `test_tool_returns_while_writer_is_blocked` | A blocked writer and a full observation queue must not block tool responses. |
| `test_response_recording_failure_preserves_tool_result` | A rejected response transaction must preserve results and allow subsequent records. |
| `test_observation_store_failure_preserves_result` | Loss of the actual database must cause observed IO failures without changing output. |

### [test_measurement_sqlite_boundary.py](../../tests/integration/test_measurement_sqlite_boundary.py)

**경계:** Measurement writer·identity·migration ↔ SQLite

| Test method | Requirement |
| --- | --- |
| `test_measurement_database_uses_wal` | Initializing the measurement store enables persistent WAL journal mode. |
| `test_database_assigns_and_preserves_tool_identities` | Registration assigns distinct persistent IDs and retains them when reopened. |
| `test_database_alias_preserves_existing_identity` | Alias registration must bind the existing persistent identity. |
| `test_alias_cannot_rebind_an_existing_name` | An existing name cannot be reassigned to another stored identity. |
| `test_writer_drains_concurrent_calls_and_preserves_first_response` | Accepted concurrent events drain once and duplicate responses preserve the first outcome. |
| `test_v1_migration_preserves_history_and_aliases` | Migration preserves history, identities, alias lookup and foreign-key consistency. |
| `test_v1_migration_rolls_back_failed_copy` | A failed migration rolls back schema and names to the original store. |
| `test_renamed_identity_preserves_persisted_history` | Renaming and reopening retain identity while preserving the original requested names. |
| `test_close_drains_pending_pairs` | Close waits for already accepted queued pairs and persists them before returning. |

### [test_sqlite_engine_boundary.py](../../tests/integration/test_sqlite_engine_boundary.py)

**경계:** sqlite_utils ↔ SQLite 엔진

| Test method | Requirement |
| --- | --- |
| `test_commit_and_close` | A successful transaction commits visible rows and closes its handle. |
| `test_rollback_and_close` | A failed transaction rolls back rows and closes its handle. |
| `test_wal_configuration` | Requested journal, synchronization and FK settings reach the actual connection. |
| `test_wal_requirement_does_not_enable_wal` | A WAL requirement rejects an incompatible database without changing its journal. |
| `test_default_transaction_supports_memory_database` | Default transaction settings permit a real in-memory database. |
| `test_wal_enable_rejects_memory_database` | An engine that cannot persist WAL must fail the requested configuration. |
| `test_foreign_key_violation_rolls_back` | The configured connection enforces foreign keys and rolls back a rejected insert. |
| `test_schema_helpers` | Schema and user_version changes become visible after the transaction commits. |
| `test_schema_failure_rolls_back` | An invalid schema statement rolls back both DDL and version changes. |

### [test_runtime_lifecycle_boundary.py](../../tests/integration/test_runtime_lifecycle_boundary.py)

**경계:** 프로세스·환경 ↔ 실제 main의 시작·종료

| Test method | Requirement |
| --- | --- |
| `test_configuration_profile_preserves_mcp_surface` | Production configuration profiles preserve the same four MCP endpoints. |
| `test_startup_publishes_configured_catalog` | Production main exposes exactly the catalog selected by its environment and allowlist. |
| `test_instance_cutover_and_restart` | Verify fresh production history, CLI parity and isolation of test, benchmark and diagnostic stdio sessions. |
| `test_environment_selects_default_state_database` | Without a DB override, actual main creates its store below XDG_STATE_HOME. |
| `test_normal_shutdown_persists_accepted_calls` | Normal process shutdown retains every accepted application call and matching outcome. |

### [test_external_adapter_boundary.py](../../tests/integration/test_external_adapter_boundary.py)

**경계:** provider adapter ↔ 실제 설정된 CLI/FFI 엔진

| Test method | Requirement |
| --- | --- |
| `test_json_process_exchange` | The configured process returns JSON whose offsets the adapter can consume. |
| `test_generated_artifact_exchange` | The configured process writes the graph artifact that the adapter expects. |
| `test_binding_coordinate_exchange` | The configured binding and adapter agree on character and byte coordinates. |

## 재현용 CLI

저장소 루트에서 실행한다. 시간은 pytest의 setup/call/teardown 단계별 wall time이며, call 안에서 서버를 만들면 기동·종료 비용도 포함된다.

```bash
uv run --locked pytest -m unit -q
uv run --locked pytest -m integration -q
uv run --locked pytest -m integration -n auto --dist=loadgroup -q
uv run --locked pytest -m integration --durations=0 --durations-min=0
uv run --locked pytest --collect-only -q
```

통합 선택에는 이제 in-process 경계도 포함된다. 이전 stdio 전용 suite와 시간 분포를 동등한 workload로 비교하지 않는다. 수행한 검증과 실행 제약은 [테스트 재편 이력](../history/2026-12-06-test-reorganization.md)에 구분한다.

## FastMCP hook characterization (MW01)

| Test method | Requirement |
| --- | --- |
| test_hook_sees_raw_arguments_before_normalization | Hook retains raw arguments; handler receives normalized defaults. Cases: omitted-default, explicit-default, surplus-argument. |
| test_hook_receives_sdk_result_as_tool_result | SDK structured_content and is_error survive conversion. Cases: success, returned-error. |
| test_hook_observes_argument_validation_exception | Validation fails inside call_next before handler entry. |
| test_hook_observes_unknown_endpoint | Unknown endpoints enter the hook then raise NotFoundError. |
| test_hook_propagates_cancellation | Cancellation crosses the hook unchanged. |
| test_sdk_protocol_operations_do_not_enter_call_hook | Legacy initialize, ping, tools/list bypass the hook; tools/call enters once. |
## Measurement middleware boundary

These tests use the production on_call_tool path and real Measurement/SQLite.
Existing execution-observation tests now run through FastMCP too.

| Test method | Requirement |
| --- | --- |
| test_middleware_records_each_endpoint_once | Four public endpoints create one linked pair each (discover/mixed/read/write). |
| test_middleware_preserves_normalized_payload_size | Default and surplus arguments preserve historical bytes (omitted/explicit/extra). |
| test_middleware_preserves_pre_handler_exclusion | Invalid envelope and unknown endpoint remain unobserved (query-validation/missing-args/unregistered-endpoint). |
| test_middleware_failure_preserves_tool_result | Request/response submission exceptions cannot replace output. |
| test_middleware_isolates_concurrent_calls | Concurrent calls retain unique call IDs and completed pairs. |
| test_middleware_records_and_propagates_interruption | Application cancellation records interruption and propagates the same exception. |
| test_middleware_clock_failure_preserves_tool_result | Start/finish clock failures preserve output. |
| test_middleware_restores_nested_scope | Nested calls restore the parent; repeated entry and outside-scope entry cannot double-record. |
## Git checkout boundary

`test_git_stdio_workflow` (GIT-MCP-01) starts the actual production stdio server
with a disposable authorized checkout. It discovers all four schemas/hints, then
status → diff → inspect → selective stage → independent Git index read-back, and
checks stale refs and unsupported binary reporting. It shares only fixture setup
helpers with unit tests; neither server nor pygit2 is mocked.

`tests/test_git_operations.py` maps GIT-01 status; GIT-02 exact bytes/coordinates;
GIT-03 envelope budgets/pagination/TTL/restart; GIT-04 selected/merged/shifted Hunks;
GIT-05 unrelated and same-file staged bytes; GIT-06 index/working/HEAD freshness;
GIT-07 paths/locks/modes/binary/symlink/conflict/gitlink and scan limits.
No retained ref cache exists, so eviction is inapplicable.

## Git backend selection contracts (2026-12-07)

tests/test_git_migration_contract.py owns scoped content work, lazy page patches,
unique-file stage resolution, exact publication failure behavior, linked checkout,
mandatory/split/optional index semantics, explicit unborn refusal, read-only
configured-filter metadata preservation, selected working-byte races and
core.filemode=false. Tests use disposable real Git checkouts and CLI blob/index
oracles. tests/test_git_backend_comparison.py owns experimental library fixture,
byte selection and reset invariants; Dulwich cases skip only when optional package
is absent. tests/integration/test_git_stdio.py continues the real product transport
boundary with temporary XDG_STATE_HOME and existing closed-world endpoints.
