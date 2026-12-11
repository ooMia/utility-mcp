# ADR 0007 — Lab 실행 결과의 구조화와 JSONL 보존

- 날짜: 2026-12-07
- 상태: Accepted — 보존 정책 합의; archive-first opt-in smoke 및 임시 JSONL 저장 검증, 기본 전환 대기
- 범위: Lab 실험 데이터와 생성 산출물. 제품의 관측 SQLite 및 공개 MCP 계약은 변경하지 않는다.
- 연관: [Lab](../../lab/README.md), [Performance](../../lab/performance/README.md)

## 상황

실행별 콘솔 로그와 결과 디렉터리가 누적되어 탐색·검토 비용이 증가한다. ASV는 이미 native JSON으로 측정값, 통계량, 파라미터, 환경 정보를 제공한다. 실행 출력 전체를 장기 보존할 필요는 없지만, 측정값과 재현 근거는 비재생성 데이터다. 기존 Runner의 검증된 archive/snapshot 계약을 조용히 폐기해서는 안 된다.

## 결정

**합의:** DB를 도입하지 않는다. Lab의 장기 실행 기록은 구조화된 결과만 보존한다. stdout/stderr 원문은 실행 중 진단용이며 실행별 영구 .log 파일을 만들지 않는다. ASV native 결과를 사용하고 콘솔의 수치를 다시 파싱하지 않는다. 사람이 작성하는 보고서는 의사결정에 필요한 내용만 Git으로 관리한다.

**설계 기본값:** `lab/results/runs.jsonl`에 UTF-8 JSON 객체를 실행당 한 줄씩 append한다. 생성 데이터는 Git에서 제외하고 필요한 측정 증거는 별도의 검증된 백업 또는 선별한 보고서 자산으로 보존한다. 새 실행마다 로그 파일이나 영구 결과 디렉터리를 만드는 방식은 기본값이 아니다. 원본 결과가 유일한 복구 근거인 경우에는 안전한 적재와 검증 전까지 삭제하지 않는다.

| 필드 | 의미 |
| --- | --- |
| schema_version | 공통 envelope 버전(초기 1) |
| run_id | 실행 단위의 고유 ID; 같은 커밋 반복 실행도 별도 기록 |
| runner, task, mode | 도구, 선택된 프로필/작업, 측정 모드 |
| started_at, finished_at, duration_ms | 실제 실행 시각과 경과 시간 |
| source_sha, harness_head, config_hash | 측정 대상 및 실행 harness 식별 |
| status, exit_code | 실행 결과 및 종료 코드; 수집 실패와 도구 실패 구별 |
| result | 도구별 구조화 payload |

ASV payload는 결과 format version, benchmark 정의/단위/파라미터, machine 및 실행 환경, 실제 측정 결과, 통계량·samples(생성된 경우), 선택 범위와 결과 누락 상태를 보존한다. `--dry-run` smoke/check의 측정값 부재는 정상이며 정식 측정과 구분한다. ASV의 비표준 NaN 등은 엄격한 JSON으로 표현하되 실패, 스킵, 미측정 의미를 구별한다. 환경 변수, 명령, 오류 정보 등은 민감값을 제외한다. dirty harness와 재현 입력은 기존 해시 및 필요한 원본 snapshot을 보존할 수 있도록 전환에서 검증한다.

실행별 임시 results_dir는 격리한다. 실행 종료 이후에만 레코드를 수집·검증·append하며 동시 writer는 직렬화한다. 중단/손상된 마지막 줄 또는 중복 run_id를 조용히 무시하지 않는다. 영속화 성공을 확인한 다음에만 임시 데이터 정리를 허용한다. 저장 실패는 성공으로 반환하지 않고 원본의 복구 경로를 알린다. 정식 실행 결과가 없거나 불완전한 경우 측정 성공으로 표시하지 않는다.

2026-12-11 로컬 검증에서 커밋 `78e2df1`의 `measurement-smoke --result-store`를 실행했습니다. 9개 케이스가 실행됐고 임시 JSONL 한 줄의 SHA-256이 게시 영수증과 일치했습니다. 기본 archive 동작은 유지합니다.

## 대안과 결과

- 기존 실행별 로그 및 archive: 재현성에 유리하지만 파일 수와 중복 관리 부담이 크다. 기존 snapshot 계약의 필요한 부분만 유지하거나 동등한 근거로 이전한다.
- JSONL: 파일 수가 제한되고 Python/jq로 처리할 수 있다. 검색 성능과 동시 append/부분 기록의 처리는 별도 책임이다. 선택.
- SQLite: 조회·무결성 관리에 유리하지만 현재 단계의 추가 인프라로는 과하다. 파일 크기, 조회 비용, 경합이 실제로 문제될 때 재평가한다.

## 이전 기록 정리

기존 `lab/performance/git-backend-selection-2026-12-07/`의 원문 .log 15개는 정리 전 로컬 HEAD `00a2b182ca6dab4e3af561fbc4d87656a2e46c36`의 동일 경로에서 복구 가능하다. 정리 전 각 파일의 전체 SHA-256이 기존 `SHA256SUMS.json`의 값과 15/15 일치함을 확인했다. 기존 checksum 목록과 receipt는 당시 증거의 원본 목록이며 현재 checkout의 존재 목록이 아니다. 원래 전체 묶음을 검증할 때는 위 커밋의 파일들을 사용한다. `asv-summary.json`, `raw-asv.tar.gz`, `asv-*-failure.json`, `asv-receipts.json`, 환경 및 제품/라이브러리 측정 데이터와 보고서는 그대로 보존한다. 압축 증거와 ignored 실행 디렉터리는 이번 정리 대상이 아니다.

복구 예시(저장소 루트에서 읽기 전용):

```sh
git show 00a2b182ca6dab4e3af561fbc4d87656a2e46c36:lab/performance/git-backend-selection-2026-12-07/asv-run-2.log
```

이 복구는 해당 커밋이 로컬 Git에 보존되어 있다는 전제에 의존한다. history rewrite 또는 커밋 폐기 전에는 별도 보존 여부를 확인한다.

## 전환 및 수용 기준

1. 현재 ASV Runner와 그 archive 검증 테스트의 계약을 조사하여 필요한 source/harness, 설정, 환경 및 측정 근거를 보존한다.
2. 실행별 native ASV 결과 수집, 엄격한 JSONL append, 실패 시 원본 보존을 테스트 우선으로 구현한다. 공통 envelope 외에는 범용 Adapter 프레임워크를 만들지 않는다.
3. 동일 revision 반복 실행, formal 성공/실패/결과 누락, smoke/check, NaN/스킵, 동시 append, 중단된 레코드, 저장 실패를 검증한다.
4. 기존 결과의 재사용 및 `asv publish`가 필요한 경우 native 파일로 복원할 수 있는지 확인한다. 구현 및 검증 후 문서의 현행 동작 설명을 변경한다.
5. pytest/Python/Bash adapter, 자동 rotation/압축, 전체 기존 자료 migration, DB는 이번 범위 밖이다.


## 구현·검증 상태 (2026-12-09 KST)

Accepted 결정의 구현 상태를 보충한다. 기존 결정과 수용 기준, 복구 조건을 바꾸거나 새 삭제 정책을 승인하지 않는다. 원래 합의 문서 SHA-256은 `ce2a93f89aa1913feef4096a68dffd202dcb80e059e2e62ce95844f7679f8e73`이다.

- P01/P02: Native Collector와 Durable Writer 구현·테스트 검증.
- P03.1/2: offline publication 및 archive-first Runner opt-in 구현·테스트 검증.
- P03.3/4: 역사적 archive의 ASV loader/publish, 제한적 JSONL 복원 및 보존 대안 연구 검증. 실제 신규 opt-in 실행은 [Issue #6](https://github.com/ooMia/utility-mcp/issues/6)에 보류. 기본 전환은 미승인.

현행 Runner는 `--result-store PATH`를 명시할 때만 검증된 archive에서 JSONL을 수집·append한다. 기본은 기존 archive 동작이다. Runner manifest 종료 상태, formal 측정 성공, JSONL 영속화 성공은 별도 판단이다. 유효한 실패/불완전 결과도 기록할 수 있으나 측정 성공은 아니다. check/smoke의 `not_recorded`는 정상이다. 설치 근거가 없으면 의도한 전체 환경 matrix의 완전성은 확정할 수 없다.

Writer는 UTF-8 strict JSON object와 LF, 기존 기록 검증, 중복 run_id 거부, 파일 잠금, 파일·부모 디렉터리 fsync와 readback 뒤 바이트 receipt를 반환한다. 기존 부모 디렉터리와 신뢰할 수 있는 안정적 local POSIX 경로가 필요하다. 불확실한 append/receipt는 원본을 보존하고 store를 대조하기 전 자동 retry하지 않는다. 영속화 성공만으로 삭제를 허용하지 않는다.

JSONL v1에는 env_vars, profiling, 원래 benchmark 정의와 일부 상태/배열 형식이 생략된다. 선택 범위 밖 null/NaN 구분 소실 반례가 있으며 완전한 역변환을 보장하지 않는다. 역사적 768개 측정값·3,840 samples·4,608 통계 항목의 loader 동등성 및 합성 discovery의 numeric graph 3/3 parity는 검증했다. 원래 discovery, byte-exact 복원과 실행 재현에는 별도 원본 자산이 필요하다. 압축 evidence pack/CAS는 제안이며 미채택이다.

장기 저장 목표 `lab/results/runs.jsonl`은 Git ignore 대상이지만 운영 전환 전에는 생성·사용하지 않는다. 디스크에 정의된 신규 검증 recipe는 `lab/performance/.asv/p03-validation.jsonl`만 사용한다. 현재 서버 재시작 불가로 미등록 상태다. INT-06.4에서 위 로그 15개의 로컬 Git 복구와 원래 체크섬 일치를 재검증했다. 별도 보존과 삭제 승인이 남아 있어 정리 변경의 staging은 보류한다.

[Performance 실행 계약](../../lab/performance/README.md), [P03 계획](../superpowers/plans/2026-12-09-lab-p03-asv-runner-integration.md), [복원·보존 연구](../../lab/performance/reports/2026-12-09-jsonl-recovery-feasibility.md)를 참고한다.

## 근거

- [ASV 사용 문서](https://asv.readthedocs.io/en/stable/using.html)
- [ASV 결과 포맷](https://asv.readthedocs.io/en/stable/dev.html)
- [JSON Lines](https://jsonlines.org/)
