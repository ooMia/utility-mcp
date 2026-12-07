# W06: 경계별 검증 책임 정리 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 파일은 연결한 경계를, 테스트 메서드는 유지할 정책을 표현하게 정리한다.
**Architecture:** W01–W05에서 바꾼 계약의 tests는 해당 단계에서 이행한다. W06은 남은 이동·중복·fixture 책임을 정리하고 반례와 정책 소유권을 감사한다.
**Tech Stack:** pytest/AnyIO/xdist, neutral fixture, 현재 외부 엔진 adapter.
**Spec:** [ADR 0001](../../adr/0001-boundary-policy-and-incremental-delivery.md), [정책 이관표](../../adr/test-policy-transition.md), [공통 계획](README.md).

## Global Constraints

특정 도구 기능은 unit이다. 실제 component 연결은 integration이며 subprocess 유무로 나누지 않는다. 소스명·경로·docstring·함수 수를 검사하는 메타 테스트를 만들지 않는다. 공유 fixture를 위해 서로 다른 경계를 억지로 합치지 않는다. 삭제는 정책 폐기 또는 검증 책임 이전의 근거를 갖는다.

## Review Focus

Discovery와 실행 권한 reload, handler 오류와 세션 회복, 공용 helper FK 옵션과 실제 observation 원자성은 서로 다른 결함이다. 비슷해 보인다는 이유로 합치지 않는다. Mutable fixture 공유가 개별 node 실행이나 병렬 실행에서 누수를 만들지 않게 한다.

## 목표 폴더와 주 소유권

| 파일 — `tests/integration/` 기준 | Boundary / 보존할 정책 | 자산 |
| --- | --- | --- |
| `test_B01_client_server.py` | Client ↔ FastMCP: 고정 표면, annotation 의미, 입력 계약, 실패 후 세션 회복 | 중립 stdio server |
| `test_B02_server_dispatcher.py` | Endpoint ↔ dispatcher: 광고 endpoint·canonical args·실행 정책의 전달 | in-process FastMCP + neutral tools |
| `test_B03_dispatcher_handler.py` | Dispatcher ↔ Catalog/handler: schema/handler 오류 분리, 거절 전 부작용 없음 | neutral callable/marker |
| `test_C01_configuration_catalog.py` | 구성 파일 ↔ live Catalog: discovery/인가 reload, fail-closed·복구 | isolated mutable allowlist |
| `test_R01_process_lifecycle.py` | 프로세스/환경 ↔ 실제 main: 시작 바인딩, 실패 격리, 제한된 종료 | 실제 entrypoint, 제어된 child |
| `test_S01_sqlite_engine.py` | sqlite helper ↔ engine: 명시적 옵션, transaction/FK/rollback | 임시 DB |
| `test_E01_adapter_engine.py` | Adapter ↔ 설정된 외부 CLI/FFI: 실제 데이터 교환 | 실제 엔진 fixture |
| `observation/test_O01_execution_recorder.py` | 실행 ↔ recorder: 정체성/결과/크기/선택적 캡처/실패 격리 | neutral handler + 실제 recorder |
| `observation/test_O02_writer_store.py` | Writer ↔ SQLite: batch/FK/CAS 보완/후속 진행 | DB gate·독립 SQL 조회 |
| `observation/test_O03_query_store.py` | Query ↔ SQLite/codec: base/related snapshot·budget·읽기 실패 | 고정 committed 집합 |
| `observation/test_O04_archive_migration.py` | Legacy DB ↔ archive/변환/publish | versioned literal v1/v2 |

관측은 공유 fixture와 하위 경계가 네 개라 폴더로 나눈다. C/R/S/E 각각을 한 파일짜리 폴더로 만들지 않는다. `fixtures/`는 자산만, `conftest.py`는 lifecycle/marker wiring만 소유한다. 위 이름은 작업 지도가 될 뿐 이름 자체를 assertion으로 고정하지 않는다.

## Task W06.1 — 남은 이동과 fixture 수명 정리

**Files:** Move `test_external_adapter_boundary.py` → `test_E01_adapter_engine.py`; merge 잔여 `test_runtime_lifecycle_boundary.py` → R01; W02에서 옮긴 S01 확인. Modify `tests/integration/{conftest,client_helpers}.py`, `fixtures/{tool_assets,server,runtime_profiles,external_engines}.py`; retire 옛 `fixtures/observations.py`의 중복 helper를 새 observation fixture로 이관한 뒤 제거한다.

- [ ] **Step 1 — 현재 수집과 소유권을 기록한다.** `uv run --locked pytest --collect-only -q tests/integration` 결과를 해당 실행 근거로 보존한다. W01–W05에서 이미 제거한 파일을 되살리지 않는다. 현재 남아 있는 함수별로 목표 경계·정책·unit 소유자를 확인한다. 수집 개수 보존 자체를 성공 기준으로 쓰지 않는다.
- [ ] **Step 2 — 옮길 정책을 먼저 그대로 실행한다.** S01/E01/R01의 현재 파일을 개별 선택해 실행하고 skip의 실제 이유를 남긴다. 단순 이동에는 일부러 실패하는 RED를 추가하지 않는다. 빠진 정책을 발견했을 때만 그 결함을 드러내는 새 실패 테스트를 먼저 작성한다.
- [ ] **Step 3 — 파일과 fixture import를 함께 이동한다.** 각 파일 module docstring에 아래처럼 경계/실제 부품/자산/소유권을 설명한다. Fixture에 정책 assertion을 숨기지 않는다.

```python
"""Boundary: endpoint -> application dispatcher.
Real components: FastMCP wrapper, dispatch, Catalog.
Fixture assets: neutral effect descriptors and isolated allowlist.
Owns: advertised invocation policy reaches dispatch without widening it.
"""
```

불변 읽기 session만 module 공유한다. allowlist·DB·CAS 보완·부작용 marker는 함수 단위로 격리한다. Reload fixture는 finally 복구하며 선택된 node가 다른 테스트의 선행 실행에 의존하지 않게 한다. `loadgroup`의 profile/fixture 그룹을 새 경계에 맞게 바꾸되 stateful case를 같은 worker로 모으는 것만으로 격리를 대신하지 않는다. 외부 엔진 미설정은 skip, 설정된 실행 실패는 실패로 유지한다.

- [ ] **Step 4 — 이동 후 선택 실행과 병렬 실행을 확인한다.** `uv run --locked pytest -q tests/integration/test_E01_adapter_engine.py tests/integration/test_R01_process_lifecycle.py tests/integration/test_S01_sqlite_engine.py`; 이어 `uv run --locked pytest -q -n 4 --dist=loadgroup -m 'integration and not packaging' tests`. Mutable C01의 개별 node와 전체 파일을 `-n 0`으로 실행해 선행 실행 의존성이 없는지 확인한다. 구체적인 누수 징후가 없으면 임의 반복 실행을 늘리지 않는다.
- [ ] **Step 5 — 커밋한다.** `test: align remaining integration files with system boundaries`.

## Task W06.2 — 중복 제거와 정책 반례 감사

**Files:** `tests/test_{registry,provider_exports,execution,server,observation_*}.py`, B01–B03/C01/O01–O04/R01; Update `docs/reference/integration-tests.md`, `docs/assets/test-boundaries.svg`, `docs/adr/test-policy-transition.md`, `docs/README.md`.

- [ ] **Step 1 — 이관표를 실제 test 목록에 대조한다.** 명확한 삭제 후보는 다시 사용자에게 묻지 않는다. 아래의 대체가 실행된 경우에만 남은 중복을 제거한다.

| 처리 | 구체적 대상 | 남는 증거 |
| --- | --- | --- |
| 삭제 | 최상위 추가 인자, 정확한 schema title, re-export/handler 객체 identity | SDK 위임, B01 공개 의미, provider 공개 동작, ASV smoke |
| 삭제 | 기본 WAL/NORMAL 강제, 정확한 연결/실패 로그 수 | S01 명시적 옵션, O02 원자성·후속 저장, O01/R01 실패 witness |
| 퇴역 정책 삭제 | tool identity/alias rename 연속성, pair/첫 응답, 무제한 drain, run_id query | O04 원본 보존, 완료 observation 정체성, 유한 종료, 새 query |
| 합침 | 여러 파일의 고정 endpoint 표면, 중복 manifest 전달 | B01 대표 설정 상태, B02 advertised endpoint 실행 |
| 책임 이전 | duration 숫자·UTF-8 산술·오류 class/비유한 값 전체 조합 | observation/execution unit + 실제 연결 대표 O01/B03 |
| 유지 | 설정 discovery와 실행 각각, 거절 전 부작용, 실패 후 세션, 실제 FK/rollback | C01/B03/B01/O02/S01의 별도 결함 |

- [ ] **Step 2 — 새 반례가 실제로 구분하는 실패를 확인한다.** 이미 각 task에서 얻은 RED/GREEN 증거를 우선 사용한다. 다음 핵심 실패에 증거가 없으면 관련 경계의 fixture 주입으로 보완한다: 잘못된 쓰기 정책 전달, handler validation 오분류, 중간 INSERT 실패, 교체 DB 같은 server ID, 불허 CAS 참조, 부분/다중-frame decode, base/related snapshot 분리, full queue shutdown. DB/입력/협력자 장애로 재현하며 소스 경로를 찾아 문자열을 바꾸는 mutation test를 제품 suite에 넣지 않는다.
- [ ] **Step 3 — 중복 assertion을 제거하고 문서를 갱신한다.** 기능별 전체 입력 행렬은 unit 하나가 소유하고 integration은 배선 실패를 드러내는 대표만 둔다. Provider의 심볼/파일 편집 요구사항을 경계 파일에 복제하지 않는다. SVG는 B01–B03 실행 흐름과 O01–O04 관측 흐름, C/R/S/E의 접점을 표현한다. 파일별 메서드→정책 목록은 현재 사실을 적되 정확한 함수 수를 규칙으로 만들지 않는다.
- [ ] **Step 4 — 최종 회귀와 문서 링크를 확인한다.** `uv run --locked ruff check src tests`; `uv run --locked ruff format --check src tests`; `uv run --locked pytest -q -n 0 -m unit tests`; `uv run --locked pytest -q -n 4 --dist=loadgroup -m 'integration and not packaging' tests`. 테스트 수 증감과 skip을 보고하되 감소 자체를 성능 개선으로 주장하지 않는다. 원본의 비구현 정책을 완료로 표시하거나 현재 source 경로 링크를 깨뜨리지 않는다.
- [ ] **Step 5 — 근거와 함께 커밋한다.** `test: remove superseded assertions and document policy ownership`. 삭제 수보다 폐기한 계약·남은 반례·검증 범위를 PR 설명에 기록한다.

## W06 완료 gate

각 유지 정책에 실질적인 주 소유자가 있고 삭제 이유가 설명되어야 한다. 실제 경계를 지나지 않는 fixture assertion으로 통합 테스트를 대체하지 않는다. 최종 static typing gate는 현행 프로젝트에 설치/등록된 도구가 있을 때만 수행하며, 미설치 pyright 실행을 통과로 보고하지 않는다. 성능 판단은 W07의 동일 workload 측정으로 분리한다.
