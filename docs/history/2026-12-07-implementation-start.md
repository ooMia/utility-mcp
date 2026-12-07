# B 계획 구현 시작과 기준선 실행 근거

2026-12-07 (Asia/Seoul)에 `feat/b-boundaries-observations`의 기본 checkout에서 W00.0을 준비했다.

| 기준 | 전체 SHA |
| --- | --- |
| 제품 기준선 | `71c835aa0414efe40afdcf46525e9a1cd17a72ee` |
| 사전 검증 및 W00.0 시작 HEAD | `50bb26fb4890cd3913a7c2b37e5b2f11901fe08d` |

두 SHA의 `src/`, `pyproject.toml`, `uv.lock`, `lab/performance/benchmarks/`가
같음을 확인했다. 사전 검증은 시작 SHA의 깨끗한 native 관리 worktree에서 실행했다.
해당 worktree는 확인 후 제거했다.

| 사전 검증 | 결과 | WSL MCP job ID |
| --- | --- | --- |
| Unit | 111 passed, 3 skipped, 76 deselected, 2.50s | `Q1ZJ5IQB3IUs0kjt0SyAaz5m4njRSFiR` |
| Integration | 73 passed, 3 skipped, 8.94s | `Ujl4oh7B3j9kcYhMRDjvzUzV0ZcuMVyI` |

두 job 모두 exit 0, `output_complete=true`, `termination_confirmed=true`였다.
전체 응답과 소스 비교는 세션 실행 근거 `baseline-unit.json`,
`baseline-integration.json`, `baseline-code-equality.json`에 각각 보존했다.
표의 시간은 테스트 검증의 소요 시간이다. ASV 기준선은 재시작 후 측정한다.

## W00.0 검증

| 실행 | 결과 | WSL MCP job ID |
| --- | --- | --- |
| Runner 단위 RED | 구현 부재로 예상한 assertion 실패 14개, exit 1 | `2WjLcYaiD1Z8bQuCZI--U47iDL8XC55n` |
| Runner 단위 GREEN | 14 passed, 0.81s | `Jg52m1cVbHqgzgQPVWuZvDOw1xjvyMGE` |
| 전체 unit | 125 passed, 3 skipped, 76 deselected, 1.70s | `6TtR2fBSRZrUWSWseRgkeAhjCDzpUoY5` |
| 전체 integration | 73 passed, 3 skipped, 7.42s | `NryToT9fCabKLPqdFbNz0tiPmRatAL2h` |
| Ruff lint | 통과 | `AiC4mMxvC_qxkiZGZw73-RcVRwChphiF` |
| Ruff format check | 통과 | `vXSo8H4rhF1u3iwWCSafnyt7AIshxpj9` |

표의 job은 모두 종료와 출력 수집을 확인했다. Runner 단위 검증은 임시 checkout
및 주입한 ASV 실행기로 수행했다. WSL에서 읽어온 runner에 별도로 Ruff 구문·lint·format
검사를 수행했다. 등록 방법과 실행 증거 경로는 [성능 README](../../lab/performance/README.md)에 있다.

WSL MCP의 작업 목록은 시작 시 읽은 설정을 사용한다. 이 기록을 작성할 때 새 ASV와 직렬
pytest recipe의 등록 및 실제 실행은 재시작 대기 상태였다. 재시작 후 `asv_check`와
`asv_baseline_smoke`를 확인한 뒤 `asv_baseline`의 결과와 실행 증거를 보존한다.

## W00.0 리뷰 반영

ASV 실행 입력을 현재 checkout의 suite에서 실행별 snapshot으로 옮겼다. suite의
일반 데이터 파일도 함께 복사하고 실제 입력 경로와 해시를 manifest에 기록한다.
아카이브는 복사 해시를 확인한 뒤 체크섬과 manifest를 게시하며, manifest가 마지막이다.

| 실행 | 결과 | WSL MCP job ID |
| --- | --- | --- |
| 리뷰 수정 RED | 기존 구현의 suite 변경 및 체크섬 쓰기 실패 재현, 2 failed, 14 passed, 0.91s | `PcWKT2aPovqh4CHuUojvHCv8V5vvmLPs` |
| 리뷰 수정 GREEN | 16 passed, 0.79s | `knSJs3iKVsbsuZDmcbPrvpDRNtT0C5GB` |

두 job 모두 종료와 출력 수집을 확인했다. 이 검증은 runner와 임시 실행 환경에 대한
단위 검증이다. 등록된 새 recipe의 실제 실행은 여전히 MCP 재시작 이후에 확인한다.
