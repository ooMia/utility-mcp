# 운영 참조

## 도구 계약

MCP의 `tools/list`는 아래 네 도구를 노출합니다. 카탈로그에 등록된 개별 작업과 인자 스키마는 `list_tools`로 조회합니다.

| MCP 도구 | 호출 계약 |
|---|---|
| `list_tools(query)` | 활성 항목의 정식 `tid`, 구형 이름(`aliases`), 접근 모드(`access`)와 인자 스키마를 반환합니다. |
| `exec_read_tool(tid, args)` | 읽기 권한으로 등록된 닫힌 범위의 작업을 실행합니다. |
| `exec_write_tool(tid, args)` | 쓰기 권한으로 등록된 닫힌 범위의 작업을 실행합니다. Trail 범위 재구축도 여기에 포함됩니다. |
| `exec_tool(tid, args)` | 기존 클라이언트용 혼합 실행 인터페이스입니다. 읽기와 쓰기를 모두 허용하며 변경 가능한 도구로 표시됩니다. |

예를 들어 파일 관찰은 `exec_read_tool`에 `fs.read.native.lines`를 전달하고, 관찰한 줄을 교체할 때는 `exec_write_tool`에 `fs.write.native.replace_lines`와 `read_ref`를 전달합니다. 서버는 등록된 권한과 운영자의 활성 목록을 확인합니다. 접근 모드가 다르면 `access_denied`, 등록되지 않았거나 비활성인 이름이면 `unknown_tool`을 반환합니다.

### 기존 클라이언트 이전

현재 구현은 호환성을 위해 `exec_tool`을 제공합니다. 클라이언트는 발견 결과의 `access`로 실행 엔드포인트를 선택할 수 있습니다. 구형 tid와 정식 tid는 같은 계측 ID를 사용하며, 각 MCP 엔드포인트의 호출명은 별도로 기록됩니다. [목표 endpoint 계약](../adr/0002-behavior-endpoints-and-public-errors.md)은 행위별 endpoint 도입 후 범용 `exec_tool`을 폐기하도록 정했으며 아직 구현되지 않았습니다. 현재 inline 실행을 유지한 근거는 [dispatch 실험 보고서](../../lab/performance/reports/2026-12-06-dispatch-scheduling.md)에 남깁니다.

도구 명칭을 `tool` / `tools`로 통일합니다. 기존 공개 도구명 `list_utilities`, `exec_utility`, 응답 키 `utilities` 및 오류 코드 `unknown_utility`를 사용하는 클라이언트는 새 계약으로 전환해야 합니다. 프로젝트명 `utility-mcp`, Python 패키지 `utility_mcp`, 설정 환경 변수 `UTILITY_MCP_ENABLED_FILE`을 유지합니다. 기존 카탈로그 tid는 별칭으로 계속 호출할 수 있습니다.

## 관리 명령어

WSL Linux x86-64의 CPython 3.15 free-threaded 환경에서 잠긴 `ast-grep-py` 0.51.3을 설치할 때 호환 wheel이 없으면 uv가 소스 배포본을 빌드합니다. 신규 환경에는 Rust 및 C 빌드 도구와 빌드 의존성을 내려받을 수 있는 환경이 필요합니다. Python provider 활성화 조건은 [파일 읽기·쓰기 provider 계약](independent-read-write.md)을 따릅니다.

```sh
# 의존성 동기화
uv sync --locked

# 린트 및 포맷
# 읽기 전용 검사 (등록된 lint/format_check의 범위)
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests

# 파일을 변경할 때만 명시적으로 실행
uv run --locked ruff check --fix src tests
uv run --locked ruff format src tests

# 테스트 실행
uv run --locked pytest -n 0 -m unit tests
uv run --locked pytest -n 4 --dist=loadgroup -m 'integration and not packaging' tests

# 빌드
uv build
```

위 명령의 테스트 선택 범위와 worker 설정은 현재 등록된 unit/integration recipe와 대응합니다. 로그 옵션과 timeout은 `config.toml`을 기준으로 합니다. `--locked`는 lockfile 갱신을 막지만 환경 동기화나 명령의 파일 변경을 막는 옵션은 아닙니다. 서버 재시작이 필요한 recipe 변경은 승인된 유지보수 시점에 적용합니다.

통합 테스트는 함수마다 하나의 요구사항을 검증합니다. [통합 테스트 요구사항과 공식 근거](integration-tests.md)에 함수별 계약, 격리 방식과 선택적 provider의 실행 조건을 관리합니다.

### 정적 타입 검사

저장소 루트에서 제품·테스트·benchmark의 공통 분석 환경을 준비하고, 확인한 Pyright 버전을 명시하여 실행합니다.

```sh
uv sync --locked --group benchmark --group git-experimental
uvx --from 'pyright==1.1.414' pyright --pythonpath "$PWD/.venv/bin/python" --outputjson
```

`pyproject.toml`의 `[tool.pyright]`가 분석 범위 및 execution environment를 정의합니다. `src`, `tests`, `lab/performance`의 현재 코드를 분석하며, 생성된 `.asv`, `runs`, `archive/runs`는 분석 대상에서 제외합니다. 기준 분석 모드는 standard입니다. 종료 코드와 JSON의 파일 수·진단 수를 함께 확인하며, 분석 파일이 0개인 결과는 성공으로 인정하지 않습니다.

제품 의존성은 기존 lock을 사용합니다. `uvx`의 Pyright 배포 버전은 명시적으로 고정하지만, 격리 도구 환경의 전체 전이 의존성까지 제품 lock으로 고정하는 방식은 아닙니다. 현재 등록된 `typecheck` recipe는 `uv run --locked pyright`를 사용하므로 별도 Pyright 설치가 없는 환경에서 실행이 보장되지 않습니다. 위 native 명령을 사용하고, recipe 및 의존성 정책 변경은 승인된 유지보수 시점에 별도로 검증합니다.

의도적인 예외는 해당 행에 사유와 규칙을 남깁니다. `src/utility_mcp/sqlite_utils.py`의 SQLite `LEGACY_TRANSACTION_CONTROL`은 Pyright 1.1.414의 bool 전용 stub과 실제 허용되는 값이 달라 `reportArgumentType`만 제외합니다. SQLite 실행 의미를 바꾸지 않으며, stub 갱신 시 재현 검사 후 예외 제거를 검토합니다. `tests/test_sqlite_utils.py`의 잘못된 인자 전달은 런타임 입력 검증을 확인하는 음성 테스트이므로 같은 규칙만 해당 호출에서 제외합니다. 광범위한 진단 비활성화는 이 두 예외의 대안이 아닙니다.

## 테스트 성능 관리

ASV 실행 방법 및 결과 관리 정책은 [벤치마크 실행 안내](../../lab/performance/benchmarks/README.md)를 참고합니다.

테스트 성능 최적화마다 변경 전후의 benchmark를 동일 조건에서 실행하고, 원시 측정값, 환경, 검증 결과 및 채택 여부를 별도 snapshot으로 보존합니다. 기존 기준선은 덮어쓰지 않으며, 성능 측정과 테스트 격리·회귀 검증을 완료 기준에 포함합니다.

## 호출 계측

요청·응답 기록 흐름과 누락 및 종료 정책은 [호출 계측 문서](measurement.md)를 참고합니다. 현재는 식별자·시각·결과·직렬화 크기 등 메타데이터를 기록하며 요청·응답 원문은 저장하지 않습니다. 허용한 요청 원문 저장은 [목표 설계 ADR 0005](../adr/0005-opt-in-request-cas.md)의 제안입니다.

### Observer UI 운영

저장소 루트에서 제품 환경을 준비한 뒤 `npm --prefix apps/observer-ui ci`와 `npm --prefix apps/observer-ui run start:local`을 실행합니다. 로컬 대시보드에서 계측 DB 검사와 호출 통계를 확인합니다. 서버에 별도 계측 경로를 지정했다면 앱에도 동일한 절대 경로를 전달합니다. MCP와 터널의 health 또는 readiness 주소를 직접 등록하려면 [앱 설정과 복구 안내](../../apps/observer-ui/README.md)를 참고하세요.

## SQLite 벤치마크 baseline

과거 통합 테스트 및 SQLite 실험의 원시 자료와 검증 결과는 [성능 아카이브 인덱스](../../lab/performance/archive/README.md)를 참고합니다. 서로 다른 지연 정의와 실행 환경의 측정은 분리합니다.

## Git operations (opt-in)

`UTILITY_MCP_GIT_ROOT=/absolute/checkout uv run --locked utility-mcp`로 활성화합니다.
[Git 사용법과 결정·제한](git-operations.md)을 참고합니다.

### Git backend comparison

The measured library selection retains pygit2 1.21.0 for the product and the existing git.*.pygit2 catalog IDs. Optional experiments: `uv sync --locked --group benchmark --group git-experimental`. Dulwich is not a runtime fallback.
See [selection evidence](../../lab/performance/git-backend-selection-2026-12-07/README.md) and [Git contract](git-operations.md).