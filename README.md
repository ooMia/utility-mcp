# utility-mcp

등록된 도구 카탈로그를 검색하고 실행하는 MCP 서버입니다.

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

MCP 프로토콜의 `tools/list`는 고정된 두 MCP 도구(`list_tools`, `exec_tool`)를 노출한다. 이 MCP 도구들은 개별 카탈로그 도구(`Tool`)를 검색하고 실행한다.

- `list_tools(query)`: 활성화된 카탈로그 도구의 메타데이터를 `{"tools": [...]}` 형태로 반환한다.
- `exec_tool(tid, args)`: 지정된 카탈로그 도구를 실행한다. 등록되지 않았거나 비활성화된 tid는 `{"error": "unknown_tool"}`을 반환한다.

Python 심볼 도구를 사용하려면 WSL에서 작업 디렉터리를 명시해 서버를 실행합니다.

```sh
UTILITY_MCP_SYMBOL_ROOT="$PWD" uv run --locked utility-mcp
```

`list_tools("symbols")`로 `search`, `inspect`, `edit`, `inspect_change`의 인자 스키마를 조회하고 `exec_tool`로 호출합니다. 활성화 목록을 사용하는 경우 해당 tid도 목록에 추가합니다. 루트 안의 기존 UTF-8 Python 파일을 대상으로 하며, 수정 참조와 영수증은 서버 재시작 시 만료됩니다. 기존 호출 계측이 활성화돼 있으면 소스와 diff도 호출 기록에 포함될 수 있습니다.

도구 명칭을 `tool` / `tools`로 통일한다. 기존 공개 도구명 `list_utilities`, `exec_utility`, 응답 키 `utilities` 및 오류 코드 `unknown_utility`를 사용하는 클라이언트는 새 계약으로 전환해야 한다. 프로젝트명 `utility-mcp`, Python 패키지 `utility_mcp`, 설정 환경 변수 `UTILITY_MCP_ENABLED_FILE` 및 등록된 tid는 유지한다.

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

## 4. 테스트 성능 관리

ASV 실행 방법 및 결과 관리 정책은 [벤치마크 실행 안내](lab/performance/benchmarks/README.md)를 참고한다.

테스트 성능 최적화마다 변경 전후의 benchmark를 동일 조건에서 실행하고, 원시 측정값, 환경, 검증 결과 및 채택 여부를 별도 snapshot으로 보존한다. 기존 기준선은 덮어쓰지 않으며, 성능 측정과 테스트 격리·회귀 검증을 완료 기준에 포함한다.

## 5. 호출 계측

요청·응답 기록 흐름과 누락 및 종료 정책은 [호출 계측 문서](docs/measurement.md)를 참고한다.

## 6. SQLite 벤치마크 baseline

과거 통합 테스트 및 SQLite 실험의 원시 자료와 검증 결과는 [성능 아카이브 인덱스](lab/performance/archive/README.md)를 참고한다. 서로 다른 지연 정의와 실행 환경의 측정은 분리한다.
