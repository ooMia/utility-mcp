# 통합 테스트 실행 시간 벤치마크

> 과거 측정 기록입니다. 아래 결과와 테스트 구성은 2026-12-06 당시 실행에 해당하며, 이 문서 이동 과정에서 재측정하지 않았습니다. 현재 통합 테스트 선택과의 비교에는 workload 확인이 필요합니다.

2026-12-06 KST · Utility MCP · WSL2

## 제품 코드 버전을 확인한 재측정

전체 통합 테스트 중앙값은 **20.06초에서 18.57초로 1.49초(7.4%) 단축**됐다. 변경 후 세 실행 모두 변경 전 최소값(19.97초)보다 빨랐다. 각 실행에서 128개 통과, 3개 건너뜀으로 결과가 일치했다.

같은 WSL 테스트 작업으로 기존 테스트(A)를 세 번 실행하고 fixture 재사용을 적용한 테스트(B)를 세 번 실행했다. 여섯 실행 각각의 전후에 `src/utility_mcp/measurement.py` 파일 버전 `73f280761dc117ce56a4a75f27468e83d306a289d7a6a88f214e11e70bb48cb5`를 확인했다. `tests/integration/test_measurement.py`는 A에서 `a04d57b14edf0f6cf51954c111668233f2e6057ed91bffa7b4bba236c8cd89b1`, B에서 `0c77184d9c4ee02adee462edf807625806131d783994bd17e4c98d5fb869c6ad`였다. 단계별 소요 시간과 호스트 부하는 수집하지 않았다.

| 테스트 | 회차 | pytest 요약 | 작업 경과(초) | 종료 코드 | 제품 파일 버전 | 요청 ID |
| --- | --- | --- | ---: | ---: | --- | --- |
| A | 1 | 128 passed, 3 skipped in 20.20s | 20.589 | 0 | 일치 | `testspeed-20261206-controlled-A-1` |
| A | 2 | 128 passed, 3 skipped in 19.97s | 20.353 | 0 | 일치 | `testspeed-20261206-controlled-A-2` |
| A | 3 | 128 passed, 3 skipped in 20.06s | 20.446 | 0 | 일치 | `testspeed-20261206-controlled-A-3` |
| B | 1 | 128 passed, 3 skipped in 18.57s | 18.947 | 0 | 일치 | `testspeed-20261206-controlled-B-1` |
| B | 2 | 128 passed, 3 skipped in 18.86s | 19.227 | 0 | 일치 | `testspeed-20261206-controlled-B-2` |
| B | 3 | 128 passed, 3 skipped in 18.39s | 18.763 | 0 | 일치 | `testspeed-20261206-controlled-B-3` |

## 초기 관측과 비교 한계

초기 측정 구간 중 제품 코드 `src/utility_mcp/measurement.py`가 별도로 변경됐다. 아래 수치는 당시 관측값이며 테스트 변경만의 효과를 추정하는 데 사용할 수 없다.

| 범위 | 변경 전 중앙값 | 변경 후 중앙값 | 변화 |
| --- | ---: | ---: | --- |
| 전체 통합 테스트 | 19.18초 | 17.15초 | 2.03초 단축 (10.6%) |
| 계측 이력 테스트 3개 | 2.76초 | 2.72초 | 0.04초 단축 (1.4%, 반복 편차 이내) |

전체 실행은 변경 전후 모두 128개 통과, 3개 건너뜀으로 끝났다. 전체 변경 후 세 실행이 모두 변경 전 최소값인 18.09초보다 빨랐다. 한 WSL2 환경에서 변경 전과 후를 순차 측정했다. 반복마다 시스템 부하를 통제하거나 pytest 단계별 시간을 수집하지 않았으므로, 관측한 차이를 다른 환경에 일반화하거나 subprocess 시작 시간으로 전부 귀속할 수 없다.

## 변경

호출 식별·결과, 직렬화 크기, 소요 시간은 같은 달력 호출 이력에서 서로 다른 필드를 검증한다. 이 세 테스트의 STDIO 서버 초기화, 요청 실행, SQLite 기록 대기, 이력 조회를 모듈 내 한 번으로 줄였다. 서버를 닫은 뒤 각 테스트에 이력 복사본을 전달한다. `--dist=loadgroup`에서는 세 테스트를 같은 워커에 배치한다. 별칭 호환성은 함수 범위 세션 하나에서 정규 이름과 별칭을 모두 호출해 계속 검사한다.

## 측정 조건

- 브랜치 `main`, HEAD `764d15557dd4d128adebd470b47edb6b0697ab84`. 기존 staged 리팩터링과 untracked `config.toml`을 포함한 작업 트리에서 실행했다. 두 측정 구간 사이에 `tests/integration/test_measurement.py`를 변경했다.
- 같은 WSL `integration` 테스트 작업을 순차 호출했다. 전체는 `all_tests=true` (`tests`), 선택 범위는 아래 세 node ID다. 출력에서 xdist 실행을 확인했다. 작업 인터페이스는 실제 pytest 인자, 활성 인터프리터 패치 버전, wheel 출처를 표시하지 않는다. 저장소 인터프리터 선언은 `3.15+freethreaded`다.
- 비교 기준은 pytest 출력의 경과 시간이다. 작업 경과는 작업 시작·종료 시각 차이다.
- 파일 버전 `test_measurement.py` 변경 전 `a04d57b14edf0f6cf51954c111668233f2e6057ed91bffa7b4bba236c8cd89b1`, 변경 후 `0c77184d9c4ee02adee462edf807625806131d783994bd17e4c98d5fb869c6ad`.
- 파일 버전 `uv.lock` `dd18c2294e3b01299d3411430a436e403ccc08ab550f6d3ebf641cb1e406d6fb`, `pyproject.toml` `0477a68934f0ad63a3585db978b87979512095c9995f70645f3642b06e44e6aa`, `tests/integration/conftest.py` `95bc6893ad981f5c04304e7626a79d7c86b49b5d9f28bf504c345e41fdd9d5fc`, `tests/integration/client_helpers.py` `fb6bae0ebc793d4fb102bc40bc595394026dbef3d7731c6ee14c43bc3b8c02fc`.

- `tests/integration/test_measurement.py::test_measurement_records_call_identity_and_outcome`
- `tests/integration/test_measurement.py::test_measurement_records_serialized_payload_sizes`
- `tests/integration/test_measurement.py::test_measurement_records_nonnegative_duration`

## 실행별 결과

| 범위 | 회차 | pytest 요약 | 작업 경과(초) | 종료 코드 | 요청 ID |
| --- | --- | --- | ---: | ---: | --- |
| 전체 | 변경 전 1 | 128 passed, 3 skipped in 19.68s | 20.097 | 0 | `testspeed-baseline-20261206-a` |
| 전체 | 변경 전 2 | 128 passed, 3 skipped in 18.09s | 18.472 | 0 | `testspeed-20261206-full-b` |
| 전체 | 변경 전 3 | 128 passed, 3 skipped in 19.18s | 19.569 | 0 | `testspeed-20261206-full-c` |
| 전체 | 변경 후 1 | 128 passed, 3 skipped in 17.15s | 17.540 | 0 | `testspeed-20261206-post-full-a` |
| 전체 | 변경 후 2 | 128 passed, 3 skipped in 17.31s | 17.725 | 0 | `testspeed-20261206-post-full-b` |
| 전체 | 변경 후 3 | 128 passed, 3 skipped in 17.09s | 17.497 | 0 | `testspeed-20261206-post-full-c` |
| 선택 | 변경 전 1 | 3 passed in 2.68s | 3.739 | 0 | `testspeed-20261206-target-a` |
| 선택 | 변경 전 2 | 3 passed in 2.96s | 4.065 | 0 | `testspeed-20261206-target-b` |
| 선택 | 변경 전 3 | 3 passed in 2.76s | 3.925 | 0 | `testspeed-20261206-target-c` |
| 선택 | 변경 후 1 | 3 passed in 2.65s | 3.780 | 0 | `testspeed-20261206-post-target-a` |
| 선택 | 변경 후 2 | 3 passed in 3.21s | 4.336 | 0 | `testspeed-20261206-post-target-b` |
| 선택 | 변경 후 3 | 3 passed in 2.72s | 3.844 | 0 | `testspeed-20261206-post-target-c` |

초기 측정 직후 린트는 통과했고, 전체 포맷 검사는 `src/utility_mcp/measurement.py`의 SQL 상수 줄바꿈을 보고했다. 재측정 후에는 린트와 전체 포맷 검사 모두 통과했다.

## 원본 출처

이동 전 보고서는 다음 커밋에서 복구할 수 있다.

```bash
git show a44d945214dd0ab7a31abb9e990e2e4f95c499af:lab/performance/integration-test-timing-2026-12-06.md
```
