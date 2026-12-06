# Benchmarks

성능 측정 방법과 활성 suite를 둔다. `integration_tests.py`와 `sqlite_writer.py`를 ASV가 발견한다.
ASV 설정은 [관심사 설정](../asv.conf.jsonc)에 있으며 별도 도구 이름 디렉터리를 만들지 않는다.

## 검증 실행

저장소 루트에서 실행한다. 일반 제품 환경은 `uv sync --locked`로 준비하며 ASV를 설치하지 않는다.

```bash
uv run --locked --group benchmark asv check --config lab/performance/asv.conf.jsonc
uv run --locked --group benchmark asv run --config lab/performance/asv.conf.jsonc \
    --quick --dry-run --show-stderr --machine Windows 'HEAD^!'
# 같은 명령을 다시 실행하여 이미 설치한 commit의 checkout 재사용 경로도 검증한다.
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
이전 `lab/env/`는 이동·재사용하지 않고 보존했다. 새 환경은 새 경로에서 cold build한다.
이전 결과·검증 코드 복구 경로는 [성능 아카이브 인덱스](../archive/README.md)에 있다.
`--dry-run`은 정식 결과를 기록하지 않는다. discovery metadata는 다시 생성될 수 있다.

새 정식 측정은 이번 범위에서 실행하지 않는다. 실행 전 고유 run ID의 별도 config/results 경로,
소스·lock·기존 결과 snapshot, machine/FS/선택 node ID 기록, overwrite 부재를 검토한다.
기존 결과 경로에 무조건 `--record-samples`로 재실행하지 않는다.
