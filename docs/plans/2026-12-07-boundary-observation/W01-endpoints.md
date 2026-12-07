# W01: 행위 endpoint와 오류 계약 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** canonical 도구를 정확한 closed-world 행위 endpoint로만 실행하고 공개 오류 의미를 보존한다.
**Architecture:** registry가 명시적 정책을 소유하고 FastMCP wrapper는 이를 그대로 전달한다. 기존 v2 계측은 W05까지 유지한다.
**Tech Stack:** 현행 Python/FastMCP/pytest; 이 단계에서 dependency 변경 없음.
**Spec:** [ADR 0002](../../adr/0002-behavior-endpoints-and-public-errors.md), [공통 계획](README.md).

## Global Constraints

공통 계획의 모든 제약을 적용한다. 후보 공개 집합은 `list_tools`, `read_local`, `append_local`, `ensure_local`, `mutate_local`, `reconcile_local`이다. 기존 세 실행 endpoint의 동시 제거는 **이번 계획의 이행 제안**이다. READ의 무의미한 destructive/idempotent bool, schema title, 최상위 추가 인자 동작을 고정하지 않는다.

W01.1–W01.2는 한 원자적 구현·검토·커밋 묶음이다. Signature/alias와 호출부를 따로 배포하면 현행 서버가 깨지므로 중간 상태를 green checkpoint로 만들지 않는다. 임시 호환 API도 추가하지 않는다.

## Review Focus

서로 다른 쓰기 정책 혼동과 closure late binding은 W01.1–2, 기존 alias allowlist와 공개 표면은 W01.2, handler ValidationError 오분류는 W01.3이 소유한다. 과거 v2 행을 canonical 문자열로 다시 쓰지 않는다.

## Task W01.1 — 명시적 실행 정책과 canonical 등록

**Files:** Modify `src/utility_mcp/registry.py`, `tools/registration.py`, `tools/calendar/nth_weekday_of_month.py`, `tools/{independent_rw,sg_python,python_symbols}.py`, `measurement.py`; Test `tests/test_registry.py`, `test_provider_exports.py`, `test_calendar.py`, `test_measurement_query_tool.py`, `provider_test_assets.py`.

**Interfaces:** `ExecutionEndpoint(name: str, behavior: ToolBehavior)` frozen 값과 다섯 개 literal mapping을 registry에 둔다. `Catalog.execute(tid, args, *, required_behavior: ToolBehavior) -> Object`. `Tool.manifest() -> Object`는 canonical tid/schema/example와 `effect`, `world`, `endpoint`를 제공한다. `Tool.aliases`, alias resolution과 manifest의 alias 광고를 제거한다. 내부 namespace용 read/write 구분이 필요하면 실행 권한과 분리해 유지한다.

- [ ] **Step 1 — 정책 행렬과 거절 전 부작용 테스트를 작성한다.** `neutral_tool(tid, behavior, handler)`를 `provider_test_assets.py`에 추가한다. 입력은 required integer `value`, handler는 전달된 callable이다. 다섯 Effect×다섯 required Effect의 기대 허용 집합은 별도 literal 대각선 5개다. OPEN descriptor는 모든 Effect에서 등록을 거절한다.

```python
def test_rejected_closed_behavior_does_not_invoke_handler():
    calls = []
    tool = neutral_tool("fixture.append", APPEND_CLOSED,
                        lambda value: calls.append(value) or {"value": value})
    catalog = Catalog(None, (tool,))
    with pytest.raises(AccessDeniedError):
        catalog.execute(tool.tid, {"value": 7}, required_behavior=ENSURE_CLOSED)
    assert calls == []
    assert catalog.execute(tool.tid, {"value": 7},
                           required_behavior=APPEND_CLOSED) == {"value": 7}
    assert calls == [7]
```

위 behavior 값은 테스트에 선언한 `ToolBehavior(Effect.*, World.CLOSED)`다. `test_canonical_names_keep_provider_behavior`는 실제 provider의 canonical TID·광고 정책·공개 호출 결과를 검증한다. `run.__func__`나 `id(__self__)` 비교 대신 기존 얻기→사용하기 동작으로 공유 참조를 확인한다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_registry.py tests/test_provider_exports.py`에서 새 signature/strict 쓰기 구분이 없어서 실패해야 한다. fixture/import를 고친 뒤 실제 거절 assertion이 실패하는 것도 확인한다.
- [ ] **Step 3 — registry와 provider 선언을 변경한다.** 등록 중 지원하지 않는 world를 거절하고 execute는 live allowlist→정확한 behavior→내부 schema→handler 순서로 검사한다. 기본 unrestricted 실행 인자를 없앤다. PythonSymbols TID는 기존 `fs.read.symbols.*`, `fs.write.symbols.edit`를 명시하여 AccessMode 정리 때문에 이름이 바뀌지 않게 한다. 실제 provider를 근거 없이 APPEND/ENSURE/RECONCILE로 승격하지 않는다. 현재 READ/MUTATE 선언을 유지한다. `measurement.query_calls`의 공개 alias만 제거하고 옛 DB 테이블/조회는 유지한다.
- [ ] **Step 4 — W01.2 호출부 변경 후 GREEN을 확인한다.** 위 명령과 `uv run --locked pytest -q tests/test_calendar.py tests/test_python_symbols.py tests/test_independent_rw.py tests/test_sg_python.py tests/test_measurement_query_tool.py`를 실행한다. 선택적 parser skip은 별도 기록한다.
- [ ] **Step 5 — W01.2와 함께 검토한다.** 단독 commit하지 않고 아래 전체 실행 gate 뒤 두 하위 task의 파일을 명시적으로 stage한다.

## Task W01.2 — 실제 MCP 표면·discovery·설정 경계

**Files:** Modify `server.py`, `mcp_adapter.py`, `execution.py`, `lab/performance/benchmarks/{catalog_reads,sqlite_writer}.py`, `tests/test_{execution,server}.py`, `tests/integration/{client_helpers,conftest,test_execution_observation_boundary,fixtures/tool_assets,fixtures/server,fixtures/runtime_profiles,fixtures/observations}.py`; Create `tests/integration/test_B01_client_server.py`, `test_B02_server_dispatcher.py`, `test_B03_dispatcher_handler.py`, `test_C01_configuration_catalog.py`; 이관 후 기존 `test_mcp_catalog_boundary.py`, `test_catalog_reload_boundary.py` 제거.

**Interfaces:** `catalog_tool(handler, annotations, *, name: str) -> FunctionTool`는 SDK `FunctionTool.from_function(..., name=name, annotations=annotations, run_in_thread=False)`를 사용한다. `dispatch(catalog, measurement, endpoint: ExecutionEndpoint, tid: str, args: Object) -> CallToolResult`. B02는 실제 FastMCP in-process client로 이 함수를 통과한다. Test asset은 다섯 Effect별 `fixture.<effect>`, distinct marker, canonical example `{"value":7}`를 제공한다.

- [ ] **Step 1 — 세 경계와 C01의 정책 테스트를 작성한다.** B01의 expected 집합은 여섯 literal 이름으로 작성한다. 정상/빈/손상 allowlist에서도 집합이 같다. READ는 read-only/closed 의미만, 쓰기는 각각 `(destructive,idempotent)=(F,F),(F,T),(T,F),(T,T)`를 확인한다. B02는 발견 결과가 제시한 endpoint로 같은 canonical example을 실행한다.

```python
async def test_advertised_endpoint_executes_canonical_example(client):
    manifest = await call(client, "list_tools", {"query": "fixture.ensure"})
    item = manifest["tools"][0]
    assert item["tid"] == "fixture.ensure"
    assert item["endpoint"] == "ensure_local"
    assert await call(client, item["endpoint"],
                      {"tid": item["tid"], "args": {"value": 7}}) == {"value": 7}
```

`client`와 `call`은 기존 session/helper를 새 neutral assets에 연결해 사용한다. B03는 W01.1의 부작용 반례를 실제 dispatcher↔Catalog↔handler 연결에서 대표 1회 검증한다. C01의 `test_changed_allowlist_updates_discovery_and_execution`, `test_invalid_then_repaired_allowlist_fails_closed_and_recovers`는 같은 객체의 파일 교체와 실제 호출을 확인한다. 구형 alias-only 목록은 구성 실패, 유효 목록에서 구형 TID 실행은 `unknown_tool`이다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/integration/test_B01_client_server.py tests/integration/test_B02_server_dispatcher.py tests/integration/test_B03_dispatcher_handler.py tests/integration/test_C01_configuration_catalog.py`에서 옛 네 표면/endpoint field 부재/잘못된 정책 전달을 확인한다.
- [ ] **Step 3 — wrapper와 모든 호출부를 변경한다.** 각 closure가 독립 policy를 캡처하고 공개 signature에는 `tid,args`만 남긴다. 빈 행위도 endpoint는 등록한다. 수동 `CatalogFunctionTool.run` 인자 필터와 schema title/additionalProperties 변형을 제거한다. 최상위 초과 인자 테스트는 대체 없이 삭제한다. Endpoint↔Catalog 이름 충돌 검사는 관측 fallback 밖에 둔다. v2에는 여섯 endpoint와 canonical TID를 `register_names`로 등록하고 startup `register_alias` 반복을 없앤다. 기존 행/이력은 수정하지 않는다. Dispatch·test helper·catalog benchmark의 구형 access/world 호출과 alias 참조를 같은 묶음에서 갱신한다. SQLite benchmark도 현행 import/호출을 유지한다.
- [ ] **Step 4 — 결합한 GREEN gate를 확인한다.** W01.1 tests, 위 네 경계, 기존 runtime, 전체 unit/integration과 ASV discovery를 실행한다. 고정 표면은 B01, 실제 main 환경·catalog는 R01 이관 전까지 유지한다. v2 임시 DB의 재시작에서 기존 행 보존과 새 canonical 기록을 확인한다.
- [ ] **Step 5 — 문서와 함께 두 task를 커밋한다.** `feat: expose strict canonical behavior endpoints`. Fixture·allowlist·예제와 consumer도 포함한다. ADR에는 실제 채택한 이름과 이행 상태만 기록한다.

## Task W01.3 — 오류의 소유 계층과 benchmark 소비자

**Files:** Create `src/utility_mcp/errors.py`; Modify `execution.py`, `tests/test_execution.py`, B01/B03; Modify `lab/performance/benchmarks/catalog_reads.py`, `sqlite_writer.py`, `lab/performance/benchmarks/README.md`, `lab/performance/graph_interleaving.py`; historical `matrix_server.py`, `run_matrix.py`, `codex_matrix.py`는 아래 방침으로 정리한다.

**Interfaces:** `ApplicationError(code: str)`는 의도한 application 계약 오류다. Query가 W05에서 `invalid_args/access_denied`를 이 통로로 반환한다. 기존 `RWError`/`SymbolOperationError`의 공개 code도 보존한다. 일반 `KeyError`, `jsonschema.ValidationError`, 직렬화 실패는 `tool_execution_failed`; 관측한 BaseException 중단은 재전파한다.

- [ ] **Step 1 — 오류 반례를 작성한다.** Unit은 schema rejection, handler 같은 예외 class, NaN/±Inf, intentional application error를 parameterize한다. B03는 실제 validation과 handler error가 다른 code인지, B01은 실패 뒤 같은 session 성공을 검증한다.

```python
def test_handler_validation_error_is_execution_failure(dispatch_case):
    failed = dispatch_case(handler_raises=ValidationError("inside handler"))
    assert failed.is_error
    assert failed.structured_content == {"error": "tool_execution_failed"}

def test_explicit_application_error_keeps_its_code(dispatch_case):
    denied = dispatch_case(handler_raises=ApplicationError("access_denied"))
    assert denied.structured_content == {"error": "access_denied"}
```

`dispatch_case`는 `tests/test_execution.py`의 fixture로 neutral 실제 Tool/Catalog와 v2 기록 double을 조합하고 한 번 dispatch한다. 기대 code는 fixture가 계산하지 않는다.

- [ ] **Step 2 — RED를 확인한다.** `uv run --locked pytest -q tests/test_execution.py tests/integration/test_B03_dispatcher_handler.py`.
- [ ] **Step 3 — 오류 정규화와 소비자를 변경한다.** Query를 위해 일반 handler ValueError를 input error로 재분류하지 않는다. W01.2에서 바꾼 catalog benchmark에 구형 probe의 조용한 skip이 남지 않았는지 확인한다. SQLite benchmark는 `execution`/`mcp_adapter`에서 직접 import해 server re-export를 제거한다. Import identity test는 삭제하고 실제 ASV discovery/smoke로 확인한다.

`is_error=True`인데 code가 NULL/빈 문자열/문자열 밖이면 `tool_execution_failed`로 정규화한다. 새 recorder가 같은 값을 저장하도록 W03에 전달하며 관측 code만 고쳐 caller 결과와 어긋나게 하지 않는다.
- [ ] **Step 4 — GREEN과 benchmark smoke를 확인한다.** 같은 tests, 전체 unit/integration, `uv run --locked --group benchmark asv check --config lab/performance/asv.conf.jsonc`. compatible current catalog/SQLite case는 W07의 고유 smoke config로 quick/dry-run한다. 과거 mixed/split matrix는 `71c835a`의 별도 checkout에서만 재현한다고 보고서/README에 명시하고, 현행 active 경로의 세 legacy matrix script는 보존 커밋 참조로 퇴역시킨다. 새 current endpoint benchmark는 W07의 canonical workload로 만든다. 옛 C00–C03 label에 의미가 다른 새 측정을 덮어쓰지 않는다.

`graph_interleaving.py`는 `run_matrix.provenance`를 import하므로 먼저 driver 자체·src·lock의 fingerprint helper로 분리한다. 사라질 matrix server 경로를 새 fingerprint에 남기지 않는다. Graph probe import/CLI 도움말을 smoke하며 실제 외부 엔진 미설정은 실행 검증과 구분한다.
- [ ] **Step 5 — 커밋한다.** `refactor: preserve error contracts and migrate benchmark consumers`.

## W01 완료 gate

다섯 행위의 unit 행렬, B01–B03/C01의 실제 연결, 현재 제품 도구 unit, old v2 기록 보존, ASV consumer 호환이 확인돼야 한다. `test_catalog_registration_links_aliases_to_history`는 실제 요청 TID/endpoint 보존으로 교체하지만, v2 자체의 migration/identity tests는 새 모델 전환 전까지 남긴다. 다음 단계는 W02이며 운영 DB 이관은 하지 않는다.
