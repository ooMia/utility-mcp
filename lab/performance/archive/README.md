# R00–R03 성능 아카이브 인덱스

| 보존 대상 | 첨부에 담긴 내용 |
| --- | --- |
| `lab/sqlite/` | 처리량 CSV 71행과 metadata 4건, writer A/B 24표본, 실패·정확성 검증, 재현 스크립트와 로그 |
| `lab/test/` | pytest 366행, PERF-001–011 이력·그래프, 실행 및 affinity 로그 |
| `lab/benchmarks/test_benchmark_*.py` | 과거 데이터와 baseline 검증 코드 3개, 검증 28개 |
| `lab/results/` | ASV 12개 benchmark·28조건, 시간 표본 96개, 단일 track 값 16개, machine 및 discovery metadata |
| suite·설정·lock | 제품 commit과 측정 suite의 출처, SHA-256 manifest, 원격 Git 복구 근거 |
| 보충 ZIP | 이동 후 보존 문서·검증 코드 및 최종 실행 로그, node ID 비교와 작업 상태 |

원본 ZIP은 [Discussion 본문](https://github.com/ooMia/utility-mcp/discussions/1)에 있습니다. 두 ZIP은 동일한 비밀번호로 열 수 있습니다. 보충 ZIP SHA-256은 `561631a565ba1ea9f2dd07262a121aa86b7b04345d2693c9ab8eb1bb384da5f0`입니다.

활성 suite는 `lab/performance/benchmarks/`에서 유지합니다. 과거 결과는 실행 경계·파일시스템·의존성이 달라 현재 기준선과 직접 비교하지 않습니다.

![보존 범위 도식](archive-map.svg)

[Discussion 요약 댓글과 보충 ZIP](https://github.com/ooMia/utility-mcp/discussions/1#discussioncomment-20174157)
