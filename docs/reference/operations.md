# 운영 참조

## 도구 계약

MCP의 `tools/list`는 공개 도구 네 개를 반환합니다. 개별 작업은 `list_tools`로 검색합니다. [시작 예시](../../README.md#바로-시작하기)에서 캘린더 호출을 확인할 수 있습니다.

| MCP 도구 | 동작 |
| --- | --- |
| `list_tools(query)` | 활성 항목의 정식 `tid`, 별칭, 접근 모드, 입력 스키마와 예시를 반환합니다. |
| `exec_read_tool(tid, args)` | 닫힌 범위의 읽기 작업을 호출합니다. |
| `exec_write_tool(tid, args)` | 닫힌 범위의 쓰기 작업을 호출합니다. Trail 범위 재구축도 포함됩니다. |
| `exec_tool(tid, args)` | 기존 클라이언트용으로 읽기와 쓰기를 모두 허용하며 변경 가능한 도구로 표시됩니다. |

호출할 때마다 서버가 활성 목록과 등록된 권한을 확인합니다. 접근 모드가 다르면 `access_denied`, 미등록 또는 비활성 이름이면 `unknown_tool`을 반환합니다. `UTILITY_MCP_ENABLED_FILE`에 지정한 JSON 배열에는 항목마다 정식 이름 또는 별칭 하나만 넣습니다. 빈 배열은 모든 개별 도구를 비활성화합니다.

기존 클라이언트는 `list_utilities`를 `list_tools`로, `exec_utility`를 `exec_tool` 또는 `access`에 맞는 실행 도구로 바꿉니다. 응답 키는 `tools`, 미등록 오류는 `unknown_tool`입니다. 정식 ID와 별칭은 같은 계측 ID를 사용합니다. 각 공개 도구의 호출명은 별도로 기록됩니다.

## 실행 설정

| 설정 | 용도 |
| --- | --- |
| `config.toml` | 개발 호스트에서 허용할 작업과 실행 명령 |
| `config/development.toml` | `./utility dev`의 워크스페이스, DB와 포트. [개발 안내](development-hmr.md) |
| `config/production.toml` | [격리 배포 후보](../../deploy/README.md#격리-배포-후보)의 경로, 터널과 상태 확인 설정 |
| `apps/observer-ui/config.toml` | [Observer UI](../../apps/observer-ui/README.md#대상-등록)에서 `npm start`로 확인할 대상 |

개인 설정이 없으면 예시의 기본값을 사용합니다. 선택 명령 `./utility init`은 두 환경의 예시 TOML을 복사하며 이미 있는 개인 설정을 보존합니다. 개인 설정, 키, 실행 로그와 DB는 커밋하지 않습니다.

기본 stdio 서버에서는 필요한 작업 루트만 절대 경로로 지정하세요. 아래 명령은 각각 별도 실행 예시입니다.

```sh
UTILITY_MCP_RW_ROOT="$PWD" uv run --locked utility-mcp
UTILITY_MCP_SYMBOL_ROOT="$PWD" uv run --locked utility-mcp
UTILITY_MCP_GIT_ROOT="$PWD" uv run --locked utility-mcp
```

- [파일과 Python 심볼](independent-read-write.md)은 `list_tools`에서 `read-write` 또는 `symbols`로 검색합니다. 줄 교체는 `fs.read.native.lines`가 발급한 `read_ref`를 `fs.write.native.replace_lines`에 전달합니다. 서버를 재시작하면 인스턴스의 참조가 만료됩니다.
- [Git 작업](git-operations.md)은 pygit2를 사용합니다.
- 작업 루트와 개발 HMR은 함께 켤 수 없습니다. [HMR 권한과 변경 범위](development-hmr.md#저장과-권한의-경계)를 확인하세요.

## 운영 터널

[터널 ID](https://platform.openai.com/settings/organization/tunnels)와 [Tunnels Read·Use 권한이 있는 키](https://platform.openai.com/settings/organization/api-keys)를 준비합니다. [tunnel-client](https://github.com/openai/tunnel-client/releases/latest)의 [프로필 안내](https://github.com/openai/tunnel-client/blob/master/docs/end-user-guide.md)에 따라 `CONTROL_PLANE_TUNNEL_ID`와 `CONTROL_PLANE_API_KEY`를 설정한 기존 프로필은 `tunnel-client run --profile utility-mcp`로 실행합니다.

[기존 Compose 운영과 격리 배포 후보](../../deploy/README.md)는 서로 다른 프로젝트와 저장소를 사용합니다. 개발 중에는 운영 연결 없이 `./utility dev tunnel`로 로컬 프록시를 실행할 수 있습니다.

## 호출 기록과 대시보드

[호출 계측 v3](measurement.md)는 요청·응답 메타데이터와 직렬화 크기를 저장합니다. 요청·응답 원문은 저장하지 않습니다. 업데이트 전 [운영 DB 경로와 백업](observation-usage.md)을 확인하세요. 첫 시작에 자동 변환되는 기존 DB는 [오프라인 복사본](observation-migration.md)으로 미리 점검할 수 있습니다.

| 확인 대상 | 명령 |
| --- | --- |
| 수동 진단 | `uv run --locked utility-mcp-diagnostic` |
| 현재 운영 기록 조회 | `uv run --locked utility-mcp-usage --format json` |
| 로컬 운영 DB 대시보드 | `npm --prefix apps/observer-ui ci` 후 `npm --prefix apps/observer-ui run start:local` |
| 개발 DB 대시보드 | `./utility dev` |

[Observer 설정과 복구](../../apps/observer-ui/README.md)에서 계측 파일과 대상별 상태 확인 주소를 지정할 수 있습니다.

## 검사와 빌드

저장소 루트에서 `scripts/check product`를 실행합니다. 잠금 파일로 환경을 맞춘 뒤 Ruff, Pyright, pytest 분류·회귀, wheel과 소스 배포본을 검사합니다. Python 3.15t용 wheel이 없는 의존성에는 Rust와 C 컴파일러가 필요할 수 있습니다.

등록된 `lint`와 `format_check` 작업은 `src tests`를 검사합니다. `scripts/check product`는 CLI와 배포 코드도 검사하며 Pyright를 `uvx`로 실행합니다. 별도 `typecheck` 작업에는 PATH의 Pyright가 필요합니다. `--locked`는 잠금 파일 변경을 막지만 환경 동기화는 수행합니다.

[테스트 선택과 격리](integration-tests.md) · [변경별 검증과 통합 권한](../../AGENTS.md) · [재현 실험과 이전 근거](https://github.com/ooMia/utility-mcp/issues/22)
