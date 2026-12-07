# 설계 적용 전 기준선과 문서 정리

날짜: 2026-12-07 (Asia/Seoul)

## 목적과 범위

행위별 endpoint와 관측 모델 개편을 시작하기 전에 현재 작업을 복구 가능한 커밋으로 보존하고, 현행 문서와 목표 ADR, 완료된 실험 근거를 정리했다. 이 작업은 ADR W01–W07의 제품 구현이나 운영 DB 이관이 아니다.

| 기준 | 값 |
| --- | --- |
| 저장소 | `/home/mia/Github/mcp/utility-mcp` |
| 작업 브랜치 | `main` |
| 이전 HEAD | `e2cd9db2c0cecf4e350f11e8eac29a8e86686f9e` |
| 보존 커밋 | `a44d945214dd0ab7a31abb9e990e2e4f95c499af` |
| 제목 | `chore: checkpoint pre-design implementation and ADR baseline` |
| 서명 | 생성 요청 및 로컬 검증 성공 |
| 포함한 작업 | 기존 계측 v2 변경, calendar provider 이동, 테스트 책임 재편, 개발용 `config.toml`, ADR 6개·인덱스·이관표 |

보존 커밋 직후 현재 checkout의 staged·unstaged·untracked 목록은 모두 비어 있었다. 이 문서 정리는 그 이후의 별도 변경으로 커밋한다. 원격 push는 수행하지 않는다.

## 이번에 실행한 검증

등록된 quality recipe를 변경 없이 순서대로 실행했다. 아래 job은 모두 종료가 확인됐고 exit code 0, 출력 수집 완료 상태였다.

| 검증 | 실제 결과 | 실행 기록 ID |
| --- | --- | --- |
| Ruff lint | 통과 | `Se9Cv_uhHWGZr1KndD7YAUtsa9lOKX6S` |
| Ruff format check | 통과 | `I9FPL1ZLnxGRgo25eZUceeGwcqIGFsQk` |
| Unit | **111 passed, 3 skipped, 76 deselected**, 1.36s | `8-ALpdYKF1D0a5YVSwLeWG1tjrWJxxZM` |
| Integration | **73 passed, 3 skipped**, 7.42s | `yCpOpX34VHKwmD-VzVUbnjQJ3detY0D0` |

테스트 실행 범위는 다음 CLI와 같다.

```sh
uv run --locked pytest --verbosity=-1 --tb=short --no-header -rfE -n 0 -m unit tests
uv run --locked pytest --verbosity=-1 --tb=short --no-header -rfE -n 4 --dist=loadgroup -m "integration and not packaging" tests
```

Unit의 3개 skip은 선택적 ast-grep Python binding, integration의 3개 skip은 미설정 외부 엔진 경계다. 설정된 엔진을 실제로 검증했다는 뜻이 아니다. 위 1.36s/7.42s는 이번 검증 실행 시간이며 통제된 성능 baseline이 아니다. 새 ASV 측정이나 raw artifact 복구 검증은 하지 않았다. 과거 실행은 [테스트 재편 이력](2026-12-06-test-reorganization.md)과 [성능 보고서](../../lab/performance/README.md)에서 구분한다.

문서 정리에서는 `src/`, `tests/`, dependency·lock·runtime 설정을 변경하지 않는다. 실행 파일 변경은 `lab/performance/measure_independent_rw.py`의 snapshot 입력 세 경로를 현재 문서·테스트 위치에 맞춘 것뿐이다. 알고리즘이나 계측 정의를 바꾸지 않는다. 문서 상대 링크, 기존 51개 통합 함수의 요구사항 행, 보존된 측정 해시·표, 해당 Python 파일의 구문과 snapshot 경로를 별도로 점검한다. Ruff recipe의 대상은 `src tests`이므로 lab 파일의 검증을 Ruff 실행으로 대신 주장하지 않는다.

## 기존 코드에서 확인한 후속 검토 사항

독립적인 정적 리뷰에서 기준선 생성을 막을 P0/P1 문제는 발견하지 못했다. 다음 P2 후보는 현재 작업의 일부로 수정하지 않았다. 아래 영향은 코드 경로를 읽은 분석이며 새 실패 주입 실험 결과가 아니다.

| 항목 | 관찰한 코드와 가능한 영향 | 적용 단계에서 다룰 책임 |
| --- | --- | --- |
| `Measurement.query_calls_by_canonical` 필터 | `calls.tool_id`만 비교하지만 handler 대상 식별자는 `calls.target_id`에 있다. handler canonical name으로 이 helper를 사용하면 해당 호출 이력이 빠질 수 있다. 현재 공개 조회 도구는 기존 `query_calls`를 사용한다. | 새 관측 조회 계약과 실제 handler 이력 조회를 연결해 검증하거나 불필요한 helper를 제거한다. |
| 반복 alias 등록의 rename 이력 | `register_alias`가 같은 대상을 다시 등록할 때도 rename 이벤트를 추가한다. 서버 시작 시 반복 등록으로 중복 이력이 생길 수 있다. | canonical-only 전환과 legacy 보존 범위에 맞춰 제거·이관한다. 현재 이력을 제품 계약 이상으로 해석하지 않는다. |

## 정리 후 문서의 책임

| 위치 | 관리할 내용 |
| --- | --- |
| [문서 인덱스](../README.md) | 현재 동작·목표 설계·검증 이력의 진입점 |
| `docs/reference/` | 실제 현재 구현의 사용법, 계측 v2, 테스트 요구사항 |
| [ADR](../adr/README.md) | 아직 구현하지 않은 목표 계약, 대안, 수용 기준 |
| `docs/history/` | 완료된 재편·검증·보존 근거 |
| `docs/assets/` | 현행 문서에서 사용하는 경계 SVG |
| `lab/performance/reports/` | 측정 방법, 전체 결과표, 실패·N/A·한계, artifact 해시 |
| [성능 아카이브](../../lab/performance/archive/README.md) | 이전 실험 원본의 위치와 검증 근거 |

README의 원문 저장 설명은 현재 schema와 맞췄다. 현행 DB는 요청·응답 본문을 저장하지 않으며 opt-in 요청 CAS는 목표 명세다. `exec_tool`의 현재 제공 상태와 행위별 endpoint 도입 후 폐기할 결정을 분리했다. 과거 R00의 서명 차단·미완료 메모를 현재 blocker로 제시하지 않는다. ADR 상태는 Proposed로 유지했다.

## 이동·통합·삭제한 문서

아래 원본은 모두 위 보존 커밋에 들어 있다. 작업 트리에서 제거해도 전체 원문을 조회할 수 있다. 이 표의 원본 경로는 과거 Git 경로이며 현재 파일 링크가 아니다.

| 원본 경로 | 현재 내용의 위치 또는 보존 방법 |
| --- | --- |
| `docs/independent-read-write.md` | `docs/reference/independent-read-write.md`; 과거 환경·실험 해석은 dispatch 보고서로 이동 |
| `docs/measurement.md` | `docs/reference/measurement.md` |
| `docs/integration-tests.md` | `docs/reference/integration-tests.md`; 51개 함수별 요구사항 유지 |
| `docs/implementation-evidence/R06.md`, `R07.md` | `lab/performance/reports/2026-12-06-dispatch-scheduling.md` |
| `lab/performance/integration-test-timing-2026-12-06.md` | `lab/performance/reports/2026-12-06-integration-test-timing.md` |
| `docs/superpowers/plans/2026-12-06-test-responsibility-consolidation.md` | `docs/history/2026-12-06-test-reorganization.md` |
| `docs/superpowers/plans/2026-12-06-boundary-oriented-tests.md`, `2026-12-06-boundary-oriented-tests-execution.md` | 같은 테스트 재편 이력; 전체 이전 함수 이동표는 보존 커밋에서 조회 |
| `docs/superpowers/specs/2026-12-06-boundary-oriented-tests-design.md` | 현행 reference·테스트 이력·목표 ADR로 책임 분리; 원문은 보존 커밋 |
| `docs/superpowers/plans/2026-12-06-independent-read-write.md`, `2026-12-06-r00-r08.md` | provider 현행 계약·dispatch 보고서에 결과 통합; 오래된 작업 지시·체크리스트는 보존 커밋 |
| `docs/implementation-evidence/R00.md`, `R00-provenance.json`, `R00-tracked.patch.b64` | 아래 provenance 요약; 원본·14개 파일 해시·패치 바이트는 보존 커밋 |
| `lab/performance/R00-R03.md` | `lab/performance/archive/README.md`에 고유 검증 결과 통합; 실행 ledger 원문은 보존 커밋 |

원본 조회 예:

```sh
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/superpowers/plans/2026-12-06-boundary-oriented-tests.md
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/implementation-evidence/R00-provenance.json
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/implementation-evidence/R00-tracked.patch.b64
```

복원이 필요하면 먼저 별도 위치에서 원문을 확인한다. 현재 working tree에 과거 패치를 곧바로 적용하지 않는다.

## R00 전송 기록의 provenance

과거 전송은 `008098142c220f287356225b7cfe10660ca75641`를 기반으로 한 dirty main의 14개 파일과 tracked patch를 대상으로 했고, 당시 `config.toml`은 제외했다. 이번 현재 변경 보존과는 별도 작업 범위다. 원문과 패치를 다시 생성하지 않고 아래 digest와 Git 원본으로 추적한다.

| 記録 | SHA-256 |
| --- | --- |
| `R00.md` | `fb31f86c76e9e7bff61058b585f558d2f2a87ba86c8f0ad0ca724efaf19288be` |
| `R00-provenance.json` | `55560c161baf8603558a87347c79f9e8b1030d2f179490a4d1854e273815334a` |
| `R00-tracked.patch.b64` | `bad7c4c60d0047ea395561327c3af0115a863317e48b5a038bc7c17d40571af6` |
| decoded patch | `78a34cc5657184ac2a41162693095d72ea8136528aa5bc86fc6d625c0a17a6d3` |

당시 native Linux package environment에서는 pytest **91 passed, 9 skipped, 32.41s**, Ruff lint/format, ASV existing-environment discovery check가 통과했다. 선행 Windows mount의 `.venv` 실행은 stdio 초기화 timeout으로 2 failures·4 setup errors 이후 중단했고, managed ASV 환경 설치도 중단했다. 이를 성공에 포함하지 않는다. native Linux 환경으로 전환한 뒤 통과한 기록이며 timeout 값 변경이나 제품 수정의 효과를 주장하지 않는다.

`R00.md`의 서명 대기 기록 뒤 stage plan에 `94195204defef9da9a612a09284ba97a88f534eb` signed snapshot이 추가됐다. 이는 보존된 과거 자료의 기술이며 이번 정리 중 해당 commit의 서명을 재검증했다는 뜻은 아니다. 이번에 서명 확인한 기준선은 `a44d945`다. mount 특유의 mode-only 변경과 당시 작업용 경로는 원자료에 남기고 현재 작업 지시로 취급하지 않는다.

기존 raw runs·ASV results·운영 DB·다른 worktree는 삭제하지 않는다. ignored raw artifact의 현재 존재나 다른 worktree의 정합성까지 확인했다고 주장하지 않는다. 이후 성능을 바꾸는 구현 단계에서는 해당 변경 전에 같은 조건의 새로운 성능 기준선을 확보한다.
