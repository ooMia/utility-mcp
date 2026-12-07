# Benchmarks

성능 측정 방법과 활성 ASV suite를 둔다.
ASV 설정은 [관심사 설정](../asv.conf.jsonc)에 있으며 별도 도구 이름 디렉터리를 만들지 않는다.

| Suite | 측정 대상 |
| --- | --- |
| `git_workloads.py` | git-text-v1, pygit2/CLI equivalent operations and reset-inclusive stage/E2E |
| `integration_tests.py` | 대상 commit의 pytest 설정과 `integration` marker로 선택한 테스트 |
| `sqlite_writer.py` | SQLite writer 처리량과 기록 동작 |
| `catalog_reads.py` | provider 직접 읽기와 catalog를 거친 읽기 |
| `verify_structure.py` | Version-bound verification B01/B02/B03, 4/64/256 KiB |
| `independent_rw.py` | Native·Trail·ast-grep CLI/Python의 지원 작업과 setup·rebuild 비용 |

과거 측정의 환경·원시 파일 해시·재현 명령은 [dispatch/provider 보고서](../reports/2026-12-06-dispatch-scheduling.md),
통합 테스트 fixture 변경 관측은 [통합 테스트 시간 보고서](../reports/2026-12-06-integration-test-timing.md)에 있다.

## 검증 실행

저장소 루트에서 실행한다. 일반 제품 환경은 `uv sync --locked`로 준비하며 ASV를 설치하지 않는다.

```bash
uv run --locked --group benchmark asv check --config lab/performance/asv.conf.jsonc
uv run --locked --group benchmark asv run --config lab/performance/asv.conf.jsonc \
    --quick --dry-run --show-stderr --machine Windows 'HEAD^!'
# 설치한 commit의 checkout 재사용을 검증할 때 같은 명령을 다시 실행한다.
```

ASV 0.6.6 CLI는 명시적 config의 디렉터리로 cwd를 변경한다. 따라서 `repo`는 `../..`,
`benchmark_dir`은 `benchmarks`, 생성 경로는 `.asv/env`, `.asv/results`, `.asv/html`이다.
설치 소스 `asv.main.main`과 [공식 문서](https://asv.readthedocs.io/en/v0.6.6/using.html)를 대조했다.

제품 wheel은 대상 commit에서 `python -m pip wheel --no-deps`로 빌드하고,
`python -m pip install --no-deps --force-reinstall` 및 `python -m pip check`를 통과해야 한다.
Matrix는 직접 의존성을 고정하며 전이 의존성 전체에 대한 lock 재현은 보장하지 않는다.

통합 suite는 `ASV_COMMIT`, checkout HEAD/clean 상태, `sys.prefix`, 설치된 패키지 위치를 검사한다.
`ASV_BUILD_DIR`이 생략되는 0.6.6 재실행은 `ASV_ENV_DIR/project`로 처리한다.
pytest는 대상 commit의 testpaths와 `integration` marker를 사용한다.
marker/testpaths 도입 전 과거 commit은 자동 fallback하지 않는다. 별도 호환 suite/config 검토가 필요하다.

## 생성 데이터와 보존

`.asv/` 전체는 단일 ignore 규칙으로 제외한다. env/html/cache는 재생성 가능하지만 results는 그렇지 않다.
새 환경은 새 경로에서 cold build한다. 과거 환경·결과·검증 코드의 보존 범위와 복구 경로는
[성능 아카이브 인덱스](../archive/README.md)에 있다.
`--dry-run`은 정식 결과를 기록하지 않는다. discovery metadata는 다시 생성될 수 있다.

정식 측정 전 고유 run ID의 별도 config/results 경로,
소스·lock·기존 결과 snapshot, machine/FS/선택 node ID 기록, overwrite 부재를 검토한다.
기존 결과 경로에 무조건 `--record-samples`로 재실행하지 않는다.

## Integration workload 변경

경계 기반 재분류 후 `integration` marker에는 MCP stdio뿐 아니라 실제 execution–Measurement,
Measurement–SQLite, sqlite_utils–SQLite 연결도 포함된다. 도구별 계산·편집 기능은 unit으로 이동했다.
기존 stdio 전용 suite의 실행 시간·setup/call/teardown 분포와 새 선택을 동일 workload로 취급하지 않는다.
비교 결과에는 선택된 node ID, marker, optional engine 설정, serial/xdist 실행 조건을 함께 기록한다.
테스트 구조 변경만으로 ASV 성능 개선이나 같은 작업의 속도 향상을 주장하지 않는다.
