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
`TUNNEL_BINARY`는 Linux tunnel-client 실행 파일이다. 기본값은 Vite+와 Linuxbrew
설치 경로다. 컨테이너 이미지는 로컬에서만 사용한다.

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
