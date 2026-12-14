# Utility-MCP 실험 재현

이 브랜치는 제품과 같은 소스에서 비교 실험을 실행하기 위한 독립 체크아웃이다. 제품에서 적용한 범위와 남은 질문은 [이전 이슈](https://github.com/ooMia/utility-mcp/issues/22)에 정리한다. 배포 입력은 제품 브랜치에서 관리한다.

## 한 번에 확인하기

Linux/WSL에서 uv와 Git을 준비하고, 로컬 터널에는 `tunnel-client`를 PATH에 둔다. 브라우저 로그인, 운영 프로필, Tunnel ID나 키를 사용하지 않는다. 아래 명령은 저장소 루트에서 실행한다.

```sh
uv sync --locked --group benchmark --group git-experimental
export FASTMCP_CHECK_FOR_UPDATES=off
.venv/bin/python -m pytest -q -rs tests lab/hmr/tests lab/performance/p5/tests \
  lab/performance/tunnel/tests lab/performance/rf01/test_admission.py \
  lab/performance/probes/test_rf01_native_trail_generation.py
run="local-$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -m lab.performance.tunnel smoke --run-id "$run"
.venv/bin/python -m lab.performance.tunnel capability --run-id "$run"
```

실제 CLI와 엔진도 검사하려면 `P5_LIVE=1`, `UTILITY_MCP_AST_GREP`, `UTILITY_MCP_TRAIL`을 [제품 검사 안내](../docs/reference/integration-tests.md)에 맞춰 설정한다. 과거 원자료를 요구하는 재생 검사는 비공개 아카이브가 없으면 건너뛴다. 새 측정과 코드 검사는 독립적으로 실행된다.

## 어떤 질문을 검증하는가

| 질문 | 절차 |
| --- | --- |
| 직접 stdio에서 저장 후 정상 응답까지 얼마나 걸리는가 | 깨끗한 커밋에서 `.venv/bin/python -m lab.performance.p5.runner`를 실행한다. [#17](https://github.com/ooMia/utility-mcp/issues/17)의 당시 수치와 현재 소스의 측정값을 구별한다. |
| 로컬 터널에서 교체 방식과 복구 결과가 어떻게 달라지는가 | `smoke` 이후 `capability`로 R0 즉시 전체 재시작, R1 검증 후 전체 재시작, R2 자식 교체, R3 검증 후 자식 교체, H0 카탈로그 교체를 확인한다. |
| 실제 코드 변경, 부하와 오류는 어떤 영향을 주는가 | 같은 실행 ID로 `feedback`, `provider`, `fault`, `load`를 차례로 실행하고 `report`로 집계한다. 새 환경이나 코드는 새 ID를 사용한다. |
| R3와 H0의 차이를 확증할 수 있는가 | 준비 조건을 충족한 실행에서만 `confirm`을 사용한다. 자식 교체가 불가능하면 `--without-child`로 R1과 H0만 보조 비교하고 R3는 보류한다. 표본의 종속성과 응답 귀속은 [#18](https://github.com/ooMia/utility-mcp/issues/18)을 참조한다. |
| 개별 작업의 성능이 달라졌는가 | `.venv/bin/python lab/performance/run_asv.py check`로 ASV 환경을 점검한다. 프로필과 고정 인자는 [작업 설정](../config.toml)에서 확인한다. |
| 동시성 제어의 비용은 얼마인가 | [RF-01](performance/rf01/)은 [#5](https://github.com/ooMia/utility-mcp/pull/5)에 근거해 실험에만 사용한다. |

전체 터널 반복은 `bash lab/performance/tunnel/serial.sh "$run"`으로 실행한다. 장시간 부하 실험이므로 짧은 검증과 구분한다. 로컬 Control Plane의 결과만으로 실제 호스트나 운영 서비스의 지연을 판단할 수 없다.

[제품 서버](../src/utility_mcp/server.py)는 v3로 기록한다. 과거 경계 비교를 위해 명시적으로 주입하는 v2 `Measurement`와 실험 이벤트 JSONL의 형식은 독립적이다. 생성물은 `lab/performance/runs/`, `lab/performance/.asv/`, `lab/performance/archive/runs/` 등에 로컬로 보존한다. 공개할 때는 조건, 표본 수, 실패, 한계와 재현 명령만 요약한다.
