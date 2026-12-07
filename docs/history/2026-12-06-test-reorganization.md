# 2026-12-06 테스트 책임 재구성 이력

같은 날 진행된 **중복 검증 축소**와 **경계 중심 재분류**의 과거 실행 기록이다. 현재 51개 통합 함수의 요구사항은 [통합 테스트 참조](../reference/integration-tests.md), 결정은 [ADR 색인](../adr/README.md)을 따른다. 문서 정리 중 테스트를 새로 실행하지 않았다.

## 원문과 추적 경로

원문은 커밋 `a44d945214dd0ab7a31abb9e990e2e4f95c499af`에 보존했다. 아래는 해당 커밋의 경로다.

| 자료 | 보존 커밋 안의 경로 | 고유 근거 |
| --- | --- | --- |
| A | `docs/superpowers/plans/2026-12-06-test-responsibility-consolidation.md` | 1차 축소, 대체 검증, 초기 부정 대조, 소스·인덱스 보존 |
| B | `docs/superpowers/specs/2026-12-06-boundary-oriented-tests-design.md` | 사용자 분류 원칙, 대안, fixture·runtime 설계 근거 |
| C | `docs/superpowers/plans/2026-12-06-boundary-oriented-tests.md` | Appendix A의 이전 통합 함수 48개별 이동·병합·대체 표, Appendix B의 unit→integration 이동표 |
| D | `docs/superpowers/plans/2026-12-06-boundary-oriented-tests-execution.md` | 최종 구조, 실행 job, marker 집합 감사, 교정과 12개 부정 대조 실패 |

함수별 이동표(Appendix A/B) 조회:

```bash
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:docs/superpowers/plans/2026-12-06-boundary-oriented-tests.md
```

## 1. 단계별 결과

숫자는 수집된 parameterized case 수다. 함수 수와 구분하며, 감소 자체를 목표로 삼지 않았다.

| 시점 | 전체 case | unit/component case | integration case | integration 함수 |
| --- | ---: | ---: | ---: | ---: |
| 1차 정리 전 | 210 | 79 | 131 | 57 |
| 1차 책임 통합 후 | 178 | 107 | 71 | 48 |
| 2차 경계 중심 재분류 후 | 190 | 114 | 76 | 51 |

1차는 integration 60개 감소·unit/component 28개 순증으로 전체 32개를 줄였다. 2차는 실제 연결 검증의 재분류와 보강으로 수가 달라졌다. 최종 구조는 **18모듈/114함수/190case**이며, unit 11모듈/63함수/114case, integration 7모듈/51함수/76case다.

### 1차: 중복 검증을 책임 소유 계층으로 이동

- Provider의 합성 boolean 조합 16개를 실제 `Effect × World` 조합 10개로 바꾸고 독립 기대 annotation을 유지했다. Factory tuple 동일성 대신 실제 provider 등록 계약을 확인했다.
- Catalog의 malformed/unavailable allowlist 6조건과 실패 후 복구, calendar의 잘못된 인자 11종·누락 필드 4종을 직접 검증했다. MCP에는 대표 거부·회복, endpoint 유지, 공개 예제 실행, 정수로 취급되는 실수 입력, 없는 날짜 결과를 남겼다.
- 실제 dispatch와 SQLite 행으로 예외·비유한 결과 6종을 검증하고 오류 duration `25 ns`를 고정했다. WAL과 UTF-8 바이트 수를 in-process에서 검사했다. DB 장애 주입은 첫 수락 응답의 commit을 기다린 뒤 경로를 바꾸도록 고쳐 준비 경쟁을 제거했다.
- Native/PythonSymbols 등록과 소스 조회 책임을 직접 component 검증으로 옮기되, 중복 이름에는 서로 다른 사용 가능한 symbol ID를 요구했다. 정확한 mutation, 경로 이탈 거부, replay/conflict/stale 및 optional provider 계약을 보존했다.
- 불변 시작 구성은 module session과 xdist group을 공유했다. 변경 가능한 registry는 각 테스트 전과 `finally`에서 복원했다. 사용하지 않는 일반 fixture 3개와 subprocess 오류 sentinel 분기를 삭제했으며, 대응하는 6개 실제 오류 class 검증은 남겼다.
- 실행 가능한 대체 검증이 없어 과거 benchmark re-export identity 테스트는 유지했다. Pyright 설정·실행 근거가 없으므로 타입 annotation으로 runtime 보장을 대체하지 않았다.

대체 검증을 먼저 통과시킨 뒤 subprocess 중복을 삭제했다. Registry/calendar 36개 통과 job은 `_kaijlNYElfH6Y0W1rwZEb5Ox6IXefTQ`, provider/execution/measurement 36개 통과 job은 `UufI6L5TvfvC3najHlEoHntnYIRnCEej`다. 독립 검토에서 빠진 default provider 기대값을 발견해 canonical calendar ID와 explicit-empty override를 추가했다. 최종 검토의 미해결 지적은 없었다.

### 2차: 기능과 실제 경계 계약으로 재분류

사용자의 두 원칙에 따라 도구 기능은 unit이, 명시된 실제 경계는 integration이 소유한다. 분류 기준은 assertion의 책임이며 속도·subprocess·임시 파일 여부가 아니다. 도메인 자산은 fixture로 제공하되 검증을 숨기거나 검증 대상 함수로 기대값을 재계산하지 않는다.

파일명만 바꾸는 도구 의존성과 모든 in-process 검사를 unit으로 부르는 문제를 해소했다. 기존 unit 경로는 유지하고 integration은 다음 경계로 나눴다. 모듈에 `Boundary`, `Real components`, `Fixture assets`, `Owns`를, 함수 docstring에 경계 요구사항을 명시했다.

| integration 모듈 (`tests/integration/` 기준) | 함수 | case | 소유 경계 |
| --- | ---: | ---: | --- |
| `test_mcp_catalog_boundary.py` | 13 | 25 | MCP adapter ↔ Catalog/dispatch |
| `test_catalog_reload_boundary.py` | 6 | 8 | operator allowlist 파일 ↔ live Catalog |
| `test_execution_observation_boundary.py` | 7 | 12 | catalog 이름 등록·실행 ↔ Measurement |
| `test_measurement_sqlite_boundary.py` | 9 | 9 | Measurement identity/writer/migration ↔ SQLite |
| `test_sqlite_engine_boundary.py` | 9 | 9 | sqlite_utils ↔ SQLite engine |
| `test_runtime_lifecycle_boundary.py` | 4 | 10 | 환경·실제 main 수명주기 ↔ 서버 구성·영속 기록 |
| `test_external_adapter_boundary.py` | 3 | 3 | provider adapter ↔ 설정된 실제 CLI/FFI engine |

## 2. 책임 이전에서 보존한 계약

48개 이전 함수의 정확한 대응은 자료 C의 Appendix A/B, 현재 함수별 요구사항은 참조 문서에서 확인한다.

| 이전 검증 영역 | 재구성한 소유권과 보존 조건 |
| --- | --- |
| Calendar·provider의 실제 Catalog 조합 | Calendar descriptor/schema·실제 handler로 canonical ID·alias·예제·ordinal `2.0`·11종 invalid/4종 missing을 검사한다. Provider는 descriptor·bound handler·공유 owner, registry unit/MCP는 중립 검색·권한·alias dispatch를 소유한다. |
| Symbol·Native·CLI·Trail·binding 기능 | 도구 public API unit으로 이동했다. Parent traversal/symlink 거부, 문법 실패 후 bytes, 거부된 request ID 재사용, receipt·Unicode diff·CRLF·마지막 개행 없음·범위 밖 bytes를 보존한다. Replay는 receipt/bytes/inode/mtime_ns, stale/conflict는 정확한 오류와 committed bytes를 확인한다. Stale은 새 request ID를 쓴다. |
| Read endpoint 권한 | 중립 writer의 read 호출에서 `access_denied`와 marker 불변, write 성공에서 marker 변경을 확인한다. 실제 Native read/write 등록은 provider unit이 소유한다. |
| 관측·이름 등록·조회 도구 | 실제 `build_server`의 canonical/legacy 이름 전달과 동일 tool ID·call-ID 이력을 검사한다. Query descriptor/callable은 unit, 관측 기대값은 직접 DB 조회·고정 UTF-8 bytes로 확인한다. Rename 후에도 과거 raw tid를 유지한다. |
| 관측 장애·영속화·SQLite | KeyError/ValidationError/RuntimeError/NaN/+Inf/-Inf의 persisted outcome/code/25 ns, blocked writer·기록 실패에도 결과 보존을 integration이 소유한다. WAL·identity/alias/rebind·reopen·first response·concurrent drain, v1 migration의 history/schema/FK와 실패 rollback을 보존한다. 순수 입력·transaction 사전조건은 sqlite_utils unit에 남겼다. |
| main close와 실제 종료 | 정상·예외 main close는 double을 쓰는 unit, pending queue drain은 bounded gate를 쓰는 Measurement–SQLite 경계, 종료 후 행 보존은 실제 `python -m utility_mcp.server`가 소유한다. Bootstrap close로 main을 대체하지 않는다. |
| Runtime 구성·발견 | Default/empty/symbol-root/rw-root의 endpoint 표면과 catalog visibility를 분리하고 독립 fixture ID를 사용한다. Child env merge·provider 격리를 유지한다. SDK `ClientSession.list_tools()`는 관측 0건, 애플리케이션 `list_tools`와 미등록 ID 실행은 요청/응답 2쌍이다. |
| Optional engine | CLI unit은 실행 seam의 고정 응답으로 실제 adapter·workspace 변경을 검사한다. Binding unit은 실제 parser를 유지한다. Integration은 설정된 실제 engine과 최소 read 교환을 소유한다. |

자산은 `tests/integration/fixtures/`에 모았다. 대체 검증 후 옛 integration 6모듈·bootstrap·unit migration 모듈을 제거했다. 문서·파일명은 상시 pytest 추가 없이 AST와 소스 검토로 확인했다.

## 3. 실제 실행 결과

당시 실행이며 이후 [설계 기준선](2026-12-07-design-baseline.md)의 측정과 구분한다. `pass/skip`과 marker 선택 제외 수를 따로 기록했다.

| 실행 단계 | Unit 결과 | Integration 결과 | Unit job / integration job |
| --- | --- | --- | --- |
| 1차 baseline | 70 pass, 9 skip, 131 deselected; 1.03s | 128 pass, 3 skip; 17.50s | `GDCNZqvckFHoeEkxcxBDMrpc2zDXD_ri` / `1OVTnfmrEP3etwAoLBvzr7am0sSgOKog` |
| 1차 완료 | 98 pass, 9 skip, 71 deselected; 1.16s | 68 pass, 3 skip; 11.47s | `GA2DYLulSh48YHAhdP3ZPwzejEITvHNx` / `vcOqJZKi3yy4pZarfJs1Uf24mq_mgWQU` |
| 2차 baseline | 98 pass, 9 skip, 71 deselected; 1.15s | 68 pass, 3 skip; 12.12s | `p8VjENGTY5J0Dt8DO9d1eKx9U_FPrVNl` / `egbFuIgGLB7t5zJIg5UUJPduNs4vp-g1` |
| 2차 완료 | 111 pass, 3 skip, 76 deselected; 1.19s | 73 pass, 3 skip; 5.83s | `U4jM3JJqUcumXQ21mRUS3Eh_UQeVBybq` / `CRfuEa68iNfM3-6GBqrYExf065ozyqfR` |

형제 테스트의 준비 상태에 의존하지 않는 선택도 실행했다. 1차 empty allowlist endpoint·registry reload execution·payload snapshot은 합계 3 pass/2.80s였다. 2차 runtime symbol-root, mutable registry execution, normalized key-error observation은 각각 단독으로 1 pass, 2.72s/2.83s/1.46s였다(세부 job은 자료 A/D).

Lint/format check는 두 단계 모두 exit 0이었다(세부 job은 자료 A/D). 2차 최종 결과는 완료된 출력과 실제 수치를 읽어 확인했다.

### Marker 집합 감사

2차 전체 실행의 임시 collection-only audit hook으로 marker 필터 전·후 node ID를 수집했다. 비교에는 xdist group suffix만 제거했다.

- 전체 190, unit 114, integration 76. 두 분류의 교집합은 공집합, 합집합은 전체이며 미분류 case는 없었다.
- Unit 수집과 integration worker 수집의 전체·unit·integration 집합이 각각 같았고 실제 선택 집합도 해당 분류와 일치했다.
- 관찰된 integration recipe 조건은 `integration and not packaging`이며 제외된 packaging case는 0이었다.
- ID를 정렬해 newline으로 연결하되 끝 newline 없이 SHA-256을 계산했다.

| 집합 | SHA-256 |
| --- | --- |
| unit | `22bdd001aaea0ca3984df2457b65c99499b4005baed5588158f74893b81b1ed8` |
| integration | `ca415757b43256561eaa883d43611e4f24de2ca2ee6897bf405677ced925ffbe` |

감사 hook은 전체 실행 후 제거했다. 이후 세 독립 사례와 lint/format은 hook 없이 실행했다. 최종 테스트/helper Python 파일은 28개였으며 결함 주입 hook은 남기지 않았다.

## 4. 독립 검토와 부정 대조

1차에는 scratch에서 assertion body에 대한 세 부정 대조를 실행해 **중복 symbol ID**, **UTF-8 bytes 대신 문자 수**, **default calendar provider 누락**을 거부함을 확인했다. 이는 아래 2차의 12개 실패와 별개다.

2차 독립 검토의 Important 지적 세 개는 한 교정 단계에서 처리했다. 고정 응답이 실제 요청 손실을 숨기지 않도록 CLI의 literal argv/stdin·decoded scan 설정·Trail 복사 bytes를 확인했다. Provider metadata만으로 입증하지 못하는 bound method 연결·공유 owner·schema·두 Symbol 조회 형식을 추가했다. READ/MUTATE에 한정되었던 closed-world guard를 다섯 Effect 전체로 확장하고 미호출 및 정상 실행 대조를 유지했다. 수정된 provider/adapter/registry unit은 최종 전체 실행 전에 60 pass/1.01s였다(`-e7s2iIgMCQqLfEQdiG4jcuBf-w8IQAf`).

관련 seam의 임시 결함을 탐지한 **의도된 실패 12개**다. Close 누락은 정상·예외 2개, 나머지는 각 1개다. 결함은 전체 정상 실행 전에 제거했다.

| 주입 결함 | 탐지한 단언 | 실패 수 | job 그룹 |
| --- | --- | ---: | --- |
| 거부된 stale edit가 bytes 훼손 | Committed bytes 보존 | 1 | N1 |
| 동일 replay가 다시 replacement 수행 | Inode 보존 | 1 | N1 |
| main이 정상·예외 종료에서 close 생략 | Run/close event 순서 | 2 | N1 |
| CLI rewrite 인자 유실 | 실제 literal request | 1 | N2 |
| CLI scan rule 변경 | Decoded inline configuration | 1 | N2 |
| Trail의 두 번째 입력 복사 생략 | 정확한 copied-file snapshot | 1 | N2 |
| Native writer에 reader 연결 | Bound handler identity | 1 | N2 |
| Symbol operation마다 다른 instance 사용 | 공유 owner | 1 | N2 |
| APPEND의 world guard 우회 | 필요한 `AccessDeniedError` 부재 | 1 | N2 |
| Read 거부 전에 writer 호출 | 거부 전 marker 변경 | 1 | N3 |
| Handler error를 success로 저장 | 실제 DB outcome | 1 | N3 |

N1=`dYdhaPs0Sm8L3aPv-tFuw76XBEq2EYUj`(unit 안전성 4개), N2=`pI0UZsl8a3W6Hk1v5Oo8zKUcmYlzFd4n`(검토 교정 6개), N3=`sGaiLlEKiORH5oV6Ga8kjIQVZjpxUxRB`(integration 2개)다. 초기 integration 대조 job `L-99K-uBC9VKsnw_-v8OikKvUCnDtsMt`는 임시 감사가 복합 marker를 인식하지 못해 **collection 전에 실패**했다. 계약 탐지 증거는 해당 시도가 아니라 수정 후 N3 결과다.

## 5. 당시 변경 범위와 검증 한계

두 재구성은 제품 동작 변경 없이 테스트·문서를 정리했다. 각 baseline의 제품 Python 16개 파일 버전과 staging을 보존했다. 아래 값은 당시 HEAD/index다.

| 단계 | 당시 HEAD | 보존한 index fingerprint |
| --- | --- | --- |
| 1차 | `764d15557dd4d128adebd470b47edb6b0697ab84` | `0df605ed256389e609701f7ebcaec8df2772b3c853b82674b1c7521d72b4a7bd` |
| 2차 | `e2cd9db2c0cecf4e350f11e8eac29a8e86686f9e` | `c1bd32f280915b2410979988d66793e0172b9bebf6e8f772e0b14a02980c396f` |

계획 중 HEAD가 이동했으나 검토한 테스트·설정·문서 17개 hash는 같았다. 진행 중인 Measurement migration과 calendar package 이동을 보존하도록 당시 허가된 checkout에서 작업했다. 옛 `tests/test_measurement_migration.py`의 working tree 파일은 삭제하고 index entry는 유지했으며 두 계약은 Measurement–SQLite 경계로 옮겼다. 동시 추가된 `docs/assets/test-boundaries.svg`와 링크도 보존했다. 두 재구성 자체는 stage/commit/push를 하지 않았고, 보존 커밋은 이후 기준선 보관이다.

Optional CLI unit 6개는 고정 응답으로 실행 가능해졌다. 최종 unit 3 skip은 SgPython parser 부재, integration 3 skip은 CLI/binding engine 미설정이다. 실제 engine 선택도 3 skip/1.51s였다(`a63lOTcKDJyhxMycJz5TOhRMPqRmo0b1`). 설정된 engine의 등록·교환 오류는 failure다. 실제 optional engine 호환성은 입증하지 못했다.

당시 connector는 등록 recipe만 제공하고 argv를 숨겼다. Integration의 병렬 실행은 출력으로 확인했다. **정확한 serial integration, collect-only CLI, ASV는 실행하지 않았다.** Marker는 위 집합 감사로 검증했다. `12.12s→5.83s`(integration), `1.15s→1.19s`(unit)는 책임·선택·skip 조건이 달라진 단일 진단 실행이며, 통제된 성능 비교·ASV 분포·속도 향상률을 뜻하지 않는다.
