# Utility-MCP

하나의 MCP 서버에서 도구를 검색하고 읽기·쓰기 권한에 따라 호출합니다. 기본 실행 방식은 stdio입니다. 서버를 시작하면 MCP 호스트가 표준 입출력으로 연결합니다.

## 바로 시작하기

Linux/WSL의 저장소 루트에서 실행합니다. 첫 실행에는 Python 3.11 이상이 필요합니다. Linux x86-64에서는 `uv`가 없으면 검증한 실행 파일을 `.runtime/`에 설치합니다. 서버용 Python과 잠긴 의존성은 자동으로 준비합니다. 호환 wheel이 없는 경우 Rust와 C 컴파일러가 필요할 수 있습니다.

| 원하는 환경 | 실행 | 호스트에 필요한 추가 도구 |
| --- | --- | --- |
| MCP 호스트에 직접 연결 | `./utility dev mcp` | 없음 |
| 로컬 터널과 [Observer](http://127.0.0.1:5174) 함께 실행 | `./utility dev start` | `tunnel-client`, Node 24, npm |
| 기존 고정 stdio 실행 | `uv run --locked utility-mcp` | [uv](https://docs.astral.sh/uv/) |

`dev start`가 출력하는 `mcp_url`에 MCP 클라이언트를 연결합니다. Ctrl+C로 두 서비스를 종료합니다. 개발 환경은 운영 키를 요구하지 않습니다. 포트나 설정을 직접 바꾸려는 경우에만 `./utility init`으로 개인 TOML을 만듭니다. 기존 파일은 유지됩니다.

MCP 호스트에서 `tools/list`로 공개 도구 네 개를 확인합니다. `list_tools`에 `{"query":"calendar"}`를 전달하면 달력 도구의 ID, 입력 스키마, 호출 예시가 반환됩니다. `exec_read_tool`에 아래 인자를 전달하면 `{"date":"2026-12-09"}`를 얻습니다.

```json
{
  "tid": "calendar.compute.nth_weekday_of_month",
  "args": {"year": 2026, "month": 12, "ordinal": 2, "weekday": "wednesday"}
}
```

파일·심볼·Git 도구는 작업할 루트를 지정해 활성화합니다. [도구 계약과 설정](docs/reference/operations.md)에서 각 변수와 기존 클라이언트의 호출 방법을 확인하세요.

## 개발 중 변경 확인

HMR은 신뢰하는 개발 체크아웃에서 `--hmr`로 켭니다. 기본값은 꺼짐입니다.

| 목적 | 실행 명령 |
| --- | --- |
| 터널과 화면에서 같은 세대의 기록 확인 | `./utility dev start --hmr` |
| 같은 세션에서 달력 소스 변경 확인 | `./utility dev mcp --hmr` |
| 로컬 터널로 변경 확인 | `./utility dev tunnel --hmr` 실행 후 출력된 `mcp_url`에 연결 |
| 개발 DB의 호출 통계 확인 | 다른 터미널에서 `./utility dev` 실행 후 [Observer](http://127.0.0.1:5174) 열기 |

[지원하는 변경과 오류 복구](docs/reference/development-hmr.md)를 확인하세요.

## 운영과 검증

`./utility config check prod`로 기존 설정과 외부 키 파일을 확인합니다. 격리 배포를 지원하는 원격 main이 준비되고 배포가 승인되면 `./utility prod` 한 번으로 빌드와 기동, 상태 확인을 수행합니다. [최초 연결과 복구](deploy/README.md#승인-후-사용할-경로)를 먼저 확인하세요.

- 새 서버는 [v3 호출 기록](docs/reference/measurement.md)을 사용합니다. 지정한 기존 v1·v2 DB는 첫 시작 시 백업·변환되므로 전환 전에 [운영 경로와 복구 절차](docs/reference/observation-usage.md)를 확인하세요. 수동 점검은 `uv run --locked utility-mcp-diagnostic`으로 실행합니다.
- [운영 터널](docs/reference/operations.md#운영-터널) · [Docker Compose 배포](deploy/README.md) · [Observer UI](apps/observer-ui/README.md)
- 기본 테스트는 `uv run --locked pytest -q`로 실행합니다. [테스트 선택과 외부 도구 설정](docs/reference/integration-tests.md) · [검사와 빌드](docs/reference/operations.md#검사와-빌드)

## 기여하기

작업 브랜치나 별도 worktree에서 [변경별 검증 안내](AGENTS.md)를 확인하고 `scripts/check`로 제품을 검증하세요. PR에는 바뀐 동작, 재현 방법, 확인하지 못한 범위를 적습니다. 로컬 DB와 실행 로그는 공개하지 않습니다.

[변경 사항](CHANGELOG.md) · [이전 근거와 재현 실험](https://github.com/ooMia/utility-mcp/issues/22)
