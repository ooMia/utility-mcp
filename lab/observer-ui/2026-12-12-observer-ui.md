# Observer UI 통합 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 운영자가 첫 화면에서 어떤 대상에 문제가 있는지, 근거가 무엇인지, 관측 자체를 신뢰할 수 있는지 판단할 수 있게 한다.

**Architecture:** 독립 Lab의 FastAPI가 명시적으로 등록된 로컬 환경·MCP·Tunnel·SQLite를 확인하고 자체 DB에 결과를 기록한다. React는 저장된 상태와 이력을 읽는다. 상세 통계만 기존 MCP 집계 경로를 요청 시 호출한다.

**Tech Stack:** Python, uv, unittest, FastAPI, SQLite, React 18, TypeScript, Vite, npm.

**Spec:** 2026-12-12 「Observer UI 통합 정책」 합의 요약을 아래에 수록했다. 경로는 Utility MCP의 lab/observer-ui 기준이다.

## Global Constraints

- P0는 가용성·판정 근거·변경 이력·관측기 자체 상태다. 명시적으로 등록한 대상의 기존 health/readiness를 우선한다.
- Q7 P3에 따라 Measurement DB는 직접 읽기 전용으로 접근한다. 제품이 원본과 집계를 소유하고 Observer는 자체 기록만 관리한다.
- 운영 모의 데이터와 자동 시드를 없앤다. 단위 테스트는 mock을 허용하고 통합 테스트는 별도 환경의 실제 DB와 서비스를 사용한다.
- 신규 Observer DB로 시작한다. 출처를 입증한 실측만 선택 이전한다. 기존 DB 삭제나 덮어쓰기를 자동화하지 않는다.
- Q11은 저부하 차등 수집과 제한 보존을 요구한다. 아래 수치와 상태명은 검증할 제안이다.
- 로컬 전용으로 유지한다. 자동 복구, 서비스 제어, 외부 공개, 인증 신설, 제품 실행 경로 변경은 제외한다.

## Review Focus

절전 복귀 후 시계 차이, 중복 백엔드의 이중 수집, 등록 ID 재사용으로 인한 이력 혼합, WAL 파일 권한 차이, 장기간 열린 탭의 이전 응답 역전을 별도로 검토한다.

## 기준선과 실행 규칙

WSL에서 확인한 README는 5초 수집·15초 지연·모의 장비 5대를 설명한다. backend/main.py의 require_device는 모의 목록에 의존한다. /api/health, /api/overview, /api/history, /api/events, /api/devices/{device_id}, /api/mcp/usage와 src/analytics/McpAnalytics.tsx는 기존 자산이다. README 수치는 실측 성능 근거로 사용하지 않는다.

- [x] WSL 저장소에서 git status --short --untracked-files=all -- lab/observer-ui 및 git rev-parse HEAD를 기록한다. 미추적 소스도 작업본에 포함하고 기존 변경과 분리한다.
- [x] cd lab/observer-ui 후 npm ci를 실행한다. 테스트가 임시 경로만 쓰는지 확인한 후 npm test, npm run typecheck, npm run build의 기존 실패를 기록한다.
- [ ] 각 단계에서 아래 테스트를 먼저 추가하고 npm test로 의도한 실패를 확인한다. 최소 구현 후 같은 명령을 다시 실행한다. UI 단계에는 타입 검사·빌드·브라우저 확인을 추가한다. 단계별 diff와 결과를 남기고 커밋 권한이 있으면 해당 파일만 커밋한다.

## 1. 등록 대상과 운영 데이터 분리

- [x] 신규 tests/test_targets.py에 빈 목록, 중복 ID, 미등록 상세 요청, 첫 기동 시 모의 행 0건을 검증한다. 기존 tests/test_monitoring.py의 모의 전제도 분류한다.
- [x] 신규 backend/targets.py의 load_targets(path)에서 config.toml의 targets 배열을 읽는다. id, kind, 표시명과 종류별 주소 또는 경로를 검증한다. 중복은 설정 오류로 알리고 빈 목록은 미설정으로 표시한다.
- [x] backend/main.py와 backend/monitoring_store.py에서 등록부를 공유한다. 모의 목록·시드·대체값을 제거하고 필요한 fixture만 tests로 옮긴 뒤 backend/simulated_observer.py를 제거한다.
- [x] 새 임시 DB에서 두 번 기동해 가짜 과거와 중복 등록이 없고 미등록 ID는 404인지 확인한다. 기존 DB는 변경하지 않는다.

## 2. 대상별 가용성 판정

- [x] 신규 tests/test_availability.py에서 아래 표를 입력별로 검증한다. 같은 시간에 MCP 정상과 DB 오류가 동시에 성립하는 경우를 포함한다.
- [x] 신규 backend/availability.py에 probe(target)와 classify(result, now, stale_after)를 둔다. backend/local_observer.py의 실측을 재사용한다. 결과 필드는 target_id, status, reason_code, checked_at, last_success_at, latency_ms로 통일한다. 시간은 UTC로 기록한다.

| 증거 | 화면 판정 |
|---|---|
| 등록된 readiness 성공 | 정상 |
| health만 성공 | 응답 확인, 준비 여부 미확인 |
| 명시적 준비 실패 또는 연결 거부 | 해당 검사 실패, 원인 표시 |
| 검사 미실행·관측 권한 부족 | 미확인, 사유 표시 |
| 검사 자체가 기한 내 갱신되지 않음 | 관측 지연, 이전 결과 별도 표시 |
| 최근 호출 0건 | 가용성 판정에 영향 없음 |

- [x] MCP와 Tunnel의 검사 주소를 분리한다. SQLite는 mode=ro로 열고 예상 스키마에 제한 조회를 한다. 파일 부재 시 생성하지 않는다. 원문·키·전체 경로를 오류 응답에 넣지 않는다.
- [x] 신규 tests/test_probe_integration.py에서 루프백 HTTP 서버의 200→503→200 및 실제 임시 SQLite의 정상·누락·스키마 불일치를 재현한다. 다른 대상의 상태가 유지되어야 한다.

## 3. 수집 비용과 이력 제한

- [x] 신규 tests/test_collection.py에서 제어 가능한 시계로 중복 실행 방지, 장시간 검사 중 다른 대상 갱신, 실패 반복 후 복구, 보존 경계를 검증한다.
- [x] backend/main.py의 sample_forever에서 대상별 다음 실행을 관리한다. 시작 후보는 가용성 15초, 리소스 60초, 검사 제한 2초, 지연 기준은 각 주기의 3배다. 대기 중인 동일 검사를 누적하지 않는다.
- [x] backend/monitoring_store.py에서 상태 변경만 이벤트로 남긴다. 연속 정상→실패→실패→정상은 최초 상태 이후 장애·복구 각 1건이다. 표본 7일, 이벤트 30일을 후보로 두고 자체 DB만 소량씩 정리한다.
- [x] /api/health에서 수집 루프의 마지막 완료와 저장 실패를 구분한다. 저장 불가 시 메모리상의 오류를 노출하고 이전 정상값의 시각을 보존한다.
- [x] 동일한 격리 대상에서 수집 중지 및 5·15·30초를 각 10분 비교한다. CPU 시간, DB 및 WAL 증가량, 검사 횟수, 장애 감지 지연을 기록한다. 30초 내 감지 목표를 만족하는 최저 부하 설정을 우선 검토하고 미달 시 수치를 확정하지 않는다.

## 4. 가용성 중심 화면과 통계 분리

- [x] tests/test_monitoring.py에서 overview·history·events 호출 시 read_usage 호출 0회, 명시적 usage 요청 시 1회를 검증한다. 통계 DB 오류 중에도 overview는 응답해야 한다.
- [x] backend/main.py의 기존 응답에 판정 근거와 시간을 추가한다. backend/mcp_observer.py의 read_usage와 summarize가 제품 집계를 재사용하는지 대조하고 중복 집계만 제거한다.
- [x] src/types.ts, src/lib/api.ts, src/lib/observations.ts와 src/App.tsx를 갱신한다. src/components/Summary.tsx, DeviceTable.tsx, Evidence.tsx, EventHistory.tsx에 대상 상태·근거·최근 성공·관측기 경고를 연결한다. 미확인 값을 0으로 치환하지 않는다.
- [x] src/analytics/McpAnalytics.tsx는 상세 진입 시에만 조회한다. npm start로 격리 환경에서 두 탭을 열어 기본 화면의 usage 요청 0건, 상세 진입 시 조회, 장애→복구 이력, 관측 중단 경고를 확인한다. 탭 수가 수집 횟수에 영향을 주면 실패다.

## 5. 정리와 인수

- [x] 신규 tests/test_isolation.py에서 임시 원본에 별도 writer가 기록하는 동안 조회한다. Observer 연결의 쓰기 실패, writer 진행, 원본 스키마 유지 및 자체 DB 경로 충돌 거부를 확인한다.
- [x] 이번에는 이전하지 않음. 실측 이전이 필요하면 복사본에서 출처·대상 ID·시각을 확인한 행만 새 DB로 옮긴다. 출처 불명·모의 행을 제외하고 이전 전후 건수와 중복을 대조한다. 실패 시 신규 DB를 분리하고 이전 설정으로 복귀한다.
- [x] README.md와 backend/README.md에 실행 위치, 설정 예시, 상태 의미, 측정 결과와 복구 절차를 기록한다. .gitignore에 로컬 DB와 graft/.cache를 반영한다. 실행·테스트·재현·운영에 쓰이는 파일은 유지한다. requirements.txt는 참조가 없고 잠금 파일만으로 재설치가 성공할 때 제거한다. 개인 세션 원본은 배포에서 제외한다.
- [x] npm test && npm run typecheck && npm run build 및 git diff --check를 실행한다. 실제 통합 테스트가 skip되지 않았는지 확인한다. 변경 파일, 실패·성공 증거, 측정표, 미검증 항목을 남긴다. 원본 변조·가짜 정상·무제한 누적 중 하나라도 확인되면 인수를 보류한다.

단계별 테스트와 실제 커밋 단위의 차이는 [검증 기록](validation.md)에 정리했습니다.
