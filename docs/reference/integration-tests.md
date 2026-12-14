# 테스트 선택과 검증 범위

## 기본 실행

저장소 루트에서 `uv sync --locked`로 개발 환경을 준비합니다. 기본 수집 범위는 `tests/`입니다. 테스트는 단위 또는 통합 중 하나로 분류합니다.

```sh
uv run --locked pytest -q -rs
uv run --locked pytest -n 0 -m unit tests
uv run --locked pytest -n 4 --dist=loadgroup -m integration tests
```

실패한 테스트 하나를 다시 실행하려면 `uv run --locked pytest --collect-only -q`에서 확인한 노드 ID를 따옴표로 감싸서 `uv run --locked pytest -q` 뒤에 붙입니다. 예를 들어 아래 명령은 읽기 권한으로 쓰기를 시도할 때 호출 전에 거절되는지 확인합니다.

```sh
uv run --locked pytest -q tests/integration/test_mcp_catalog_boundary.py::test_read_endpoint_denies_before_handler_invocation
```

```sh
# 분류 누락이나 중복 확인. 수집된 항목이 없으면 pytest 종료 코드는 5입니다.
uv run --locked pytest --collect-only -q -m '(not unit and not integration) or (unit and integration)' tests

# 실행 시간 확인
uv run --locked pytest -n 0 -m integration --durations=0 --durations-min=0
```

`--dist=loadgroup`은 모듈 단위 세션과 런타임 프로필을 같은 worker에 배치합니다. pytest의 setup, call, teardown 시간에는 해당 단계에서 발생한 프로세스 기동과 종료 비용이 포함됩니다. 서버 내부 계측과 구분하세요.

## 선택 검증

| 대상 | 준비와 실행 범위 |
| --- | --- |
| 실제 ast-grep CLI와 Trail | 신뢰하는 실행 파일의 절대 경로를 `UTILITY_MCP_AST_GREP`와 `UTILITY_MCP_TRAIL`로 지정합니다. [외부 어댑터](../../tests/integration/test_external_adapter_boundary.py)는 미설정인 CLI만 건너뜁니다. Python 바인딩은 잠금 환경에 포함됩니다. |
| 개발 stdio와 로컬 터널 | `tunnel-client`를 설치하고 [실제 소스 사본을 바꾸는 테스트](development-hmr.md#한-세션에서-확인하기)를 `P5_LIVE=1`로 실행합니다. 운영 자격 증명을 사용하지 않습니다. |
| Observer | `scripts/check observer`로 Node 의존성 설치, 타입, 백엔드 테스트와 빌드를 확인합니다. |

`scripts/check live`는 세 외부 도구를 PATH에서 확인하고 위 설정을 적용해 전체 제품 테스트를 실행합니다. 로컬 Go 프록시는 임의의 루프백 포트를 사용합니다. 개발 서버는 임시 복사본에서 실행하며 운영 터널을 열지 않습니다. Node와 npm이 있으면 초기 설정 없이 Observer를 함께 시작하고 통계와 종료까지 검사합니다.

## 테스트를 추가하거나 정리할 때

입력 변형은 `parametrize`로 묶고 하나의 요구사항과 그 부수효과를 함께 확인합니다. 함수별 실행 목록은 `pytest --collect-only`로 확인합니다.

### 단위 테스트

도구와 컴포넌트의 규칙을 직접 검사합니다. 예를 들어 달력의 경계값과 스키마, 파일 편집 전후의 바이트와 영수증, 레지스트리의 권한 판정, CLI 설정 해석을 검증합니다.

- [공개 도구와 별칭](../../tests/test_provider_exports.py) · [권한과 활성 목록](../../tests/test_registry.py) · [개발 HMR과 세대 일치](../../tests/test_dev_hmr.py) · [CLI와 배포 명령](../../tests/test_utility_cli.py)
- [파일 편집](../../tests/test_independent_rw.py) · [심볼 편집](../../tests/test_python_symbols.py) · [구조 검증](../../tests/test_verify_structure.py) · [Git 인덱스](../../tests/test_git_operations.py) · [Git 호환성](../../tests/test_git_migration_contract.py)

### 통합 테스트

서로 다른 구성 요소가 실제로 만나는 지점을 검사합니다. 프로세스 안에서 실행하는 경우도 포함합니다. 각 파일에 경계, 실제 구성 요소, 준비 데이터, 담당 계약을 명시합니다.

| 대상 | 확인할 계약 |
| --- | --- |
| [MCP와 카탈로그](../../tests/integration/test_mcp_catalog_boundary.py) | 공개 스키마와 접근 힌트, 발견한 ID·별칭·예시 호출, 오류 분류와 후속 호출, 통계 조회. 권한 거부 시 쓰기가 일어나지 않는지 별도 서버에서 허용 호출과 대조합니다. |
| [활성 목록 갱신](../../tests/integration/test_catalog_reload_boundary.py) | 동일 세션에서 발견·실행 권한 갱신, 손상 시 거절, 복구 후 재사용과 공개 도구 목록 유지 |
| [개발 CLI](../../tests/integration/test_development_cli.py) | 고정 모드와 개발 HMR, 프로세스 유지, 변경된 스키마·세대·접근 정책과 실제 기록 일치 |
| [실행 환경](../../tests/integration/test_runtime_lifecycle_boundary.py) | 런타임 프로필별 노출과 실행, 인스턴스 DB 격리, 정상 종료 후 저장과 재시작 |
| [외부 어댑터](../../tests/integration/test_external_adapter_boundary.py) | 실제 엔진의 JSON·생성 파일·문자 및 바이트 좌표 계약 |
| [Git stdio](../../tests/integration/test_git_stdio.py) · [워크스페이스 초기화](../../tests/integration/test_workspace_bootstrap.py) | 선택한 변경의 인덱스 반영을 독립적으로 확인합니다. 초기 기동, 재시작 시 스테이징 보존, 누락된 기존 인덱스의 복구 거부를 검사합니다. |
| [FastMCP 훅](../../tests/integration/test_middleware_hooks.py) · [미들웨어](../../tests/integration/test_middleware_measurement_boundary.py) | 인자 정규화, 진입 전 거절, 중복 기록 방지, 중첩·동시 호출과 취소 전파 |
| [실행과 계측](../../tests/integration/test_execution_observation_boundary.py) | 등록한 이름과 호출의 연결, 결과·크기, 큐 포화·저장 실패 시 응답 보존 |
| [계측과 SQLite](../../tests/integration/test_measurement_sqlite_boundary.py) · [SQLite 엔진](../../tests/integration/test_sqlite_engine_boundary.py) | 식별자와 마이그레이션, 트랜잭션과 롤백, WAL, 연결 종료 |
| [오프라인 v3 후보](../../tests/integration/observation/) | 기록기와 배치 쓰기, 장애 격리, 종료 시 진단, 보존본 변환 및 검증 |

### 격리 원칙

- [공통 자산](../../tests/integration/fixtures/)은 입력과 기대값을 준비합니다. 실제 배포 서버의 기동·종료는 `python -m utility_mcp.server`로 확인합니다.
- 고정된 활성 목록은 한 모듈에서 세션을 공유합니다. 목록을 변경하는 테스트는 `mutable_registry`가 시작 전과 종료 시 원래 내용을 복원합니다. 개별 테스트는 실행 순서에 의존하지 않습니다.
- [호출 도우미](../../tests/integration/client_helpers.py)는 오류 플래그, 구조화된 값, JSON 본문이 일치하는지 확인합니다. 저장 결과는 DB 행을 직접 읽어 대조합니다. 프로토콜의 `tools/list`와 애플리케이션 호출인 `list_tools`는 계측 범위가 다릅니다.
