# Utility-MCP

하나의 MCP 서버에서 도구를 검색하고 읽기·쓰기 권한에 따라 호출합니다. 기본 실행 방식은 stdio입니다. 서버를 시작하면 MCP 호스트가 표준 입출력으로 연결합니다.

## 바로 시작하기

Linux 또는 WSL에서 Python 3.15t와 [uv](https://docs.astral.sh/uv/)를 사용합니다. 호환 wheel이 없는 의존성을 빌드할 때는 Rust와 C 컴파일러가 필요합니다.

```sh
uv sync --locked
uv run --locked utility-mcp
```

MCP 호스트에서 `tools/list`로 공개 도구 네 개를 확인합니다. `list_tools`에 `{"query":"calendar"}`를 전달하면 달력 도구의 ID, 입력 스키마, 호출 예시가 반환됩니다. `exec_read_tool`에 아래 인자를 전달하면 `{"date":"2026-12-09"}`를 얻습니다.

```json
{
  "tid": "calendar.compute.nth_weekday_of_month",
  "args": {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}
}
```

파일·심볼·Git 도구는 작업할 루트를 지정해 활성화합니다. [도구 계약과 설정](docs/reference/operations.md)에서 각 변수와 기존 클라이언트의 호출 방법을 확인하세요.

## 개발 중 변경 확인

`./utility`는 Python 3.14 이상에서 실행합니다. 저장소 루트에서 `./utility init`으로 개인 설정을 만들고 `./utility config check dev`로 확인합니다. 기존 설정은 유지됩니다.

| 목적 | 실행 명령 |
| --- | --- |
| 개발 DB를 사용하는 고정 stdio 서버 | `./utility dev mcp` |
| 같은 세션에서 달력 소스 변경 확인 | `./utility dev mcp --hmr` |
| 로컬 터널로 변경 확인 | `./utility dev tunnel --hmr` 실행 후 출력된 `mcp_url`에 연결 |
| 개발 DB의 호출 통계 확인 | 다른 터미널에서 `./utility dev` 실행 후 [Observer](http://127.0.0.1:5174) 열기 |

HMR은 기본으로 꺼져 있습니다. 신뢰하는 개발 체크아웃에서만 켜세요. 로컬 터널에는 `tunnel-client`가 필요하며 운영 키와 Tunnel ID는 사용하지 않습니다. [지원하는 변경과 오류 복구](docs/reference/development-hmr.md)를 확인하세요.

## 운영과 검증

- 새 서버는 [v3 호출 기록](docs/reference/measurement.md)을 사용합니다. 지정한 기존 v1·v2 DB는 첫 시작 시 백업·변환되므로 전환 전에 [운영 경로와 복구 절차](docs/reference/observation-usage.md)를 확인하세요. 수동 점검은 `uv run --locked utility-mcp-diagnostic`으로 실행합니다.
- [운영 터널](docs/reference/operations.md#운영-터널) · [Docker Compose 배포](deploy/README.md) · [Observer UI](apps/observer-ui/README.md)
- 기본 테스트는 `uv run --locked pytest -q`로 실행합니다. [테스트 선택과 외부 도구 설정](docs/reference/integration-tests.md) · [검사와 빌드](docs/reference/operations.md#검사와-빌드)

## 기여하기

작업 브랜치나 별도 worktree에서 [변경별 검증 안내](AGENTS.md)를 확인하고 `scripts/check`로 제품을 검증하세요. PR에는 바뀐 동작, 재현 방법, 확인하지 못한 범위를 적습니다. 로컬 DB와 실행 로그는 공개하지 않습니다.

[변경 사항](CHANGELOG.md) · [이전 근거와 재현 실험](https://github.com/ooMia/utility-mcp/issues/22)
