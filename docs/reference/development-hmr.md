# 개발 중 캘린더 도구를 같은 MCP 세션에서 변경하기

Linux/WSL 개발 체크아웃에서 동작한다. 프로젝트는 Python 3.15t와 uv, `./utility` 실행에는 Python 3.11 이상을 사용한다. 로컬 터널은 `tunnel-client` 0.0.21로 확인했다.

## 시작

```sh
./utility dev start --hmr
```

위 명령은 로컬 프록시와 Observer를 함께 시작한다. stdio만 필요하면 `./utility dev mcp --hmr`을 실행한다. 설정 파일이 없으면 예시의 기본값을 읽는다. 포트 등을 바꾸려면 `./utility init`으로 개인 TOML을 만든다. 기존 파일은 유지한다. `config/development.toml`은 로컬 전용이다. 이전 개발 예시의 `${paths.state}/production/measurement.sqlite3` 설정은 해당 하위 디렉터리가 없을 때만 메모리에서 새 기본 경로로 해석한다. 기존 디렉터리가 있으면 기록을 먼저 확인하고 예시에 따라 `measurement_db`를 `${paths.state}/measurement.sqlite3`로 맞춘다. 과거 DB를 자동으로 이동하거나 합산하지 않는다.

stdio 호스트에는 명령을 체크아웃 안의 `utility` 절대 경로로, 인자를 `["dev", "mcp", "--hmr"]`로 지정한다. 표준 입력을 열어둔다. 터널을 통하려면 별도 실행 경로를 사용한다.

```sh
./utility dev tunnel --hmr
```

Go dev proxy가 출력하는 JSON에서 `mcp_url`을 HTTP MCP 클라이언트에 전달한다. 이 URL은 해당 프로세스가 살아 있는 동안 로컬에서만 유효하다. 두 포트는 모두 127.0.0.1의 임시 포트다. 운영 키, 프로필과 Tunnel ID는 쓰지 않는다. 실제 사용자의 ChatGPT 세션은 연결되지 않는다. 같은 장비의 다른 프로세스가 로컬 포트에 접근할 수 있으므로 신뢰할 수 있는 개발 장비에서만 사용한다.

두 명령 모두 `--hmr`을 빼면 고정 모드로 시작한다. 셸의 HMR 옵션이나 작업 루트, 운영 계측 경로를 자동으로 가져오지 않는다. 기존 `uv run --locked utility-mcp`와 운영 Compose 경로도 그대로 사용할 수 있다.

## 한 세션에서 확인하기

1. `initialize`와 `notifications/initialized` 후 `tools/list`에서 네 공개 도구를 확인한다. 아래 예시는 각 `tools/call`의 params다.
2. 첫 요청에서 캘린더를 찾고 두 번째 요청으로 2026년 12월 둘째 수요일을 구한다.

```json
{"name":"list_tools","arguments":{"query":"calendar"}}
```

```json
{"name":"exec_read_tool","arguments":{"tid":"calendar.compute.nth_weekday_of_month","args":{"year":2026,"month":12,"ordinal":2,"weekday":"wednesday"}}}
```

3. 결과는 `{"date":"2026-12-09"}`다. [캘린더 소스](../../src/utility_mcp/tools/calendar/nth_weekday_of_month.py)에서 설명을 바꾸고 저장한 뒤 첫 요청을 반복한다. 이때 새 설명과 증가한 세대 번호가 보인다. 인자 이름을 바꾼 경우 스키마와 예제, 핸들러를 함께 수정하고 `list_tools`에서 새 인자를 다시 읽는다.
4. 아래 코드를 이 파일 맨 아래에 추가하면 개발용 읽기 도구를 하나 더 시험할 수 있다. 적용할 때마다 현재 권한 목록도 충족해야 한다.

```python
from dataclasses import replace

EXTRA_TOOLS = (replace(TOOL, tid="calendar.dev.preview", aliases=()),)
```

5. 추가 코드를 지우고 요청을 반복하면 새 세대에서 해당 도구는 `unknown_tool`이 된다. 내용이 처음과 같아도 세대 번호는 증가한다. 확인을 마치면 호스트에서 연결을 종료하거나 터널에 Ctrl+C를 보낸다.

실제 소스를 건드리지 않고 위 경로를 검증하려면 아래 명령을 사용한다. 임시 체크아웃에서 stdio 고정 모드와 HMR, 로컬 터널을 실행한다.

```sh
uv sync --locked
P5_LIVE=1 FASTMCP_CHECK_FOR_UPDATES=off .venv/bin/python -m pytest -q \
  tests/test_dev_hmr.py tests/test_utility_cli.py tests/integration/test_development_cli.py
```

## 저장과 권한의 경계

- 편집 내용을 실행하는 주체는 로컬 개발자다. 신뢰한 체크아웃의 Python 코드가 서버 사용자 권한으로 실행된다. 스키마 검사로 Python을 격리할 수 없다. import 시 파일 접근, 외부 작업, 출력, 스레드나 연결을 시작하는 코드는 사용하지 않는다. 외부에서 쓸 수 있는 체크아웃에 연결하지 않는다.
- 공개 MCP 도구나 소스 경로를 추가하는 요청은 없다. 변경 감지는 다음 유효한 공개 핸들러 진입 시 일어난다. 별도 watcher는 없다. 연속 저장 중 한 번도 요청을 받지 않은 중간 버전은 건너뛸 수 있다.
- 대상은 단일 캘린더 모듈의 고정 `TOOL`과 선택적인 `EXTRA_TOOLS` 튜플이다. 기본 TID와 alias는 유지한다. 추가 TID는 `calendar.dev.[a-z][a-z0-9_]*`를 만족하고 alias가 없어야 한다. 동기식 무상태 읽기만 지원한다. 외부 자원, 의존성, 네이티브 모듈, 공개 도구 정의를 바꾸면 재시작한다.
- HMR과 파일·Git·심볼 작업 루트 또는 사용자 지정 provider를 함께 설정하면 서버가 기동을 거절한다. 일반 서버의 명시적 작업 루트 설정은 기존대로 사용할 수 있다. 실행 권한은 `exec_tool`과 alias도 동일한 활성 목록을 따른다. HMR 개발 명령에서 `UTILITY_MCP_ENABLED_FILE`을 지정할 때는 절대 경로를 권장한다.
- 후보가 잘못되면 직전 정상 카탈로그를 사용한다. 이때도 권한 파일을 매번 읽는다. 목록에서 철회된 도구는 `unknown_tool`, 손상된 파일은 `registry_unavailable`, 허용된 읽기 도구를 쓰기 경로로 호출하면 `access_denied`다. 빈 목록은 전체 비활성이다. 처음 시작할 때부터 소스가 잘못되면 보존할 정상 세대가 없어 시작에 실패한다.

## 현재 실행 버전과 기록 확인

HMR 응답의 `_meta["utility-mcp/catalog"]`에는 `session_id`, `generation`, `content_sha256`, `status`가 있다. 해시는 실제로 응답한 캘린더 소스 기준이다. 공개 도구 목록과 `structuredContent` 계약은 유지한다.

| 상태 | 처리 |
|---|---|
| `active` | 유효한 현재 소스로 실행했다. |
| `rejected` | 후보 검증에 실패해 직전 정상 버전으로 실행했다. 소스를 수정해 다시 저장한다. |
| `unavailable` | 소스가 사라졌거나 읽을 수 없다. 경로를 복구한다. |
| `deferred` | 검증 도중 다른 내용이 저장됐거나 계측 이름 등록이 지연됐다. 다음 요청에서 다시 검사한다. |

다른 터미널에서 `./utility dev`를 실행하면 로컬 Observer를 연다. 기본 UI는 http://127.0.0.1:5174 이며 API는 8001 포트다. 개발 DB는 `.runtime/development/measurement.sqlite3`에 유지된다. CLI 없이 실행하려면 `UTILITY_MCP_INSTANCE_MODE=development`, `UTILITY_MCP_HMR=1`과 쓰기 가능한 `development` 디렉터리 바로 아래의 절대 `UTILITY_MCP_MEASUREMENT_FILE` 경로를 명시한다.

개발 HMR은 진입 시점의 세대와 완료된 결과를 [v3 계측](measurement.md)의 한 트랜잭션에 기록한다. 별도 세션의 세대 번호는 중복될 수 있다. 저장 실패가 실행 성공 여부를 바꾸지 않으며, 완료 호출 수와 기록 수가 항상 일치한다고 가정하지 않는다.

```sql
SELECT c.session_id, c.call_id, g.generation, g.content_sha256,
       c.tool, c.tid, r.outcome
FROM calls c JOIN catalog_calls g USING (call_id)
LEFT JOIN responses r USING (call_id)
ORDER BY c.rowid DESC LIMIT 20;
```

[통합 결정과 검증 근거](https://github.com/ooMia/utility-mcp/issues/22) · [격리 배포 후보](../../deploy/README.md#격리-배포-후보)
