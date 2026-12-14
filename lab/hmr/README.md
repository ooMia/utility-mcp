# P5 · 격리된 stdio 실험

[실행 계획](../../docs/superpowers/plans/2026-12-13-local-dev-feedback-hmr-poc.md) · [결과](../performance/reports/2026-12-13-p5-development-feedback.md)

기준 d8c742c의 lock을 사용한 WSL 환경에서 저장소 루트 기준으로 실행한다.

```sh
uv sync --locked
.venv/bin/python -m pytest -q lab/hmr/tests lab/performance/p5/tests
.venv/bin/python -m lab.performance.p5.runner
.venv/bin/python -m lab.performance.p5.analysis
.venv/bin/python -m lab.performance.p5.verification
```

runner는 82개의 시도를 순서대로 수행한다. 각 시도를 lab/performance/runs/p5-pilot.jsonl에 append한다. 분석은 기본으로 마지막 배치를 선택하며 첫 인자로 batch ID를 지정할 수 있다. 미완성 배치는 거부한다. 프로세스 종료 코드에 더해 failures, unusable, 표본 수와 probe를 확인한다. verification은 별도 파일에 pytest 결과를 보존한다. 두 측정기를 동시에 실행하지 않는다.

## 통제 조건

- JSON-RPC 클라이언트가 stdio를 직접 소유한다. MCP 2025-11-25 초기화 요청을 전송하고 실제 선택된 버전을 기록한다. 네 공개 endpoint는 고정한다.
- 후보 파일은 고정된 fixture 종류와 임의 응답 식별자만 받는다. 로더는 신뢰된 Python fixture를 매번 별도 모듈로 로드한다. 설정으로 실행 경로나 권한을 지정할 수 없다. 개발자가 임의로 편집한 외부 모듈의 안전한 로딩은 이 실험의 범위 밖이다.
- 서버는 계측에 필요한 이름을 미리 등록한다. 이것은 Catalog에 handler를 추가하지 않는다. 각 자식은 별도 DB를 사용한다. SQLite 저장 행 수와 클라이언트의 완료 응답 수를 종료 후 비교한다.
- HMR은 로컬 파일 명령을 5ms마다 확인한다. 클라이언트가 승인 응답을 기다린 뒤 조회한다. 파일 감시 자동화나 공개 목록 변경 알림의 비용은 측정하지 않는다.
- 재시작은 같은 fixture를 새 프로세스에서 로드한다. 사전 검증은 드라이버가 같은 Manager를 먼저 구성한다. 검증된 파일을 제3자가 변경할 수 없는 임시 디렉터리를 전제로 한다.
- probes는 독립적으로 요청을 예약한 별도 실행이다. 연결이 닫혀 전송할 수 없는 슬롯도 실패로 센다. 슬롯 합계는 정확한 중단 시간이 아니다. 100ms 미만의 중단은 놓칠 수 있다.
