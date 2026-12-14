# P5 · 로컬 터널 실험

WSL Linux, Python 3.15t 잠금 환경과 PATH의 tunnel-client 0.0.21에서 검증한다. 저장소 루트에서 실행한다. 운영 터널과 설정 파일을 사용하지 않는다. 별도 작업 트리에서 동일한 run ID에 한 번에 하나의 실행기만 사용한다.

```sh
uv sync --locked
export PATH="$PWD/.venv/bin:$PATH"
set -e
for phase in smoke capability feedback provider fault load confirm report
do
    python -m lab.performance.tunnel "$phase" --run-id my-run
done
```

원자료는 Git이 무시하는 `lab/performance/runs/tunnel/my-run/`에 남는다. 동일 명령은 같은 manifest의 완료 trial과 부하 case를 재사용한다. 조건이 바뀌면 새 run ID로 시작한다. 실패 증거를 덮어쓰지 않는다. report는 진행 중에도 완료 블록을 summary.json과 report.md로 집계한다. 수집이 끝난 후 전체 디렉터리를 보존한다. 디스크 공간과 WSL 수면을 확인한다.

## 측정 경계

- L1은 기존 P5의 직접 stdio다. L2는 loopback HTTP, 로컬 Control Plane, 설치된 실제 Go tunnel-client, stdio 자식으로 이어진다. L2 자식에는 정상 EOF 제어를 위한 입력 중계 스레드가 추가된다. L1과 L2 차이에 이 비용도 포함된다.
- R0/R1은 proxy 전체를 교체한다. R2/R3은 마지막 응답 후 LAB 자식에 SIGUSR1을 보내 내부 stdin을 닫는다. 새 PID와 재초기화가 필요하다. 강제 종료는 별도 장애 실험으로 제한한다. R1/R3은 먼저 후보를 검증한다. H0는 동일 자식에서 카탈로그를 교체한다.
- capability의 R2/R3 add는 재초기화 전 tools/list에 HTTP 409를 기대한다. 이 비용은 일반 feedback에서 제외한다. 자식 교체가 지원되지 않으면 원인을 보존하고 별도 run ID로 capability부터 provider, fault, load에 --without-child를 붙여 실행한다. confirm을 생략하고 R1/H0만 비교한다.
- 기본 30블록에서 L1 450건, L2 750건을 수행한다. provider는 별도 750건이다. 실제 달력 모듈 사본과 실험용 보조 모듈을 새 네임스페이스에서 읽는다. 검증 가능한 변형만 허용한다. 저장소 소스와 운영 서버는 바꾸지 않는다.
- times는 동일 머신의 monotonic ns다. activation은 자식 시작 이벤트 또는 HMR 게시 응답까지다. HMR은 후보 검증을 포함하며 별도 handshake가 없다. 오류 결과는 수정본 저장부터의 시간을 사용한다. R2는 자동 재시작이 수정 전에 진행될 수도 있다. 요청별 서버 시간을 직접 연결하지 못하므로 경계별 백분위수 차이를 순수 전송 비용으로 해석하지 않는다.
- load는 72개 조건을 3회씩 직렬 수행한다. 1 KiB 문자열 인자에 JSON 봉투가 추가된다. 5초 예열 후 30초 동안 closed-loop로 측정한다. CPU 시간과 RSS는 Linux /proc에서 1초 간격으로 관찰한다. p99는 각 실행의 성공 표본이 10,000건 이상일 때만 계산한다.
- fault는 100ms 간격 호출, 1,000회 교체, 지연 응답, 진입 후 응답 수신 취소, 자식 강제 종료, 128건의 제한된 요청 폭주를 별도로 실행한다. 수신 취소는 실제 네트워크 패킷 손실을 재현하지 않는다. 폭주로 큐가 포화됐는지는 queues 관측을 확인한다. 클라이언트 수신 수와 DB 행 수의 차이가 곧바로 서버 유실을 뜻하지 않는다.
- 확증은 별도 300블록으로 각 블록에 시나리오당 R3/H0 한 쌍을 배치한다. 탐색 데이터는 합산하지 않는다. 탐색 시나리오별 대응 차이의 최대 1차 자기상관이 0.3을 넘으면 인접 두 블록을 묶어 bootstrap하고 150개 군집으로 판정을 보류한다. 이 경우 최소 598블록이 필요하다. 이 진단으로 블록 독립성을 입증할 수 없다. 같은 호스트와 시간대의 공통 영향은 별도 검토한다. 무실패 상한은 독립 블록을 가정한 조건부 값이다.

## 종료 시점의 SQLite 기록과 재개

계측을 켠 터널에서는 정상 handshake 이후 수신한 도구 호출 수를 해당 자식 DB의 완료 행 수와 대조한다. 전체 proxy 종료 직전에 최대 3초 기다리고 부팅 ID별 기대값, 관측값, 대기 시간을 `drains`에 남긴다. R0·R1의 교체 시간에 이 비용이 포함된다. 종료 후 전체 DB에 대한 기존 검사는 계속 적용한다. 응답 취소·포화 실험에서는 수신 수보다 저장 행이 많을 수 있다.

`P5_LIVE=1 python -m pytest -q lab/performance/tunnel/tests/test_shutdown.py`는 임시 DB에 짧은 쓰기 잠금을 걸고 실제 proxy 종료 시 기록이 남는지 검증한다. 이전 실행의 특정 결측을 같은 원인으로 확정할 수는 없다.

전체 직렬 실행은 저장소 루트에서 `bash lab/performance/tunnel/serial.sh p5t03`으로 시작한다. 같은 ID는 한 번에 한 프로세스만 실행할 수 있다. 단계 종료 및 실행 중 약 10분 간격으로 보고서를 갱신한다. 실패해도 마지막 보고서와 해당 실행 디렉터리의 `status`, `serial.log`에서 중단 지점을 확인할 수 있다. 측정 코드가 변경되면 새 ID를 사용한다.
