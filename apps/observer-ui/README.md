# NodePulse · Observer UI

Observer UI는 [모두의 AI 실험실 바이브 코딩 서비스](https://aitestbed.kr)를 활용하여 최초 생성되었습니다.

Ubuntu/WSL에서 등록한 로컬 대상의 상태를 확인하는 Utility MCP의 공식 로컬 관측 앱입니다. 첫 화면에서 검사 결과, 판정 근거, 최근 검사와 마지막 성공 시각, 소요 시간을 비교합니다. 상단 경고가 있으면 관측기의 저장 및 수집 상태부터 확인하세요. 아무것도 등록하지 않으면 미설정으로 시작합니다.

## 실행

저장소 루트에서 시작합니다. Node.js 24, npm, Bash, uv가 필요합니다. 백엔드는 잠금 파일과 Python 3.15를 사용합니다.

```sh
cd apps/observer-ui
npm ci
npm start
```

[대시보드](http://localhost:5173)를 엽니다. Vite가 루프백의 FastAPI(8000)로 API를 전달합니다. Ctrl+C로 종료합니다. 단독 실행은 `npm run dev`, `npm run api`를 사용합니다. 외부 공개나 서비스 제어 기능은 제공하지 않습니다.

## 로컬 계측 빠른 시작

첫 설치 시 저장소 루트의 제품 CLI를 준비합니다. 앱 디렉터리에서 다음 명령으로 실행 환경과 계측 DB 두 대상만 명시적으로 선택할 수 있습니다.

```sh
(cd ../.. && uv sync --locked)
npm run start:local
```

이 명령은 config.toml의 등록 목록을 사용하지 않습니다. 검사와 통계는 같은 파일을 사용합니다. NODEPULSE_MEASUREMENT_DB는 지정한 파일을 그대로 사용합니다. 생략하면 제품과 같이 UTILITY_MCP_MEASUREMENT_FILE의 부모 아래 production/에 같은 파일명을 사용합니다(이미 production/이면 유지). 기본 경로는 XDG_STATE_HOME 아래의 utility-mcp/production/measurement.sqlite3이며 기본 상태 디렉터리는 ~/.local/state입니다. 명시한 DB 변수가 비어 있으면 실행을 거부합니다. 파일이 없으면 검사 실패를 표시하고 원본을 만들지 않습니다. DB 경로를 바꾸는 경우 새 NODEPULSE_DB_PATH를 지정하세요.

## 대상 등록

앱 디렉터리의 개인 `config.toml`에 필요한 항목만 추가한 뒤 재시작하세요. 기존 정책은 유지합니다. 별도 파일은 `NODEPULSE_CONFIG`로 지정합니다. 예시의 루프백 포트, 경로와 검사 종류는 실제 서비스에 맞추세요.

```toml
[[targets]]
id = "wsl"
kind = "local"
name = "백엔드 환경"

[[targets]]
id = "utility"
kind = "mcp"
name = "Utility MCP"
url = "http://127.0.0.1:8100/ready"
check = "readiness"

[[targets]]
id = "tunnel"
kind = "tunnel"
name = "터널"
url = "http://127.0.0.1:8200/health"
check = "health"

[[targets]]
id = "measurement"
kind = "sqlite"
name = "Utility 관측 DB"
path = "/absolute/path/to/measurement.db"
```

ID에는 영문, 숫자, 밑줄, 하이픈을 1~64자 사용합니다. ID가 중복되거나 기존 ID의 종류·주소·검사 방식이 바뀌면 시작을 거부합니다. 같은 경로에 다른 서비스나 DB를 배치할 때도 새 ID를 사용하세요. HTTP(S)는 localhost, 127.0.0.1, [::1]만 허용합니다. 인증 정보, 쿼리 및 프래그먼트는 넣지 마세요. 리디렉션은 따르지 않습니다.

| 표시 | 근거 |
|---|---|
| 정상 | readiness 2xx, SQLite 제한 조회 성공 또는 로컬 리소스 수집 완료 |
| 응답 확인 | health 2xx. 준비 여부는 미확인 |
| 검사 실패 | 연결 거부, 준비 실패, 파일 누락 또는 스키마 불일치 등 |
| 미확인 | 검사 전, 권한 부족, 시간 초과, 일부 리소스 누락 등 |
| 관측 지연 | 검사 후 주기의 3배 초과 또는 시계 역전. 이전 결과를 별도 표시 |

호출이 0건이어도 가용성 판정은 유지됩니다. 리소스 임계값과 가용성 판정은 별개입니다. 로컬 대상 상세에서 CPU·메모리·디스크, 프로세스와 로그를 확인합니다. 모든 대상에서 상태 전환 이력을 열 수 있습니다.

**MCP 호출 분석**을 열 때만 제품 CLI를 호출합니다. 저장소 루트에서 제품 환경을 `uv sync --locked`로 준비하고 앱 실행 전에 `NODEPULSE_MEASUREMENT_DB`를 원본 절대 경로로 설정합니다. 통계 설정은 SQLite 검사 등록과 독립적입니다. CLI 경로 변경은 `NODEPULSE_USAGE_EXECUTABLE`, 명시적 과거 아카이브는 `NODEPULSE_LEGACY_ARCHIVE`를 사용합니다.

## 보존 및 복구

기본 DB는 `data/observer.db`입니다. 다른 새 파일은 `NODEPULSE_DB_PATH`로 지정합니다. 기존 `data/app.db`와 출처 불명 행은 이전하지 않습니다. 시작이 실패하면 프로세스를 종료하고 새 DB와 해당 WAL·SHM을 한 묶음으로 분리한 뒤 이전 설정과 이전 버전으로 복귀하세요. 경로 충돌이 발생하면 원본은 그대로 두고 Observer 경로를 바꾸세요. 저장에 실패하면 디스크 공간과 디렉터리 권한을 확인한 뒤 다음 수집의 저장 시각을 확인하세요.

## 검증 및 측정

```sh
npm test && npm run typecheck && npm run build
uv run --project backend --locked python -m scripts.benchmark
```

2026-12-12 WSL에서 같은 임시 HTTP 서버를 대상으로 네 프로세스를 동시에 600초씩 실행했습니다. 301초부터 420초 전까지 HTTP 503을 반환했습니다. 각 프로세스는 별도 DB와 열린 조회 연결을 유지했습니다. 아래 수치는 종료 직전의 파일 증가량과 수집 프로세스 CPU 시간입니다.

| 주기 | CPU 초 | DB 증가 B | WAL 증가 B | 검사 수 | 감지 초 |
|---|---:|---:|---:|---:|---:|
| 중지 | 0.001 | 0 | 0 | 0 | — |
| 5초 | 0.629 | 0 | 3,011,752 | 120 | 3.53 |
| 15초 | 0.219 | 0 | 1,021,792 | 40 | 13.53 |
| 30초 | 0.111 | 0 | 527,392 | 20 | 28.53 |

30초 주기가 실행 조건 중 부하가 가장 낮았습니다. 검사 제한 2초와 스케줄 지연까지 고려하면 30초 이내 감지를 보장하기 어려워 15초를 잠정 유지합니다. 단일 장애의 감지 시각은 정수 초 기록으로 1초 미만 오차가 있습니다. 실제 서비스와 장기 부하에 대한 보장은 없습니다.

[백엔드 API와 운영 경계](backend/README.md) · [인수 기록](../../docs/history/observer-ui/validation.md)
