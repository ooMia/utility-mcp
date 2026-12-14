# 아키텍처 결정 기록: 경계별 테스트와 관측 개편

작성일: 2026-12-07 (Asia/Seoul)

이 문서군은 대화에서 채택한 **B안: 경계별 점진적 개편**을 명세한다. 기존 합의를 다시 선택하는 문서가 아니라, 구현자가 적용할 계약·책임·수용 기준을 정리한 ADR 검토본이다. **이 ADR의 새 제품 계약·후속 테스트 개편·운영 DB 이관은 아직 수행하지 않았다.** 이전 테스트 재편과 현재 구현은 [현행 문서](../README.md)에서 별도로 설명한다.

## 읽는 순서와 상태

| ADR | 결정 | 적용 단계 |
| --- | --- | --- |
| [0001](0001-boundary-policy-and-incremental-delivery.md) | 경계를 나타내는 통합 테스트와 정책별 검증 책임, 점진적 적용 | 전체, W06–W07 |
| [0002](0002-behavior-endpoints-and-public-errors.md) | 행위별 endpoint, 엄격한 Effect × World 매핑, 공개 오류 계약 | W01 |
| [0003](0003-completed-observations-and-legacy-archive.md) | 완료 관측·서버 시작 상태·Legacy Archive | W02 |
| [0004](0004-bounded-observation-writer.md) | 실패를 격리하는 배치 writer와 제한된 수명주기 | W03 |
| [0005](0005-opt-in-request-cas.md) | 허용한 요청의 JCS·Zstandard·CAS 저장 | W04 |
| [0006](0006-observation-query-and-bounded-expansion.md) | 관측 중심 조회와 선택적·제한된 관련 데이터 확장 | W05 |
| [0007](0007-lab-structured-results.md) | Lab 구조화 결과의 JSONL 보존 | Lab |
| [0008](0008-git-native-preservation-and-scoped-verification.md) | Git 기반 소스 보존과 변경 단위 검증·통합 | 개발·통합 |
| [0009](0009-development-feedback.md) | 로컬 stdio 변경 피드백 비교 | LAB |
| [0010](0010-local-tunnel-comparison.md) | 터널과 자식 프로세스 교체 비교 | LAB |
| [0011](0011-development-catalog-integration.md) | 개발 전용 카탈로그 교체와 고정 배포 경계 | 통합 후보 |
| [테스트 정책 이관표](test-policy-transition.md) | 기존 테스트의 삭제·이관·유지 이유와 빠졌을 때의 실패 상황 | 각 단계 |

ADR 0001–0006의 상태는 **Proposed: 기존 합의를 구체화한 명세 검토본**이다. 본문의 표기는 다음과 같다.

- **합의:** 대화에서 선택한 제품 계약. 이후 근거가 바뀌면 후속 ADR로 개정한다.
- **설계 기본값:** 이 명세에서 구체화한 표현·초기 설정. 작성자의 선택이며, 사용자가 개별 값까지 확정했다고 해석하지 않는다.
- **구현 재량:** 계약을 바꾸지 않고 구현 계획·실측에서 정할 사항. 추가 정책 설문을 전제로 하지 않는다.

P0/P1/P2는 이 대화에서 각 질문에 사용한 선택지 이름이다. 프로젝트 전체의 공통 우선순위나 보장 등급으로 재해석하지 않는다. 예를 들어 canonical-only의 P0와 bounded shutdown의 P1은 서로 다른 축이다.

## 기존 결정의 대체 관계

| 앞선 안 | 최종 반영 |
| --- | --- |
| 이름 변경에도 영구 tool identity 유지 | Q11 최종 canonical-only. 과거 요청 TID는 그대로 보존하되 영구 identity·rename 이력 책임 제거 |
| 요청·응답 두 행과 durable in-progress | Q12 완료한 호출마다 observation 한 행 |
| 서버 ID를 UUID로 생성 | 지역 DB의 증가 INTEGER. UUIDv7 BLOB16은 observation ID에 적용 |
| run_id, state_hash | 둘 다 제거. server_instances 관계와 시작 상태 JSON으로 설명 |
| 요청·응답 원문 보존, 요청 16KiB | 요청만 opt-in 저장. 저장 body 하드 상한 4KiB; 처리 전/복호화 예산과 구분 |
| 모든 요청 바이트 그대로의 중복 제거 | args의 RFC 8785 JCS 바이트를 기준으로 중복 제거 |
| 기본 WAL/FULL·전량 drain을 제품 계약으로 고정 | 논리 무결성, 관측 유실 확인, 제한된 종료. WAL/NORMAL·배치는 초기 구현 방침 |
| DB 교체나 시작 등록 실패 뒤 자동 재바인딩 | Q32 P1·Q33 P1: 재시작까지 기록 중단, stderr 진단 |
| 한 번에 전체 개편 | Q36 B: 경계마다 구현과 그 계약의 검증을 함께 교체 |

## 명세 작성 당시 확인한 기준

저장소: `/home/mia/Github/mcp/utility-mcp`.
확인한 HEAD: `e2cd9db2c0cecf4e350f11e8eac29a8e86686f9e`.
확인 시각: 2026-12-07 03:56 KST 무렵.
검토한 것은 HEAD만이 아니라 기존 수정이 반영된 working tree이다. staged 경로 47개가 있었고, 기존 index fingerprint는 `527ab30c40586cfc838f984439fa9e8763c099c56e25c99f664500d1bb78783f`였다.

| 현재 파일 | 확인한 SHA-256 앞 16자리 | 이번 명세와의 주요 차이 |
| --- | --- | --- |
| `src/utility_mcp/server.py` | `32498ba6ab16970b` | 기존 네 endpoint, 동기 관측 이름 등록 |
| `src/utility_mcp/registry.py` | `d6bd89c0ab05a754` | READ/WRITE 수준의 접근 검사 |
| `src/utility_mcp/execution.py` | `4adb48614d12c5d5` | 요청/응답 별도 기록, 관측 예외 격리 보완 필요 |
| `src/utility_mcp/measurement.py` | `b78349c216516a4d` | v2 다섯 테이블, 이벤트별 commit, 무제한 종료 대기 |
| `src/utility_mcp/sqlite_utils.py` | `488b4ceed67401e2` | `full_sync=False`는 NORMAL 명시 설정이 아님 |

연결된 Utility-MCP도 조회 1건에서 `calls`, `responses` 기반의 기존 응답을 반환했다. 실행 중 서버와 저장소의 버전이 동일하다는 뜻은 아니다. 이 확인은 마이그레이션 실행이나 성능 측정이 아니다.

기존 [호출 계측 설명](../reference/measurement.md), [통합 테스트 목록](../reference/integration-tests.md), [경계 SVG](../assets/test-boundaries.svg)는 현행 구현의 자료다. 이전 [테스트 재편 이력](../history/2026-12-06-test-reorganization.md)의 설계 중 이 ADR들과 충돌하는 목표 정책은 이 문서군으로 대체한다. 각 구현 단계에서 현행 설명을 함께 갱신한다.

위 working tree와 이 ADR 문서군은 이후 `a44d945214dd0ab7a31abb9e990e2e4f95c499af`에 함께 보존했다. 최신 baseline 검증과 문서 이관 내역은 [설계 적용 전 기준선](../history/2026-12-07-design-baseline.md)에 있다.

## 검토할 작성자 선택

1. 공개 endpoint 이름 후보와 기존 read/write endpoint의 동시 퇴역 제안은 ADR 0002에 표시했다. 이미 합의한 범용 `exec_tool` 폐기와 구분한다.
2. INTEGER epoch microseconds, JSON TEXT, FK, legacy UUID 변환 규칙은 ADR 0003의 설계 기본값이다.
3. B/O/C/R/S/E 경계 번호·파일 배치, CAS 상태의 문자열 표현, 조회의 keyset·best-effort 의미는 구현 가능한 명세로 구체화한 선택이다.

외부 근거는 각 ADR 끝의 공식 문서에 연결한다. FastMCP 4.2.7과 Python 3.15의 Context7 조회는 해당 버전 인덱스가 없어 current 문서를 반환했다. Python은 공식 3.15.2 문서로 보완했으며, FastMCP의 정확한 내부 동작은 구현 단계에서 lockfile·설치 소스로 확인한다. 외부 문서가 프로젝트의 정책 강도를 대신 결정하지 않는다.

## 명세 검토

대화의 최종 결정과 문서 간 정책 일관성을 별도로 검토했다. 독립적인 builder review에서 legacy 입력 버전 범위의 명시가 필요하다는 지적을 반영하여 versioned v1/v2를 지원하고 그 외 입력은 보존 후 중단하도록 구체화했다. 공개 이름·호환 일정은 위의 작성자 제안으로 명시되어 있다. 제품 코드나 운영 DB에 대한 검증 완료를 뜻하지 않는다.
