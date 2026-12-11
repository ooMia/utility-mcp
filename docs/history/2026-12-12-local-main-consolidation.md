# 2026-12-12 로컬 main 통합 기록

기준은 `c4abf67925859f6cce999699680e1e3a0459b78a`이다. [ADR 0008](../adr/0008-git-native-preservation-and-scoped-verification.md)에 따라 변경 단위로 검증하고, [ADR 0007](../adr/0007-lab-structured-results.md)의 archive-first 및 opt-in 보존 계약을 적용했다.

| 자산 | 판정 및 근거 |
| --- | --- |
| WP-01 ASV 검증 설계 | `39905d7`의 문서 원문을 `01b623f`에 반영. 구현은 후속 WP에서 검증 |
| Lab 콘솔 로그 | 기존 삭제 작업과 복구 안내를 `01b623f`에 반영. 원래 로그 15개는 정리 커밋의 부모와 `00a2b182`에서 동일 바이트로 복구 가능 |
| OBS v3 W02/W03 | `05d89d0`의 오프라인 저장소·기록기·변환기를 `dc30a86`에 반영. 기존 v2 서버 경로와 DB 연결을 유지. 단위 429 통과/3 스킵, 통합 136 통과/2 스킵, Ruff 검사 통과 |
| Trail 그래프 세대 | `b3dcac9` 중 snapshot 발행과 참조 일관성을 `874a1b1`에 반영. 현재 main의 WP-10 ast-grep CLI 검증과 원자적 참조 등록을 유지. 집중 43건(실제 Trail 0.30.5 포함), 단위 433 통과/3 스킵, 통합 136 통과/2 스킵, Ruff 검사 통과 |
| 계측 비교 / SQLite 롤백 테스트 | `e4e8503`, `7557964`, `3f8acae`의 대상 파일은 시작 HEAD와 동일 |
| WP-20 네이티브 배포 검증 | 시작 HEAD에 [기존 검증 기록](2026-12-12-wp-20-native-packaging.md)이 존재. 필수 ast-grep-py 0.51.3 잠금과 선택적 provider 활성화 유지 |
| Git Best 벤치마크 / EXT-01 | 벤치마크와 fixture parity 테스트를 독립 회수. 제품 backend는 기존 pygit2 1.21.0. Dulwich는 선택 실험. [EXT-01 설계](../superpowers/specs/2026-12-10-ext-01-incubation.md)는 `735f4b2`에서 회수 |
| L04 타입 품질 | [역사적 검증 기록](2026-12-11-lab-type-quality.md)을 회수. 결과는 기록에 명시한 후보 SHA와 당시 실행 환경에 귀속 |
| L05 Runner 및 제품 변경 묶음 | `d11b3db` 전체 반영 보류. 독립 리뷰에서 F01 부분 실행의 성공 오판, F02 실행 환경 귀속, F06 필수 증거 누락, F07 legacy 호환을 지적. 현재 main에 있는 F08 교정을 별도로 보존. [WP-01](../superpowers/specs/2026-12-12-wp-01-asv-shared-contracts.md)과 원본 브랜치를 후속 검증의 출발점으로 유지 |

`feat/lab-adoption-quality`, `feat/wp-01-shared-contracts`, `feat/lab-git-best-adoption`은 L05 원본, 후속 설계 및 실측 근거를 보유한다. `recovery/lab-residual-2026-12-11`은 회수하지 않은 설계 원문과 복구 자산을 보유한다. 현재 인터페이스에서 확인되지 않은 worktree 및 Git에 추적되지 않는 실행 증거가 있어 별도 정리 대상으로 남겼다. `docs/measurement-comparison`은 대상 문서가 main과 같지만 링크된 worktree와 브랜치 삭제는 자동 검토에서 차단됐다.
