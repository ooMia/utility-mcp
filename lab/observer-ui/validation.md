# 2026-12-12 Observer UI 검증 기록

시작 HEAD는 `b558ca58ec37f51fc8942523f791ef05fb577807`입니다. `git status --short --untracked-files=all -- lab/observer-ui`에서 미추적 58개를 확인했습니다. 개인 설정 1개와 graft 세션 5개를 제외한 52개를 `4f5f1c1`에 보존했습니다. 제외 규칙을 먼저 추가했습니다. 원본 DB와 개인 세션은 이전하지 않았습니다.

| 단계 | 실패 또는 기존 한계 | 검증 결과 |
|---|---|---|
| 기준선 | npm ci에서 React 플러그인 4와 Vite 8의 peer 충돌 | 기존 설치에서 테스트 2개·타입·빌드 통과. 플러그인 6으로 잠금 갱신 후 npm ci 성공 |
| 등록부 | targets 모듈 부재, 기존 테스트는 6대를 가정 | 임시 DB 두 번 초기화, 빈 이력, 중복 ID 거부, 미등록 404 |
| 가용성 | availability 모듈 부재 | 실제 루프백 200→503→200, health와 readiness 구분, 연결 거부, SQLite 누락·스키마·정상 조회 |
| 수집 | 독립 실행 루프 부재, 조회 시 이전 CPU 판정 유지 | 지연 계산, 시계 역전, 저장 실패, 중복 실행 방지와 다른 대상 갱신, 장애·복구 2건, 보존 경계 통과 |
| 화면 | observer 필드 누락, 분석 진입 시 자동 요청 누락 | Chromium 두 탭에서 기본 usage 0회, 분석 진입 1회. 통계 503 중에도 첫 탭 정상 갱신. 검사 3회에 장애·복구 2건 |
| 격리 | 원본과의 경로 충돌 미거부 | 임시 WAL writer 진행, 읽기 연결 쓰기 실패, 스키마 유지, 하드링크·보조 파일 충돌 거부 |
| 최종 검토 | 만료 600행 중 344행 잔류, 6.2초 상세 응답이 5초마다 무효화 | 작은 트랜잭션 반복 후 0행, 진행 중 요청 건너뛰기 후 상세 로딩 완료 |

구현은 `13d3fdf`에서 backend, src, tests, scripts, npm 의존성과 Vite 설정을 변경했습니다. 최종 수정은 monitoring_store, DeviceDetail, test_collection 및 문서에 있습니다. 변경 내용은 Lab에서 `git diff 4f5f1c1 HEAD -- .`로 확인합니다.

- `npm test && npm run typecheck && npm run build && git diff --check` 성공. 테스트 12개, skip 0개. Vite JS 청크 약 574 kB 경고가 남습니다. 루프백 소켓이 허용된 환경에서 실행했습니다.
- 독립 임시 환경에서 `uv sync --project backend --locked --offline` 성공. 기존 requirements.txt 참조가 없어 삭제했습니다.
- 임시 제품 ObservationStore v3에 서버 시작을 등록하고 read_usage로 빈 통계를 확인했습니다. 실제 호출 이력과 과거 아카이브는 읽지 않았습니다.
- [측정표와 명령](../../apps/observer-ui/README.md#검증-및-측정)은 단일 루프백 대상의 10분 비교입니다. 최종 검토에서 만료분이 쌓인 경우의 정리 방식을 수정했습니다. 측정 중에는 만료분이 없었습니다.

## 브라우저 재현

1. 임시 경로의 구성 파일, Observer DB와 존재하지 않는 통계 DB를 각각 NODEPULSE_CONFIG, NODEPULSE_DB_PATH, NODEPULSE_MEASUREMENT_DB로 지정합니다. 요청 수를 기록하는 격리된 루프백 readiness 서버를 등록하고 npm start를 실행합니다.
2. 두 탭에서 전체 현황을 열고 요청 수를 확인합니다. 분석 탭 한 개를 열어 통계 실패를 확인합니다. readiness를 503으로 전환하고 첫 탭에 실패가 표시된 뒤 200으로 복구합니다. /api/events에서 해당 ID의 전환을 확인합니다.
3. 격리된 테스트 백엔드만 일시 정지해 첫 탭의 연결 경고를 확인하고 재개합니다. 별도 실행에서 상세 요청 응답을 6.2초 지연시켜 8초 이내에 상세 로딩이 끝나는지 확인합니다.

실제 장비 절전 복귀, 운영 계정별 WAL 권한 차이, 장시간 열린 탭의 실사용과 외부 터널은 검증하지 않았습니다. 제품 실행 경로는 변경하지 않았습니다.

테스트는 단계별로 추가했고 등록부·수집·조회가 같은 모델을 공유해 구현 커밋을 묶었습니다. 각 단계의 독립 커밋은 없습니다.
