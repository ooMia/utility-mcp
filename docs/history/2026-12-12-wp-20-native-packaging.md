# WP-20 / A03 네이티브 의존성 및 배포 검증

2026-12-12 (Asia/Seoul), 기준 `e3bae9ac514f27c2ec63b482604cf39f5621a51f`.
WSL2 Linux x86-64, glibc 2.43, CPython 3.15.2 free-threaded, uv 0.13.8.
기준 커밋의 `git archive`에서 제품을 빌드했다. Python 실행 파일은 공용으로
사용하고, `locked-tests`, `native-clean`, `wheel-clean`, `sdist-clean`은
각각 새 가상환경으로 만들었다. 산출물 프로브는 소스 트리 밖에서 `python -I`로
실행했다. uv와 Cargo 캐시는 전용 임시 디렉터리로 복사했다.

## 네이티브 빌드 및 테스트

`uv.lock`의 ast-grep-py 0.51.3에는 이 플랫폼의 `cp315t` wheel이 없다.
PyPI sdist를 받은 뒤 `sha256sum -c`로 lock의 해시를 확인했다. 비어 있는
`CARGO_TARGET_DIR`과 오프라인 의존성 캐시로
`uv build --offline --wheel --python "$PY" --out-dir "$NATIVE_DIST" "$AST_SDIST"`를
실행했다. Rust 1.100.1, Cargo 1.100.1, GCC 15.2.0 및 maturin 1.16.0을
사용했다. 빌드는 exit 0이며 PyO3 deprecation 경고 2건이 있었다.

| 검증 | 명령과 결과 |
| --- | --- |
| 네이티브 설치 | `uv venv` 후 `uv pip install --offline --require-hashes -r "$NATIVE_REQ"`로 새 wheel 설치. 설치된 `.so`가 wheel 안의 파일과 바이트 단위로 일치. `uv pip check` 및 프로브 exit 0 |
| 실제 검색 및 ABI | `SgRoot`가 `answer = 42`를 찾아 `$VALUE`로 `42`를 반환. `Py_GIL_DISABLED=1`, GIL 강제 옵션 없음, import 전·직후·query 후 모두 `false`. 태그 `cp315-cp315t-linux_x86_64`, SOABI `cpython-315t-x86_64-linux-gnu`, 확장 접미사 `.cpython-315t-x86_64-linux-gnu.so` |
| 잠금 환경 테스트 | 별도 가상환경에서 `uv sync --offline --locked` 및 `python -I -m pytest -p no:cacheprovider -q -s tests/test_sg_python_dependency.py` 각각 exit 0. 4 passed, skip 0. 이 실행은 캐시된 네이티브 wheel을 사용 |

## 제품 wheel 및 sdist

`uv build --offline --python "$PY" --out-dir "$DIST"`가 제품 sdist와
그 소스에서 만든 wheel을 생성했다(exit 0). 두 제품 환경은 설치 전
`utility_mcp`와 `ast_grep_py`의 import 대상이 없음을 확인했다.
각각 `uv sync --offline --locked --no-dev --no-install-project`로 런타임
의존성을 채우고, 하나의 로컬 아카이브 URL과 해시를 지정해
`uv pip install --offline --no-deps --require-hashes -r "$ARTIFACT_REQ"`를 실행했다.
sdist 환경은 설치 시 해당 아카이브에서 wheel을 새로 빌드했다.

| 환경 | 설치 및 실행 결과 |
| --- | --- |
| `wheel-clean` | wheel 설치 및 `uv pip check` exit 0, 64개 패키지. 설치 출처는 로컬 `.whl`. 인메모리 MCP에서 `exec_read_tool`로 `fs.read.sgpy.query`를 호출해 `answer = 42` 반환 |
| `sdist-clean` | sdist에서 빌드·설치 및 `uv pip check` exit 0, 64개 패키지. 설치 출처는 로컬 `.tar.gz`. 동일 MCP 호출로 `answer = 42` 반환 |

두 환경의 `utility-mcp` 0.1.0은 각 환경의 `site-packages`에서 로드됐다.
잠금에 따라 설치한 ast-grep-py 0.51.3도 같은 검색, ABI, GIL 프로브를 통과했다.
인메모리 프로브는 양쪽에서 exit 0이었다. 승인된 WSL 실행 경로에서 각 venv의
`bin/utility-mcp`를 띄운 직접 JSON-RPC 프로브도 모두 exit 0이었다.
`initialize`(MCP 2025-11-25), `tools/list`, `tools/call`을 거쳐
`fs.read.sgpy.query`의 `assignment` 노드 `answer = 42`를 확인했고,
stdin을 닫은 뒤 두 서버의 종료 코드가 0임을 확인했다.

샌드박스 안에서 빈 계측 설정은 기본 SQLite 경로로 이어져 서버가 exit 1이었다.
각 환경에 쓰기 가능한 `UTILITY_MCP_MEASUREMENT_FILE`을 지정한 뒤에도 MCP SDK
프로브 양쪽이 `initialize`에서 25초 timeout(exit 1)됐다. wheel의 직접
JSON-RPC 프로브도 샌드박스에서 12초 timeout(exit 1)됐다. 위의 성공 결과는
같은 wheel 프로브와 sdist 프로브를 승인된 실행 경로에서 확인한 것이다.

초기 다운로드는 샌드박스 DNS에서 실패(curl exit 6)했고, 승인된 공개 아카이브
다운로드는 exit 0이었다. 잠금에서 export한 requirements를 오프라인
`uv pip install`로 한 번에 설치하는 시도는 `pygit2==1.21.0` 해석에서
실패(exit 1)해, 위의 잠금 sync 경로로 재검증했다. 전체 테스트 모음은
검증 범위에서 제외했다. 원시 로그와 산출물은 Git에 추가하지 않았다.

| 산출물 | SHA-256 |
| --- | --- |
| `ast_grep_py-0.51.3.tar.gz` | `3cb69eaef05739cff7e220a4c630cb2872ef201fc8413bce702f3be670e827e9` |
| 새 `ast_grep_py-0.51.3-cp315-cp315t-linux_x86_64.whl` | `51adfe12b5ed2b9ac040776931832bb8b12503eb5f83ad1e690e36132cbf1688` |
| 새 wheel에서 설치한 네이티브 `.so` | `3b500d3f2751e3bdd0a9e0f348078334690068c9134b32cdfbdb33c554d7998c` |
| `utility_mcp-0.1.0-py3-none-any.whl` | `11c15e8248cdae26745888a4ef079edd48ba2361d876bf87760a9dbd3af4c73b` |
| `utility_mcp-0.1.0.tar.gz` | `39b3fbae3ab4cb9e85fec9cf33171585fac62d391159548e534e27c89404b27b` |
