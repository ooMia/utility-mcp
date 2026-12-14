# P5 HMR PoC 조사 기록

2026-12-13 KST · Utility-MCP 로컬 기준 커밋 `d8c742cc3345a1de0941c5f97a22b3573a4e2d2f`. GitHub 기본 브랜치에서 EXT-01과 서버 소스를 대조했다. 로컬 작업 트리에는 별도의 운영 통합 변경이 있다.

## P5-R01 · 최초 목표와 현행 구현

- 선행 LOCAL-DEV-MCP의 최초 목표는 ChatGPT에서 허용된 로컬 개발 환경을 읽고 쓰며 개발 작업을 이어가는 것이었다. 도구 인터페이스 변경 후 연결 재시작과 목록 갱신을 반복한 경험도 기록돼 있다. 후속 LoDev의 초기 목표에는 허용된 파일 읽기·쓰기와 도구 데이터의 수집·모니터링·지표 산출이 포함된다. 이 자료들은 HMR의 문제 배경과 제품 계보를 보여 준다. [초기 경험 Discussion #8](https://github.com/ooMia/ooMia/discussions/8) · [LoDev 제품 발견 #42](https://github.com/ooMia/local-dev-mcp/issues/42)
- 확인된 Utility-MCP HMR 설계인 EXT-01은 설정·도구 카탈로그·외부 provider 변경을 한 후보로 준비하고 manifest와 정책을 검증한 뒤 한 번에 활성화하도록 제안한다. 호출은 진입 시 세대를 잡고, 마지막 호출 종료까지 기존 세대의 자원을 유지한다. A→B→A는 세 번의 활성화이며 늦게 기록되는 관측도 진입 세대에 귀속된다. 제품화 검토에는 inline 호출, stale reference, 취소 및 drain까지 포함된다. [EXT-01](https://github.com/ooMia/utility-mcp/blob/d8c742cc3345a1de0941c5f97a22b3573a4e2d2f/docs/superpowers/specs/2026-12-10-ext-01-incubation.md#L32-L49) · [ADR 0003](../adr/0003-completed-observations-and-legacy-archive.md#4-시작-snapshot의-한계와-hmr)
- 서버 시작 시 provider를 조립하고 TID·alias·스키마 검증기를 가진 `Catalog` 하나를 만든다. FastMCP에 등록되는 공개 도구는 `list_tools`, `exec_tool`, `exec_read_tool`, `exec_write_tool` 네 개다. 각 핸들러는 시작 시 조립된 Catalog를 캡처하고 stdio 엔트리포인트는 그 서버 인스턴스를 실행한다. [server.py:81–160](../../src/utility_mcp/server.py#L81-L160) · [registry.py:145–181](../../src/utility_mcp/registry.py#L145-L181)
- `UTILITY_MCP_ENABLED_FILE`에 지정된 JSON은 탐색·호출 시 다시 읽는다. 이미 등록된 TID/alias의 활성 상태는 같은 연결에서 바뀐다. JSON이 유효하지 않으면 프로토콜의 `tools/list`와 네 공개 도구 이름은 유지되지만, 내부 카탈로그 조회와 호출은 `registry_unavailable`을 반환한다. 파일을 복구하면 같은 연결에서 회복한다. 미등록 TID의 새 핸들러·스키마 추가, 원자적 교체, 실패 시 이전 상태 유지, 호출 단위 세대 고정은 이 경로에서 구현되지 않았다. [registry.py:183–276](../../src/utility_mcp/registry.py#L183-L276) · [execution.py:102–131](../../src/utility_mcp/execution.py#L102-L131) · [현행 통합 테스트](../../tests/integration/test_catalog_reload_boundary.py#L54-L151)
- GitHub의 Utility-MCP 이슈·PR에서 HMR/P5 전용 항목을 확인하지 못했다. [RF-01 PR #5](https://github.com/ooMia/utility-mcp/pull/5)는 도구별 동시성 실험이다. P5-R01~R04의 문구는 이번 사용자 요청을 기준으로 삼았다. 그보다 이른 P5 기획 원문은 확인하지 못했고, 로컬 세션 조회 커넥터는 HTTP 429를 반환했다. EXT-01이 연결한 2026-12-09 portfolio plan 경로는 기준 체크아웃에 없다.

### 기준선 재검증

현재 설치 venv에서 `FASTMCP_CHECK_FOR_UPDATES=off .venv/bin/python -m pytest -o addopts= tests/integration/test_catalog_reload_boundary.py -q --tb=short`를 실행했다. 샌드박스에서는 stdio initialize 15초 제한으로 8개 모두 setup 오류가 발생했다. 동일 venv로 허용된 샌드박스 외 실행에서는 8개가 1.70초에 통과했다. 이 결과의 실행 버전은 FastMCP 4.2.9다. 테스트는 현행 allowlist 동작의 기준선이며, 새 핸들러를 동적으로 등록하는 R02 실험은 아직 실행하지 않았다.

## P5-R02 · 같은 연결에서 새 도구 호출

`tools/list`는 MCP 공개 도구 목록이고, 공개 도구 `list_tools`를 호출하면 Utility 내부 TID 목록을 받는다. 내부 TID가 추가돼도 외부 네 도구의 목록은 그대로일 수 있다. 첫 최소 PoC의 검증 대상으로 **새 내부 TID 등록과 호출**을 제안한다. 새 공개 MCP 도구의 노출과 호스트 자동 갱신이 제품 목표라면 그 결과를 별도로 기록한다.

| 단계 | 같은 클라이언트에서 남길 증거 |
| --- | --- |
| 기준 A | stdio 자식 PID, initialize 횟수, 협상된 프로토콜/기능, 외부 도구 목록, 내부 TID 목록, 기존 read 응답. 새 TID의 검색 결과는 비어 있고 직접 요청은 `unknown_tool`. |
| 후보 B | 프로세스 시작 당시 없던 고유 TID·스키마·부작용 없는 read handler를 준비하고 검증한 뒤 명시적으로 한 번 활성화한다. 후보의 식별자와 활성화 승인·완료 시각을 남긴다. |
| 재발견 및 호출 | 동일 stdio 스트림과 PID, 1회 initialize를 유지하며 `list_tools`에서 새 TID와 스키마를 조회하고 `exec_read_tool`의 결과가 후보의 고유 예상값과 일치하는지 확인한다. 기존 TID도 다시 호출한다. |
| 대조 | 기존 allowlist 테스트를 별도로 실행해 사전 등록된 TID 활성화 결과를 기록한다. 프로세스가 재시작되거나 transport가 재연결되면 R02 연결 유지 판정은 실패다. |

기존 테스트의 `connect()`, `production_stdio_params()`, `fixture_stdio_params()`, 구조화 응답 어설션을 재사용할 수 있다. LAB에서 임시 workspace와 실행별 계측 DB를 사용한다. sandbox에서 initialize가 시간 초과되면 동일 환경·아티팩트로 최소 SDK 서버도 실행해 대조하고, 둘 다 실패할 경우 허용된 WSL 실행 환경에서 비교한다. [stdio 테스트 헬퍼](../../tests/integration/client_helpers.py#L44-L102) · [계측 저장소 분리](../../src/utility_mcp/measurement.py#L344-L375)

### SDK와 도구 목록 갱신

- 기준 커밋의 lock은 FastMCP 4.2.7과 MCP SDK 2.3.0이다. 현재 작업 트리 lock과 설치된 `.venv`는 FastMCP 4.2.9, MCP SDK 2.3.0이며 Python은 3.15.2 free-threaded다. 기준 실험은 기준 lock으로 재현하고, 현재 venv의 관찰에는 4.2.9를 명시한다. [기준 lock](https://github.com/ooMia/utility-mcp/blob/d8c742cc3345a1de0941c5f97a22b3573a4e2d2f/uv.lock) · [의존성 범위](../../pyproject.toml#L7-L24)
- 설치된 FastMCP 4.2.9에는 네이티브 `add_tool`/`remove_tool`과 클라이언트 `listen(tools_list_changed=True)`가 있다. `add_tool`은 FastMCP 자체 공개 등록 경로다. Utility의 내부 `Catalog` 교체, 정책 검증, 기존 호출 자원 보존은 Utility에서 별도 검증해야 한다. `fastmcp dev apps --reload`는 MCP Apps 개발 UI 옵션이라 기존 Utility stdio 연결을 보존하는지 판정할 근거로 사용하지 않는다. 설치 소스 위치는 `fastmcp/server/server.py:462`, `fastmcp/client/client.py:1612`, `fastmcp/cli/cli.py:368`이다. [FastMCP 4 프로토콜 설명](https://blog.gofastmcp.com/3mufbh2vcv22o)
- 공개 목록 갱신을 실험하면 먼저 협상 결과를 기록한다. MCP 2025-11-25는 `tools.listChanged`와 `notifications/tools/list_changed`를, 2026-07-28은 `subscriptions/listen`에서 `toolsListChanged: true`로 연 스트림의 알림을 정의한다. 수동 재조회, 알림 수신, 목표 호스트 모델에 대한 새 도구 노출은 따로 관찰한다. 도구 목록 변경 알림 수신만으로 호스트의 자동 갱신을 판정할 수 없다. [2025-11-25 Tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#list-changed-notification) · [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools#list-changed-notification)

### 공개 도구 등록과 알림 API

| 참조 | PoC에서 확인할 동작 |
| --- | --- |
| FastMCP 4.2.9 `add_tool()`, `local_provider.remove_tool(name, version=…)` | 별도 SDK 대조군에서 공개 도구를 추가·제거한 후 같은 연결의 `tools/list`와 `tools/call`을 검사한다. `remove_tool`의 version을 생략하면 같은 이름의 모든 버전을 제거하므로 버전 지정·중복 이름 케이스를 구분한다. Utility 내부 TID 추가는 기존 카탈로그 경로에서 확인한다. [4.2.9 LocalProvider 소스](https://github.com/prefecthq/fastmcp/blob/v4.2.9/fastmcp_slim/fastmcp/server/providers/local_provider/local_provider.py) |
| FastMCP 4.2.9 `notify_tools_changed()` | 등록·제거는 이 메서드를 자동으로 호출하지 않는다. 2026-07-28에서 구독 기능을 켠 서버가 공개 목록 변경을 발행하면, 수신 측은 목록을 다시 조회한다. 이전 handshake 버전은 요청의 `Context.send_notification`과 호스트 수신 여부를 확인한다. [4.2.9 서버 API](https://github.com/prefecthq/fastmcp/blob/v4.2.9/docs/python-sdk/fastmcp-server-server.mdx#notify_tools_changed) · [FastMCP 클라이언트 알림](https://github.com/prefecthq/fastmcp/blob/main/docs/clients/notifications.mdx) |
| MCP Python SDK 2.3.0 `ClientSession.initialize()`, `list_tools()`, `call_tool()` | 현재 통합 헬퍼의 명시적 `initialize()`는 handshake 계열 버전을 협상하며 초기화 결과를 캐시한다. 실제 초기화 횟수의 증거로 클라이언트 메서드 호출 횟수 대신 전송된 `initialize` 요청 개수와 stdio 프로세스/스트림을 기록한다. 2026-07-28 분기는 별도 클라이언트 모드에서 같은 transport 유지와 구독 승인을 확인한다. 그 분기에서는 bare change notification이 stdio에서도 버려진다. [SDK 2.3.0 마이그레이션](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/docs/migration.md) · [2026-07-28 stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) · [Subscriptions](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/subscriptions) |

Context7은 FastMCP 4.2.9 전용 문서 대신 현재 문서를 반환했다. 위 버전별 FastMCP 동작은 Firecrawl로 찾은 태그 소스와 설치된 4.2.9의 `server.py`, `client.py`, `local_provider.py`에서 대조했다. MCP 프로토콜은 TinyFish 검색으로 찾은 버전별 공식 사양과 Context7의 SDK 2.3.0 문서를 대조했다. 4.2.7 런타임에서의 재현 결과는 아직 없다.

## P5-R03 · 실패 시 가용성과 권한

승인된 A가 서비스 중일 때 잘못된 JSON/설정, 중복 TID·alias, 불량 스키마/예제 입력, provider 로딩 실패, 허용 범위를 넓히는 미승인 후보를 각각 적용한다. 실패 전후로 기존 허용 read가 정상 응답하고, 후보 TID가 목록과 호출에 나타나지 않으며, 활성 세대 ID와 권한 스냅샷이 같은지 확인한다. 조회와 호출을 실패 주입 전·중·후에 반복해 일시적인 가용성 손실도 기록한다.

권한 대조는 동일 요청으로 A와 실패 후 A를 비교한다. `exec_read_tool`에서 write 또는 open-world TID가 거절되는지, `exec_write_tool`에서 read TID가 거절되는지, 허용 workspace 밖의 작업이 차단되는지, 실패가 handler 또는 외부 엔진 호출에 도달하지 않았는지 확인한다. 레거시 `exec_tool`은 access/world 제약을 추가하지 않는 혼합 경로다. 별도의 API와 provider 경계가 실제로 유지되는지 확인한다. FastMCP annotations는 시작 시 계산된 힌트이므로 권한 검사의 증거는 dispatch 결과와 부작용 유무를 사용한다. [dispatch](../../src/utility_mcp/execution.py#L102-L131) · [Catalog 실행 검사](../../src/utility_mcp/registry.py#L263-L276) · [annotations](../../src/utility_mcp/mcp_adapter.py#L70-L87)

성공하는 A→B와 B→A 대조에서는 A 호출 하나를 fixture로 대기시킨 뒤 B를 활성화한다. 새 호출은 B, 진행 중인 호출과 그 완료 관측은 A에 남아야 한다. 마지막 A는 새로운 활성화 ID를 가진다. 취소·drain·stale reference·종료형 cleanup 검증은 EXT-01 제품화 근거에 포함하며, 단순 R02 성공과 분리해 결과를 기록한다. 기존 allowlist의 fail-closed 계약을 보존하면서 HMR 후보 검증 실패는 활성 상태에 적용되기 전에 차단한다. [EXT-01](https://github.com/ooMia/utility-mcp/blob/d8c742cc3345a1de0941c5f97a22b3573a4e2d2f/docs/superpowers/specs/2026-12-10-ext-01-incubation.md#L32-L49) · [현행 실패 계약](../../tests/integration/test_catalog_reload_boundary.py#L109-L151)

### 파일 로드, 검증, 실행 수명 관련 참조

- **FastMCP 4.2.9 `FileSystemProvider(reload=True)`**는 요청 시 파일의 컴포넌트를 다시 발견한다. 설치 소스에서 reload/read를 잠금으로 직렬화하지만, 이전 등록 목록을 비운 뒤 성공한 컴포넌트들을 다시 등록하고 실패한 파일은 `failed_files`에 남긴다. 후보 하나의 import가 실패하면 그 파일의 기존 도구가 사라질 수 있다. 파일 재로딩을 대조군으로 쓸 경우 같은 파일의 정상 → import 오류 → 복구 순서로 관찰하면 R03의 이전 상태 유지와 차이를 확인할 수 있다. [4.2.9 FileSystemProvider 소스](https://github.com/prefecthq/fastmcp/blob/v4.2.9/fastmcp_slim/fastmcp/server/providers/filesystem.py)
- **Python 3.15 `importlib.reload()`**는 기존 모듈의 전역 딕셔너리를 재사용하고 이미 다른 곳에 저장한 함수 참조는 자동으로 갱신하지 않는다. 동시 호출에 대해 스레드 안전성도 제공하지 않는다. 따라서 살아 있는 모듈을 제자리에서 다시 읽는 방식은 이전 세대 함수의 참조와 그 함수가 읽는 전역 상태를 함께 검증해야 한다. `os.replace()`는 같은 파일시스템에서 성공한 파일 경로 교체의 원자성을 제공한다. 여러 설정과 provider의 검증·활성화에는 별도 경계가 필요하다. [importlib.reload](https://docs.python.org/3.15/library/importlib.html#importlib.reload) · [os.replace](https://docs.python.org/3.15/library/os.html#os.replace)
- **jsonschema 4.26.0**의 `Draft202012Validator.check_schema()`는 스키마 자체를 검증하고 `validate()`는 예제 또는 실제 인자를 검증한다. 결함 후보를 만들 때 `SchemaError`와 `ValidationError`를 각각 주입하고, 유효한 스키마가 TID 중복이나 권한 확대를 막는지는 Utility의 별도 검사로 확인한다. [jsonschema 검증 API](https://python-jsonschema.readthedocs.io/en/stable/validate/) · [Utility 카탈로그 검증](../../src/utility_mcp/registry.py#L145-L181)
- **FastMCP inline 호출과 AnyIO 4.16.0**. Utility의 `catalog_tool()`은 `run_in_thread=False`를 설정한다. 오래 걸리는 동기 handler는 이벤트 루프를 점유하므로 해당 루프의 reload/cancel 타이밍 실험을 막을 수 있다. 세대 전환의 동시성은 우선 대기 지점이 있는 별도 fixture에서 관찰하고, 현행 inline 호환성은 실제 실행 경로에서 확인한다. worker thread 대안을 검토할 때는 호출 대기를 취소해도 작업 스레드는 계속될 수 있으므로, 이전 세대 자원의 해제 기준을 실제 handler 종료로 검증한다. [Utility MCP 어댑터](../../src/utility_mcp/mcp_adapter.py#L54-L67) · [FastMCP 4.2.9 도구 문서](https://github.com/prefecthq/fastmcp/blob/v4.2.9/docs/servers/tools.mdx) · [AnyIO 스레드](https://anyio.readthedocs.io/en/stable/threads.html) · [AnyIO 취소](https://anyio.readthedocs.io/en/stable/cancellation.html)

## P5-R04 · 실제 작업 비용

실제 개발 과정에서 작은 read 도구 하나 추가와 기존 도구의 스키마 또는 동작 수정 하나를 선택한다. 같은 호스트·런타임·변경 내용·검증 기준으로 현재 방식과 HMR 방식을 짝지어 여러 번 실행한다. 현재 방식에서 필요한 서버 재시작, 재연결, 목록 갱신을 실제로 관찰해 기록한다. 이전 경험은 재시작과 도구 갱신이 반복됐다는 정성 근거다. [초기 경험 Discussion #8](https://github.com/ooMia/ooMia/discussions/8) · [검증 피드백 시간 이슈 #56](https://github.com/ooMia/local-dev-mcp/issues/56)

각 실행에서 다음 항목을 기록한다.

- 변경 시작 → 성공한 실제 호스트 호출의 전체 시간, 저장 → 첫 성공 호출의 반영 시간.
- 셸 명령, UI 조작, 수동 갱신, 재시작, 재연결, 재시도 횟수. 시작 시점과 단계 정의는 양쪽에 동일하게 적용한다.
- 최초 목록 노출과 최초 정상 결과 시각, 기존 도구의 중단 구간과 실패 수, 오류 뒤 복구 비용.
- 작업별 재현 로그, 성공·실패 포함 표본 수, 절대 차이와 중앙값. 목표 호스트가 갱신을 지원하지 않거나 수동 새로고침이 필요한 경우 그 비용도 포함한다.

자동 측정 구간은 Python `time.perf_counter_ns()`의 차이로 기록한다. 이미 stdio 호출을 계측하는 `measure_verify_structure.py`가 같은 타이머를 사용한다. 수동 작업 시간과 호출 구간에 같은 시계를 쓸 수 없는 경우 원자료에 측정 구간과 방법을 함께 적는다. 기준 커밋 및 후보별 lock과 Python 빌드를 기록하고, uv의 `--locked`로 기준 lock이 자동 갱신되는 것을 막는다. [Python 시간 API](https://docs.python.org/3.15/library/time.html#time.perf_counter_ns) · [기존 계측 코드](../../lab/performance/measure_verify_structure.py#L42-L142) · [uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/)

R04의 채택 기준인 최소 절감량과 목표 호스트는 확인된 자료에 명시돼 있지 않다. 실험 전에 기준을 정하고, 그 전까지 결과는 측정값으로 보고한다.
