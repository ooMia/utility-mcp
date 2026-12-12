# Observer API

`apps/observer-ui`에서 `npm run api`로 실행합니다. 설정과 측정표, 복구 절차는 [실행 문서](../README.md)에 있습니다.

```toml
[[targets]]
id = "host"
kind = "local"
name = "WSL"
```

한 DB 경로에서 하나의 수집기만 실행합니다. 로컬 리소스는 60초, HTTP와 SQLite는 15초 주기입니다. 각 대상의 대기열은 만들지 않습니다. 2초 초과 시 미확인으로 기록하고 실행 중인 작업이 끝나야 같은 검사를 다시 시작합니다. 시간은 UTC Unix 초이며 화면은 브라우저 현지 시각입니다. 절전이나 시계 변경으로 판정 시각이 미래이면 지연으로 표시합니다.

| GET | 결과 |
|---|---|
| /api/health | configured, last_completed, last_saved, storage_error, stale, ok. 저장 실패 중에도 메모리에서 응답 |
| /api/overview | 등록 대상, 관측기 상태, 최근 이벤트와 리소스 이력 |
| /api/history | minutes 1~10080, 선택적 device. 최대 180개 구간의 리소스 평균 |
| /api/events | 상태 전환 최신순. 선택적 device, limit 1~200, offset |
| /api/devices/{device_id} | 판정, 리소스 이력, 최근 스냅샷, 전환 이력. 미등록 ID는 404 |
| /api/mcp/usage | 명시적으로 설정한 제품 통계. 미설정 시 disabled, 조회 실패 시 503 |

SQLite 검사는 mode=ro로 v1·v2의 calls 및 responses, v3의 observations 및 request_payloads에서 필수 열을 검증하고 각 테이블에서 최대 한 행의 존재를 확인합니다. WAL 환경의 디렉터리 또는 보조 파일 접근 제한은 미확인으로 처리할 수 있습니다. 접근 제한을 회피하기 위해 immutable을 강제하지 않습니다. 제품 live_usage.read_live가 읽기 전용 스냅샷과 집계를 담당합니다. Observer의 summarize는 필드 선택과 표시 순서 및 개수 제한만 수행합니다.

자체 DB의 표본·스냅샷은 7일, 이벤트는 30일 보존하며 매분 만료분을 확인해 한 트랜잭션에서 테이블별 최대 256행씩 정리합니다. 최신 판정과 등록 ID는 별도로 유지합니다. 만료분이 남으면 쓰기 잠금을 풀고 10ms 후 다음 묶음을 처리합니다. 원본은 정리 대상에서 제외합니다. 복구 시 수집기를 종료하고 이전 버전과 설정을 함께 복원하세요.
