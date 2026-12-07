# Performance

제품 동작과 정확성을 유지하면서 실행 시간과 SQLite writer 처리량을 관찰한다.

- [Benchmarks](benchmarks/README.md): 활성 ASV suite와 실행 방법.
- [Dispatch scheduling 보고서](reports/2026-12-06-dispatch-scheduling.md): 2026-12-06 mixed/split endpoint와 inline/thread 측정, 정확성 검증, provider 실험 조건.
- [통합 테스트 실행 시간 보고서](reports/2026-12-06-integration-test-timing.md): 2026-12-06 fixture 재사용 전후 측정과 비교 한계.
- [아카이브 인덱스](archive/README.md): 과거 SQLite·pytest 실험, R00–R03 검증, ASV snapshot 및 원격 복구 근거.

ASV 설정은 이 관심사의 `asv.conf.jsonc`에 둔다. suite discovery는 `benchmarks/`만 사용한다.
과거 실험 증거와 검증 코드는 암호화 아카이브에서 복원할 수 있다.
`reports/`는 측정 당시의 결과와 제약을 보존한다. 보고서의 환경·테스트 수·원시 파일 경로는
현재 실행 환경이나 결과 파일의 존재를 보장하지 않는다.

## 측정 정책

제품 commit, dirty suite의 파일 해시, lock, interpreter, 설치 wheel 출처, OS·파일시스템,
선택된 pytest node ID, 실행 명령 및 종료 상태를 함께 보존한다. 원시 결과는 비재생성 데이터다.
정식 측정 전 기존 결과와 대응 소스/config/lock을 별도 snapshot하고 해시를 대조한다.

`Windows`는 기존 machine label이며 실제 측정 OS는 WSL2 Linux다.
과거 CSV와 ASV는 측정 경계·파일시스템·의존성이 달라 직접 성능 비교하지 않는다.
SQLite `track_*`는 조건당 값 하나이며 반복 분포를 제공하지 않는다.
SQLite 임시 DB의 파일시스템은 실행 환경의 임시 디렉터리에 의존한다.
성능 비교는 같은 workload와 측정 경계에서 수행하고 정확성 검증을 함께 기록한다.

## WSL MCP 실행

서버를 재시작한 뒤 `list_project_tasks`에서 작업이 준비됐는지 확인하고
`start_project_task`에 표의 이름과 실행별 `request_id`를 전달한다.
ASV 작업의 `kind = "lint"`는 MCP의 고정 argv 실행 분류다.
각 작업은 저장소 루트에서 아래 명령에 해당하는 프로필을 실행한다.

```sh
uv run --locked --group benchmark python lab/performance/run_asv.py baseline-smoke
```

| MCP 작업 | 제품 소스 | 선택 범위 |
| --- | --- | --- |
| `asv_check` | 실행 시작 시점의 HEAD | 전체 suite import 및 환경 검사 |
| `asv_baseline_smoke`, `asv_baseline` | `71c835aa0414efe40afdcf46525e9a1cd17a72ee` | `sqlite_writer\|catalog_reads\|integration_tests` |
| `asv_sdk_baseline_smoke`, `asv_sdk_baseline` | 같은 기준 SHA | `observation_writer.SDKRequests` |
| `asv_target_smoke`, `asv_target` | 실행 시작 시점의 HEAD | `observation_writer.CompletedWriter\|request_payloads\|observation_query\|integration_tests` |
| `asv_sdk_target_smoke`, `asv_sdk_target` | 실행 시작 시점의 HEAD | `observation_writer.SDKRequests` |

runner는 잠금된 benchmark 그룹의 Python으로 `asv machine --yes`를 실행한 뒤
`asv check` 또는 `asv run`을 호출한다. `run`은 전체 SHA에 `^!`를 붙인
범위와 `--no-pull`을 사용한다. 정식 실행은 `--record-samples --show-stderr`를 사용한다.
smoke의 `--quick --dry-run --show-stderr`는 suite 실행 확인용이며 정식 측정값을 기록하지 않는다.
선택한 suite가 없거나 실행에 실패하면 해당 종료 상태를 보존한다. 정식 target은 추적되는
제품 입력에 수정이 있으면 중단한다. 제품 checkout과 현재 harness HEAD 및 변경 상태는
manifest에 각각 기록한다. SDK와 v3 작업은 suite 추가에 앞서 등록한다.
W00.1은 현재 suite의 `asv_check`, `asv_baseline_smoke`, `asv_baseline`을 사용한다.
v3 suite가 추가되기 전 target 선택식은 `integration_tests`만 실행하고도 성공할 수 있다.
프로필의 범위를 확인하려면 결과의 benchmark 이름과 파라미터를 실제 선택과 대조한다.

실행마다 `.asv/runs/<run-id>/`에 새 ASV 환경과 결과를 만든다. runner는 suite 파일과
필요한 데이터 파일을 이 실행의 `snapshot/`에 복사하고 임시 설정의 `benchmark_dir`를
그 사본으로 지정한다. manifest에 suite 원본 경로, 실행에 사용한 사본 경로와 파일 해시를
기록한다. 원래 설정 옆에 생성한 임시 설정은 실행이 끝날 때 제거하며 정확한 사본은
`results/trial-config.json`에 남긴다.
종료 후 `archive/runs/<run-id>/`에 결과, 명령별 stdout 및 stderr, manifest,
harness/config/lock 사본과 읽을 수 있는 ASV 환경 메타데이터를 보존한다.
`manifest.json`의 `host`는 runner 환경이고, `results/asv-environments.json`은 ASV가
만든 인터프리터의 설치 목록과 출처다. 검증한 체크섬을 원자적으로 게시한 뒤 archive의 `manifest.json`을 마지막에 게시한다.
두 파일이 있고 체크섬이 일치하면 복사 검증을 완료한 archive다.
원시 실행 디렉터리에는 설치 환경도 남는다. 서버가 프로세스를 강제 종료하면 마지막으로
기록된 manifest와 로그를 실행 디렉터리에서 확인한다.

`integration_collect` 및 `integration_durations`는 별도 pytest 작업이다.
`all_tests = true`로 실행하면 둘 다 `tests`를 `-n 0 -m integration`으로 선택한다.
전자는 node ID를 수집하고 후자는 전체 pytest duration을 기록한다.

이 작업을 추가할 때 사용 중이던 MCP에는 이전 설정이 로드되어 있었다.
새 작업 등록 확인, ASV 환경 검사 및 측정은 서버 재시작 이후 수행한다.
