# Docker Compose 운영

WSL Linux x86-64, UID 1000, Docker Desktop Compose 환경에서 실행한다. 기본 프로젝트는
`utility-production`이다. 전용 배포 checkout과 도구가 편집할 개발 checkout을 분리한다.
기본 작업 대상은 배포 폴더 옆의 `../utility-mcp`이며 다른 위치는
`UTILITY_WORKSPACE`에 대상 Git 루트의 절대 경로를 지정한다.
대상은 MCP에 쓰기 가능하게 마운트되므로 전용 키와 백업은 그 밖에 둔다.

## 준비와 실행

기존 tunnel-client 프로필의 API 키는 `~/.config/utility-mcp/runtime.key` 파일을
참조해야 한다. 최초 1회 아래 명령으로 컨테이너 전용 프로필을 만든다.
기존 프로필은 수정하지 않는다. 원본에 추가 명령이 있으면 변환 전에 내용을 확인한다.

```sh
python3 deploy/profile.py
bash deploy/build.sh
docker compose config -q
```

빌드는 로컬 uv의 CPython 3.15t 제품 환경, Observer의 CPython 3.15 환경,
Node 24와 npm, ast-grep CLI, Trail 및 tunnel-client 실행 파일을 사용한다.
`NODE_DIR`는 bin/node와 lib/node_modules/@trailhq/trail-code가 있는 디렉터리,
`TUNNEL_BINARY`는 Linux tunnel-client 실행 파일이다. 지정하지 않으면 PATH, Node 설치 경로, npm 전역 모듈과 Homebrew의 실제 바이너리를 찾는다. 컨테이너 이미지는 로컬에서만 사용한다.

이전 UI와 터널을 정상 종료하고 [계측 백업](../docs/reference/observation-migration.md)과
Observer DB 백업을 확인한다. 같은 터널을 두 번 시작하지 않는다.

```sh
docker compose up -d --wait --wait-timeout 120
docker compose ps
docker compose exec -T mcp tunnel-client health --port 35983 --require-control-plane-poll
curl -fsS http://127.0.0.1:8000/api/health
```

- `mcp`에서 터널이 stdio 서버를 실행한다. 호스트 개발 폴더는 컨테이너의 `/workspace`다.
- `measurement` 볼륨은 운영 호출 DB를 보존한다. `wal`은 네트워크 없이 SQLite 읽기 연결만 유지한다. 마지막 연결이 종료되면 WAL 보조 파일이 사라져 읽기 전용 마운트에서 조회가 실패할 수 있다.
- `observer`는 측정 볼륨을 읽기 전용으로 마운트하고 자기 기록은 별도 `observer` 볼륨에 쓴다. 대시보드는 http://localhost:5173 에서 연다. 로컬 리소스는 컨테이너에서 보이는 값이다.
- 기존 WSL DB는 마운트하거나 합산하지 않는다. 수동 확인은 별도 프로젝트와 임시 볼륨을 사용하고 운영 터널은 연결하지 않는다.
- 운영 통계는 `docker compose exec -T mcp utility-mcp-usage --format json`으로 확인한다. 별도 테스트 호출 없이 커밋된 기록을 읽는다.

중단은 `docker compose stop`, 재기동은 `docker compose start`를 사용한다.
볼륨 삭제 옵션을 사용하지 않는다. 이전 방식으로 복귀할 때는 Compose를 먼저 멈추고
원래 개발 폴더에서 기존 프로필과 로컬 UI를 재시작한다. 두 기간의 기록은 별도 보존한다.

## 격리 배포 후보

위 기존 경로와 별개로 [개발 CLI](../docs/reference/development-hmr.md)와 함께 `deploy/compose.isolated.yaml`을 제공한다. 운영 전환은 별도 승인 대상이다. 개인 TOML과 `init`은 선택 사항이다. 로컬 개발에는 운영 키가 필요 없다.

### 운영 접속 없이 이미지 확인

빌드 스크립트는 의존성과 UI 산출물을 준비한다. 아래 명령은 깨끗한 커밋의 임시 복사본에서만 실행한다. Git SHA로 태그하며 기존 `utility-mcp:production` 태그를 건드리지 않는다.

```sh
set -e
rev="$(git rev-parse HEAD)"
build="$(mktemp -d)"
git archive "$rev" | tar -x -C "$build"
(cd "$build" && UTILITY_IMAGE_REVISION="$rev" bash deploy/build.sh)
bash "$build/deploy/smoke-isolated.sh" "$rev"
```

스모크는 네트워크를 끈 컨테이너 한 개에서 임시 파일시스템만 사용한다. 첫 Git 인덱스 생성, 재진입 시 스테이징 보존, 운영 모드의 HMR 거절, 실제 Go dev proxy를 통한 도구 탐색과 읽기, SQLite 정합성, Observer의 상태 및 화면 응답을 확인한다. 운영 키·DB·볼륨을 넣지 않는다.

### 승인 후 사용할 경로

1. Docker와 Compose, Git, [빌드 도구](#준비와-실행)를 준비한다. `./utility doctor`로 호스트 상태를 점검할 수 있다.
2. 기존 `config/production.toml`의 유효한 터널 ID가 우선한다. ID를 설정하지 않았다면 `CONTROL_PLANE_TUNNEL_ID`를 사용하고, 없으면 `~/.config/utility-mcp/compose-profile.yaml`과 `~/.config/tunnel-client/utility-mcp.yaml`에서 기본 API 주소와 일치하는 단일 ID를 찾는다. 두 파일의 ID가 다르면 직접 선택할 때까지 멈춘다.
3. 기존 키 파일 `~/.config/utility-mcp/runtime.key`를 재사용한다. 처음 연결할 때는 발급받은 키를 체크아웃 외부에 보관한다. 개인 설정이 없는 경우 `UTILITY_MCP_TUNNEL_KEY_FILE`에 해당 절대 경로를 지정할 수 있다. 키나 ID를 저장소에 복사할 필요가 없다.
4. `./utility config check prod`는 연결하거나 배포하지 않고 로컬 설정만 확인한다. 배포 승인 후 `./utility prod`를 실행한다.

- `./utility prod`는 고정된 origin의 main을 가져와 그 커밋의 아카이브에서 빌드한다. 해당 브랜치에 격리 배포 파일이 아직 없으면 거절한다. 테스트 목적으로 이 명령을 실행하지 않는다.
- 프로젝트 이름은 `utility-isolated`다. `workspace`, `measurement`, `observer` 볼륨은 기존 프로젝트와 분리한다. 기존 볼륨과 개발 체크아웃의 데이터를 자동 복사하지 않는다. 기존 운영 컨테이너가 실행 중이면 새 배포를 거절한다. 별도 호스트나 다른 이름으로 실행한 터널까지 자동 탐지하지는 않는다.
- 시작 시 비어 있는 `/workspace`에만 저장소와 빈 인덱스를 만든다. 기존 인덱스가 손상되거나 없다면 수동 복구가 필요하다. 서버 모듈은 이미지에 패키징하고 격리된 Python 경로에서 실행한다.
- 정상 기동 확인 후에만 `.runtime/active`를 변경한다. 실패하면 앞선 릴리스를 재기동하며, 첫 실패에서는 새 프로젝트를 볼륨 삭제 없이 내린다. 코드 복귀가 DB와 작업 파일의 시점을 되돌려 주지는 않는다.
- `./utility status`, `./utility logs`, `./utility stop`, `./utility backup`, `./utility restart`는 활성화된 격리 릴리스를 대상으로 한다. 백업은 중지 상태에서 세 볼륨을 각각 tar로 읽는다. 이전 릴리스 디렉터리, 이미지와 별도 백업을 보존한다.

실제 교체 실패와 볼륨 복원 실험은 [#20](https://github.com/ooMia/utility-mcp/issues/20)에서 추적한다. 기존 운영 Compose는 이 명령의 복구 대상에 포함되지 않는다.
