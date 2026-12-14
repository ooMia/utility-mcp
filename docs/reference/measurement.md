# v3 호출 기록

기본 stdio 서버와 개발 터널은 SQLite `PRAGMA user_version = 3`을 사용한다. `tools/list`는 프로토콜 탐색이다. 실제 호출 기록은 `list_tools`, `exec_tool`, `exec_read_tool`, `exec_write_tool`이 입력 검증을 마치고 처리에 들어갈 때 시작한다.

## 저장 경계

- `MeasurementMiddleware`가 처리기 진입과 FastMCP 결과 반환 사이의 시간을 측정한다. `started_at`은 UTC 마이크로초, `duration_ns`는 단조 시계로 측정한 나노초다. 입력 검증 전 대기와 터널 전송, SQLite 커밋은 이 시간에 포함되지 않는다.
- 호출이 끝나면 `observations`에 UUIDv7, 서버 인스턴스, 공개 도구명, 전달받은 `tid`, 시간, 직렬화 크기, 오류 코드를 기록한다. 실패나 중단은 가능한 경우 오류로 남긴다. 응답이 오기 전 프로세스가 종료되면 해당 호출의 기록이 없을 수 있다.
- `call_context`의 세션, `run_id`, 진입 시점의 대상 식별 여부, 개발 HMR의 세대와 소스 해시는 해당 관측 행과 같은 트랜잭션으로 저장한다. 원문은 수집하지 않는다. 새 기록의 `request_capture_status`는 `not_allowed`다.
- `server_instances`는 기록을 시작한 서버 인스턴스를 식별한다. `stopped_at`이 없다는 정보만으로 프로세스 상태를 판정할 수 없다.

[구현](../../src/utility_mcp/observation/live.py) · [큐와 종료 동작](../../src/utility_mcp/observation/recorder.py) · [저장소](../../src/utility_mcp/observation/store.py)

## 기록 지연과 누락

서버는 DB 커밋을 기다리지 않고 응답한다. writer는 최대 64건 또는 100ms 단위로 배치를 준비한다. 시점에 따라 최근 응답이 통계에 아직 보이지 않을 수 있다. 검증할 때는 필요한 행 수가 커밋됐는지 제한 시간 안에 확인한다.

진행 중인 요청 메타데이터와 제출한 이벤트에는 각각 1,024건의 상한이 있다. 제품은 큐 잠금을 최대 5ms 기다린다. 큐가 가득 찼거나 DB 교체, 쓰기 실패, 종료 기한 초과 등으로 계측이 누락돼도 도구의 결과를 바꾸지 않는다. 진단은 표준 오류에서 `utility-mcp observation loss`로 확인한다. 정상 종료 시 writer가 남은 이벤트를 처리하는 기한은 2초다.

## 이전과 호환성

- [운영 경로와 조회](observation-usage.md)에서 DB 파일을 확인한다. 전환 전 기존 writer를 모두 정상 종료하고 백업한다.
- 지정된 파일이 지원하는 v1·v2라면 첫 등록에서 쓰기 잠금을 잡고 DB 옆의 비공개 디렉터리 `<파일명>.v<버전>-<임의값>/`에 `archive.sqlite`, `converted.sqlite`, `conversion.json`과 ID 매핑을 만든다. [오프라인 변환과 독립 검증](observation-migration.md)이 끝나야 같은 경로의 DB에 v3를 반영한다. 원본과 변환본, WAL을 저장할 여유 공간을 확보한다.
- 기존 이름·별칭과 요청·응답 표를 보존한다. 구버전의 완료 행을 v3에 한 번만 가져오며, 읽기용 `calls`와 `responses` 뷰는 원래 ID와 미완료 요청까지 보여준다. `measurement.read.calls`와 `measurement.query_calls`를 계속 사용할 수 있다. 개발 환경의 `catalog_calls`는 호출 시점의 세대를 제공한다.
- 버전이 없는 기존 표, 지원하지 않는 레이아웃, 잘못된 완료 호출 ID·시각, 무결성 오류가 있으면 시작을 중단한다. 변환·등록 트랜잭션이 실패하면 이전 버전이 유지된다. 실패 때 만들어진 비공개 백업은 조사에 사용할 수 있다.
- 롤백은 모든 writer를 종료하고 현재 DB와 WAL·SHM을 한 묶음으로 보존한 뒤 `archive.sqlite`의 복사본과 이전 실행 파일을 별도 경로에서 함께 복구한다. 전환 이후 기록은 v3 DB에만 남으므로 두 파일을 덮어쓰지 않는다.

기존 Python 코드를 위해 명시적으로 주입하는 `Measurement`의 v2 인터페이스와 독립 오프라인 변환 CLI도 유지한다. 새 서버의 저장 형식은 [실제 터널 검사](../../tests/integration/test_development_cli.py)와 [이전 회귀 검사](../../tests/integration/test_live_log.py)에서 확인한다.
