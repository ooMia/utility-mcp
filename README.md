# utility-mcp

등록된 도구 카탈로그를 검색하고 실행하는 MCP 서버입니다.

[문서 안내](docs/README.md)에서 현재 사용법, 목표 설계 ADR, 검증 이력을 확인할 수 있습니다.

## 1. 준비

- Python 3.15t (no-gil; freethreaded)
- [uv](https://docs.astral.sh/uv/)
- Python 3.15t용 `watchfiles` 휠이 없는 환경에서는 최초 동기화 시 소스 빌드에 Rust와 C 컴파일러가 필요합니다.

```sh
uv sync --locked
```

## 2. 실행

### 1. stdio

```sh
uv run utility-mcp
```

### 개발 전용 HMR과 로컬 터널

```sh
./utility init
./utility dev mcp --hmr
```

로컬 HTTP MCP가 필요하면 `./utility dev tunnel --hmr`로 시작하고 출력된 `mcp_url`을 사용합니다.
신뢰된 개발 체크아웃에서 캘린더 소스를 저장한 뒤 `list_tools`를 호출하면 같은 세션에서 변경을 확인할 수 있습니다.
기본값은 꺼져 있습니다. [사용법과 지원 범위](docs/reference/development-hmr.md)에서 권한 설정과 오류 복구 방법을 확인하세요.

### 2. tunnel-client (ChatGPT)

1. `CONTROL_PLANE_TUNNEL_ID`, `CONTROL_PLANE_API_KEY` 발급
    - [OpenAI Platform : tunnels](https://platform.openai.com/settings/organization/tunnels)
    - [OpenAI Platform : api-keys](https://platform.openai.com/settings/organization/api-keys)
      - Permissions: Tunnels[Read, Use]
2. [tunnel-client](https://github.com/openai/tunnel-client/releases/latest) 다운로드
    - [end-user-guide](https://github.com/openai/tunnel-client/blob/master/docs/end-user-guide.md)

```sh
tunnel-client run --profile utility-mcp
```

### 3. 도구 계약

MCP의 `tools/list`는 아래 네 도구를 노출합니다. 카탈로그에 등록된 개별 작업과 인자 스키마는 `list_tools`로 조회합니다.

| MCP 도구 | 호출 계약 |
|---|---|
| `list_tools(query)` | 활성 항목의 정식 `tid`, 구형 이름(`aliases`), 접근 모드(`access`)와 인자 스키마를 반환합니다. |
| `exec_read_tool(tid, args)` | 읽기 권한으로 등록된 닫힌 범위의 작업을 실행합니다. |
| `exec_write_tool(tid, args)` | 쓰기 권한으로 등록된 닫힌 범위의 작업을 실행합니다. Trail 범위 재구축도 여기에 포함됩니다. |
| `exec_tool(tid, args)` | 기존 클라이언트용 혼합 실행 인터페이스입니다. 읽기와 쓰기를 모두 허용하며 변경 가능한 도구로 표시됩니다. |

예를 들어 파일 관찰은 `exec_read_tool`에 `fs.read.native.lines`를 전달하고, 관찰한 줄을 교체할 때는 `exec_write_tool`에 `fs.write.native.replace_lines`와 `read_ref`를 전달합니다. 서버는 등록된 권한과 운영자의 활성 목록을 확인합니다. 접근 모드가 다르면 `access_denied`, 등록되지 않았거나 비활성인 이름이면 `unknown_tool`을 반환합니다.

Python 심볼 도구를 사용하려면 WSL에서 작업 디렉터리를 명시해 서버를 실행합니다.

```sh
UTILITY_MCP_SYMBOL_ROOT="$PWD" uv run --locked utility-mcp
```

`list_tools("symbols")`로 심볼 검색·조회·수정의 정식 이름과 인자를 확인합니다. 활성 목록에는 항목마다 정식 이름 또는 구형 이름 하나를 지정합니다. 같은 항목의 두 이름을 함께 쓰면 중복으로 처리됩니다. 루트 안의 기존 UTF-8 Python 파일을 대상으로 하며, 수정 참조와 영수증은 서버 재시작 시 만료됩니다. 현재 호출 계측은 식별자·시각·결과·직렬화 크기 등의 메타데이터를 저장하며 요청·응답 원문은 저장하지 않습니다. 허용한 요청의 원문 저장은 [목표 설계 ADR](docs/adr/0005-opt-in-request-cas.md)에 정의되어 있습니다.

도구 명칭을 `tool` / `tools`로 통일한다. 기존 공개 도구명 `list_utilities`, `exec_utility`, 응답 키 `utilities` 및 오류 코드 `unknown_utility`를 사용하는 클라이언트는 새 계약으로 전환해야 한다. 프로젝트명 `utility-mcp`, Python 패키지 `utility_mcp`, 설정 환경 변수 `UTILITY_MCP_ENABLED_FILE` 를 유지한다. 기존 카탈로그 tid는 별칭으로 계속 호출할 수 있다.

#### 기존 클라이언트 이전

현재 구현은 호환성을 위해 `exec_tool`을 제공합니다. 클라이언트는 발견 결과의 `access`로 실행 엔드포인트를 선택할 수 있습니다. 구형 tid와 정식 tid는 같은 계측 ID를 사용하며, 각 MCP 엔드포인트의 호출명은 별도로 기록됩니다. [목표 endpoint 계약](docs/adr/0002-behavior-endpoints-and-public-errors.md)은 행위별 endpoint 도입 후 범용 `exec_tool`을 폐기하도록 정했으며 아직 구현되지 않았습니다. 현재 inline 실행을 유지한 근거는 [dispatch 실험 보고서](lab/performance/reports/2026-12-06-dispatch-scheduling.md)에 남깁니다.

## 3. 관리

```sh
uv sync --locked

uv run --locked ruff check --fix
uv run --locked ruff format
uv run --locked ruff check
uv run --locked ruff format --check

uv run --locked pytest -m unit
uv run --locked pytest -m integration

uv build
```

통합 테스트는 함수마다 하나의 요구사항을 검증한다. [통합 테스트 요구사항과 공식 근거](docs/reference/integration-tests.md)에 함수별 계약, 격리 방식과 선택적 provider의 실행 조건을 관리한다.

## 4. 테스트 성능 관리

ASV 실행 방법 및 결과 관리 정책은 [벤치마크 실행 안내](lab/performance/benchmarks/README.md)를 참고한다.

테스트 성능 최적화마다 변경 전후의 benchmark를 동일 조건에서 실행하고, 원시 측정값, 환경, 검증 결과 및 채택 여부를 별도 snapshot으로 보존한다. 기존 기준선은 덮어쓰지 않으며, 성능 측정과 테스트 격리·회귀 검증을 완료 기준에 포함한다.

## 5. 호출 계측

요청·응답 기록 흐름과 누락 및 종료 정책은 [호출 계측 문서](docs/reference/measurement.md)를 참고한다.
운영 기록은 새 버전의 첫 실행부터 별도 `production/` 디렉터리에 저장한다. 업데이트 전에 [운영 DB 전환 및 도구별 통계](docs/reference/observation-usage.md)를 확인한다. 수동 점검에는 `uv run --locked utility-mcp-diagnostic`을 사용한다.

### Observer UI

운영 환경의 서버·대시보드와 SQLite 볼륨은 [Docker Compose 배포 안내](deploy/README.md)를 참고하세요.

Observer UI는 [모두의 AI 실험실 바이브 코딩 서비스](https://aitestbed.kr)를 활용하여 최초 생성되었습니다.

[공식 로컬 관측 앱](apps/observer-ui/README.md)에서 실행 환경과 계측 DB의 가용성, 상태 전환 이력, MCP 호출 통계를 확인할 수 있습니다. Ubuntu/WSL과 Node.js 24 환경에서 저장소 루트 기준으로 실행합니다.

```sh
uv sync --locked
npm --prefix apps/observer-ui ci
npm --prefix apps/observer-ui run start:local
```

[대시보드](http://localhost:5173)를 열고 호출 통계가 필요할 때 **MCP 호출 분석**을 선택하세요. 별도 MCP·터널 검사 주소를 등록할 때는 앱 설정을 작성하고 `npm --prefix apps/observer-ui start`를 사용합니다.

## 6. SQLite 벤치마크 baseline

과거 통합 테스트 및 SQLite 실험의 원시 자료와 검증 결과는 [성능 아카이브 인덱스](lab/performance/archive/README.md)를 참고한다. 서로 다른 지연 정의와 실행 환경의 측정은 분리한다.

## 7. Git operations (opt-in)

`UTILITY_MCP_GIT_ROOT=/absolute/checkout uv run --locked utility-mcp`로 활성화한다.
[Git 사용법과 결정·제한](docs/reference/git-operations.md)을 참고한다.

### Git backend comparison

The measured library selection retains pygit21.21.0 for the product and the existing
git.*.pygit2 catalog IDs. Optional experiments: uv sync --locked --group benchmark
--group git-experimental. Dulwich is not a runtime fallback.
See [selection evidence](lab/performance/git-backend-selection-2026-12-07/README.md)
and [Git contract](docs/reference/git-operations.md).
