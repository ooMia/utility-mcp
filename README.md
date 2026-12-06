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

`list_tools("symbols")`로 심볼 검색·조회·수정의 정식 이름과 인자를 확인합니다. 활성 목록에는 항목마다 정식 이름 또는 구형 이름 하나를 지정합니다. 같은 항목의 두 이름을 함께 쓰면 중복으로 처리됩니다. 루트 안의 기존 UTF-8 Python 파일을 대상으로 하며, 수정 참조와 영수증은 서버 재시작 시 만료됩니다. 기존 호출 계측이 활성화돼 있으면 소스와 diff도 호출 기록에 포함될 수 있습니다.

도구 명칭을 `tool` / `tools`로 통일한다. 기존 공개 도구명 `list_utilities`, `exec_utility`, 응답 키 `utilities` 및 오류 코드 `unknown_utility`를 사용하는 클라이언트는 새 계약으로 전환해야 한다. 프로젝트명 `utility-mcp`, Python 패키지 `utility_mcp`, 설정 환경 변수 `UTILITY_MCP_ENABLED_FILE` 를 유지한다. 기존 카탈로그 tid는 별칭으로 계속 호출할 수 있다.

#### 기존 클라이언트 이전

`exec_tool` 제거는 보류했습니다. 기존 커넥터가 이 이름을 제공하고 외부 클라이언트의 이전 여부를 확인할 수 없기 때문입니다. 클라이언트는 발견 결과의 `access`로 실행 엔드포인트를 선택할 수 있습니다. 구형 tid와 정식 tid는 같은 계측 ID를 사용하며, 각 MCP 엔드포인트의 호출명은 별도로 기록됩니다. 제거를 다시 검토하려면 호출자 목록과 실제 이전 기록이 필요합니다. [stdio 계약과 측정 결과](docs/implementation-evidence/R06.md)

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
