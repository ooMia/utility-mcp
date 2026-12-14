# 문서 안내

현재 구현을 설명하는 문서, 앞으로 적용할 결정, 과거의 검증 근거를 구분한다. 설계 적용 전 코드 기준선은 `a44d945`이며 [검증·정리 기록](history/2026-12-07-design-baseline.md)에서 범위와 알려진 한계를 확인할 수 있다.

## 현재 사용과 동작 — reference

| 문서 | 내용 |
| --- | --- |
| [프로젝트 실행 안내](../README.md) | 설치, stdio 실행, 현재 네 MCP endpoint, 관리 CLI |
| [개발 전용 HMR](reference/development-hmr.md) | 실제 캘린더 편집, stdio와 로컬 터널, 세대와 권한 확인 |
| [운영 참조](reference/operations.md) | 도구 계약, 관리 명령어, 테스트·성능·계측·Git operations |
| [파일 읽기·쓰기 provider 계약](reference/independent-read-write.md) | 활성화, 현재 alias와 API, 관찰 참조·편집의 보장과 한계 |
| [호출 관측 통계](reference/observation-usage.md) | 운영 DB 전환, 점검 인스턴스, 도구별 오류율과 지연시간 |
| [호출 계측 v2](reference/measurement.md) | 현재 요청/응답 이벤트, SQLite writer, 누락·종료·v1 업그레이드 |
| [통합 테스트 요구사항](reference/integration-tests.md) | 경계별 요구사항, unit 소유권, fixture와 실행 CLI |

## 목표 설계 — adr

[ADR 인덱스](adr/README.md)는 B안의 점진적 적용과 6개 결정을 연결한다. 행위별 endpoint, 완료 관측 모델, 배치 writer, opt-in 요청 CAS, 조회 확장은 **Proposed 명세**이다. ADR에 적혀 있다는 이유로 현재 제품이 해당 기능을 제공한다고 해석하지 않는다. 각 단계의 구현과 검증을 완료한 뒤 해당 reference와 ADR 상태를 함께 갱신한다.

[테스트 정책 이관표](adr/test-policy-transition.md)는 현재 테스트의 유지·삭제·책임 이관 근거를 기록한다. 이 표의 제안을 문서 정리 과정에서 미리 실행하지 않는다.

## 진행할 구현 — plans

[B안 구현 계획](plans/2026-12-07-boundary-observation/README.md)은 정리된 기준선 `71c835a`에서 W00 사전 측정과 W01–W07 구현 순서, 인터페이스, 실패 반례, 검증 CLI와 전환 gate를 정의한다. **계획 검토본이며 제품 구현·운영 DB 이관을 완료했다는 기록이 아니다.** 세부 task는 같은 폴더의 단계별 문서에서 확인한다.

## 완료된 작업과 근거 — history / performance

| 문서 | 내용 |
| --- | --- |
| [2026-12-06 테스트 재편](history/2026-12-06-test-reorganization.md) | 요구사항 이동, 수집 집합, 실패 주입 대조, 측정 한계 |
| [2026-12-07 설계 적용 전 기준선](history/2026-12-07-design-baseline.md) | 보존 커밋, 새 검증 결과, 알려진 결함, 삭제 문서의 복구 경로 |
| [2026-12-11 Lab 및 제품 타입 계약 검증](history/2026-12-11-lab-type-quality.md) | 타입 진단 교정, 명시적 예외, 검증 근거와 채택 한계 |
| [성능 문서 인덱스](../lab/performance/README.md) | ASV 실행 안내, dispatch·integration 측정 보고서, 이전 실험 아카이브 |

[경계 SVG](assets/test-boundaries.svg)는 현행 테스트 지도에 사용한다. 미래의 경계 파일 배치는 ADR 0001에서 관리한다.

## 유지 방법

- 현재 지원 기능과 운영 절차는 `reference/`에 갱신한다. 특정 실행의 일시 경로나 완료 체크리스트를 현재 사용법에 남기지 않는다.
- 제품 계약과 중요한 대안·타협은 `adr/`에 기록한다. 구현 사실과 설계 기본값을 구분한다.
- 아직 실행할 계획은 날짜별 `plans/`에서 주 문서 하나로 연결한다. 임시 분석·검토 메모를 별도 영구 문서로 늘리지 않는다.
- 완료한 실행 계획의 고유 근거는 `history/` 또는 `lab/performance/reports/`로 옮긴다. 기존 원문은 보존 커밋과 경로로 찾을 수 있게 한다.
- benchmark의 원시 자료, 재현 환경, 실패 사례와 해시는 결과 해석에 필요한 근거다. 문서 정리를 이유로 이를 생성물 캐시처럼 삭제하지 않는다.
- 문서를 옮기면 상대 링크와 문서를 읽는 snapshot 도구의 입력 경로도 함께 갱신한다.
