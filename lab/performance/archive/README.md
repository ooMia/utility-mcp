# 성능 아카이브 인덱스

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

## 보존 상태와 출처

이 인덱스는 R00–R03 구조 정리에서 보존한 과거 증거의 복구 경로다. 원본과 보충 자료는
위의 암호화 ZIP 첨부로 옮겨졌고, 활성 저장소에는 인덱스와 도식이 남았다.
이 문서 통합은 ZIP의 새 다운로드·복원·해시 검증이나 새 성능 측정을 의미하지 않는다.
원본에 있던 승인 대기·로컬 파일 존재·작업 트리 상태는 당시 실행 경계의 기록이다.

이동 전 실행 기록은 고정된 커밋에서 확인할 수 있다.

```bash
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:lab/performance/R00-R03.md
```

## 구조 정리 당시의 검증

당시 기준은 dirty main `77ad638dac4a7eb157cacf19279b7d4a55cb8e64`였고 입력 staged 변경은 없었다.
제품 `src/`, `tests/`와 루트 `config.toml`은 변경하지 않았다. ASV 설정을 `lab/performance/`로,
활성 suite를 `benchmarks/`로 옮기고 설정 디렉터리를 기준으로 상대 경로를 조정했다.
기존 pytest 증거의 `lab/lab/sqlite` 경로로 인한 수집 실패는 이동·경로 수리 후 검증했다.
`lab/env`와 `lab/results`는 당시 이전 보존 예외였으며 새 ASV 환경은 별도 경로에서 cold build했다.

기존 benchmark 의존성 그룹과 단일 `uv.lock`의 바이트를 보존했다. 기존 71개 패키지 버전은
기준 HEAD와 같았고 추가 13개는 benchmark 의존성 폐쇄에 속했다.
원래 선택과 pytest 설정/marker 선택의 통합 테스트 node ID 집합이 일치했다.
아래 표는 그때 실행한 검증이며 현재 suite의 테스트 수나 측정 기준선이 아니다.

| Check | Result / exit |
| --- | --- |
| uv sync --locked + normal environment excludes ASV | 0; verified before tests and restored after ASV |
| product collection / pytest | 0; 83 nodes / 83 passed |
| integration node identity | 52 original IDs preserved; explicit-path and config/marker collections equal |
| ruff check / format check src tests | 0 / 0 |
| historical archive validation | 0; 28 passed; rerun after final helper fixes also 28 passed |
| ASV check with new isolated env cold wheel build/install | 0; no problems |
| full quick dry-run | 0; all 12 benchmarks / 28 parameter conditions |
| same commit full quick dry-run | 0; all 12 benchmarks; no rebuild/reinstall, fallback checkout path exercised |
| pip check / installed wheel origin + SHA256 | 0 / verified |
| config relative paths, clean ASV checkout commit, git diff --check, unchanged empty index | verified / 0 |
| original 113-file tar read-back; protected product/config/lock/raw data/log hashes | verified |
| original and new per-commit result + machine metadata | byte-identical; no formal results written |
| local Markdown links | no missing targets |

정확한 argv·종료 코드·소요 시간은 첨부 안의 `verification/commands.json`에 기록했다.
최종 archive 검증 재실행과 일반 환경 복구 로그는 `verification/*-final.log`와
`final-product-sync.log`에 보존했다. 당시 저장소 statfs는 ext2/ext3, `/tmp`는 tmpfs로 보고됐고
SQLite `TemporaryDirectory`는 `/tmp`를 사용했다. smoke 값은 검증 용도였으며 정식 성능 비교에
포함하지 않았다. SQLite `track_*`의 조건별 단일 값과 파일시스템 차이는 계속 비교 제약이다.

## 보존 검증의 범위

- 113개 파일의 원본 tar를 읽어 검증했고 throughput SHA-256 쌍이 `ARCHIVE-VALIDATION.json`과 일치했다.
- 원본 source/config/lock/raw results/log의 해시를 대조했다. 원본과 새 per-commit 결과 및 machine metadata는 바이트 단위로 같았으며 정식 결과를 새로 쓰지 않았다.
- 과거 ASV 자료는 12 benchmark·28조건, 시간 표본 96개(통합 56개, SQLite 40개), 단일 track 값 16개였다. 과거 검증 코드의 28개 검증은 helper 수정 후에도 모두 통과했다.
- 원본 raw/helper/doc 바이트는 `evidence.tar.gz`, 검증된 활성 suite/config/lock은 SHA-256 manifest가 있는 `validated-suite/`에 별도 보존했다. 조정된 archive helper는 실행 편의를 위한 사본이었다.
- snapshot 식별자는 `utility-mcp-performance-r00-20261206-77ad638d`다. 후보 목록과 해시는 당시 `archive/r00-20261206/archive-candidates.json`에 기록했다.
- 원격 과거 blob 16개를 다운로드해 15개의 일치를 확인했다. 다른 README 1개도 보존했다. `remote-verification.json`에 원래/이동 경로, blob ID, 불변 commit permalink를 기록했다. 이는 기존 원격 자료의 검증이며 새 snapshot 원격 ref의 검증은 아니었다.
- 독립 read-only 검토에서 Critical/Important 이슈는 없었다. helper의 module docstring 위치와 스크립트 디렉터리를 기준으로 한 `git -C` root 탐색을 고친 뒤 과거 검증 28개를 재통과했다.

위 아카이브 내부 이름은 복구할 증거를 식별하기 위한 것이다. 현재 checkout에 해당 ignored
파일이 남아 있다는 뜻은 아니다. 과거 작업 트리 기록에는 사용자 선행 변경·삭제와 새로 옮긴
untracked 파일도 포함되므로 당시 `git diff`만으로 전체 이전 내역을 재구성할 수 없다.
