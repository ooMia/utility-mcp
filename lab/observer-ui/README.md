# NodePulse

로컬 실행 환경의 실측값과 외부 환경의 모의 관측값을 구분하는 읽기 전용 시스템 관측 대시보드입니다.

## 화면

- **전체 현황**: 상태 요약 카드를 누르면 장비 목록이 필터링됩니다. 장비명 검색, 환경·상태 필터와 환경별 탐색을 지원합니다. 그래프의 범례는 개별 시계열을 켜고 끕니다.
- **장비 상세**: 장비명을 선택하면 별도 상세 탭이 열립니다. 리소스 카드는 해당 차트와 판정 근거를 선택합니다. 프로세스, 로그, 장애·복구 이력을 전환할 수 있습니다.
- **리소스 분석**: 장비별 CPU·메모리·디스크 사용률을 비교하고 개별 지표를 분석합니다. 기간별 차트에서는 임계값과 상태 전환 시점의 실제 판정값을 확인할 수 있습니다.
- **이벤트 이력**: 상태 전환을 검색하거나 장비·상태별로 필터링할 수 있으며, 기록을 펼치면 관측값, 임계값, 발생·복구 시각이 나타납니다.

## 데이터

FastAPI 수집기가 5초마다 실행되며 SQLite 데이터베이스에 관측값·상태 전환·프로세스·로그 스냅샷·성능 기록을 저장합니다. `Local-Server`는 브라우저가 아닌 **백엔드 실행 환경**을 관측합니다. 외부 환경 5대는 로컬 시뮬레이션이며, 처음 시작할 때만 약 24시간의 모의 기록을 준비합니다. 관측하지 않은 로컬 과거를 생성하지 않습니다.

- 비정상: CPU 사용률 85% 초과, 메모리 또는 디스크 사용률 90% 초과
- 관측 지연: 마지막 성공 이후 15초 초과, 또는 아직 성공 관측 없음
- 지연된 리소스는 마지막 성공값을 유지합니다. 지표 미제공과 0은 구분합니다.
- 시계열 평균에는 해당 구간에서 성공한 장비의 관측값만 포함합니다.
- 호출 통계는 제공 대상으로 지정한 모의 환경에만 표시합니다.

## 실행과 확인

Ubuntu/WSL에서 Node.js, npm, Bash, uv를 설치한 뒤 레포 루트에서 실행합니다. 백엔드는 `backend/.python-version`의 Python 3.15와 잠금 파일을 사용합니다.

```sh
npm ci
npm start
```

[http://localhost:5173](http://localhost:5173)에서 대시보드를 엽니다. `npm start`는 백엔드 의존성을 동기화하고 Vite(5173)와 FastAPI(8000)를 함께 실행합니다. Ctrl+C로 두 서버를 종료합니다. 개별 실행은 `npm run dev`와 `npm run api`를 사용합니다.

- `npm run build`로 프론트엔드를 빌드합니다.
- `npm run typecheck`로 TypeScript 타입을 검사합니다.
- `npm test`는 별도 임시 데이터베이스로 임계값, 수집 지연, 복구, 이력 보존을 검사합니다.

관측 DB의 기본 경로는 레포의 `data/app.db`입니다. 다른 경로를 사용하려면 `NODEPULSE_DB_PATH`를 지정합니다. 기존 배포에서 `/workspace/data/app.db`를 사용했다면 환경 변수로 해당 경로를 지정할 수 있습니다.

## MCP 연결

두 MCP 레포를 같은 WSL 환경에 준비하고 각각에서 `uv sync --locked`를 실행합니다. Observer UI 루트에서 로컬 정책을 준비합니다.

```sh
cp -n config.example.toml config.toml
```

기존 정책이 있으면 `config.example.toml`의 작업과 해당 권한을 병합합니다. 서명 커밋을 사용하는 환경은 서명 방식에 맞춰 `gpg` 또는 `ssh-keygen`도 허용합니다. LOCAL-DEV-MCP 정책에 등록한 `observer_build`, `observer_typecheck`, `observer_tests` 작업은 `list_project_tasks`에서 확인합니다. `start_project_task`로 실행하며 전체 백엔드 테스트에는 `all_tests=true`를 전달합니다.

Codex CLI에서는 Observer UI 루트에서 아래 명령으로 두 stdio 서버를 등록할 수 있습니다. MCP 등록 이름과 레포 경로는 로컬 환경에 맞게 지정합니다.

```sh
OBSERVER_ROOT="$PWD"
LOCAL_DEV_MCP_ROOT="$HOME/Github/local-dev-mcp"
UTILITY_MCP_ROOT="$HOME/Github/mcp/utility-mcp"

codex mcp add observer-local-dev -- \
  uv --directory "$LOCAL_DEV_MCP_ROOT" run --locked local-dev-mcp \
  --workspace "$OBSERVER_ROOT" run
codex mcp add observer-utility \
  --env UTILITY_MCP_SYMBOL_ROOT="$OBSERVER_ROOT" \
  --env UTILITY_MCP_GIT_ROOT="$OBSERVER_ROOT" -- \
  uv --directory "$UTILITY_MCP_ROOT" run --locked utility-mcp
```

다른 stdio 클라이언트에는 각 명령의 `--` 뒤 실행 파일과 인자를 등록하고, Utility MCP의 환경 변수도 함께 전달합니다. Utility MCP에서는 `list_tools`로 활성 도구를 조회합니다. Secure MCP Tunnel이 설정된 환경에서 LOCAL-DEV-MCP를 연결하려면 터미널에서 아래 명령을 실행합니다.

```sh
uv --directory "$LOCAL_DEV_MCP_ROOT" run --locked local-dev-mcp --workspace "$OBSERVER_ROOT" connect
```

관측 규칙과 HTTP 조회 인터페이스는 [백엔드 문서](backend/README.md)에 있습니다.
