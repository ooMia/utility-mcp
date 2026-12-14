# ADR 0010 · 로컬 터널에서 개발 피드백 비교

2026-12-14 · LAB 비교 설계 채택 · 제품 결정 보류

[ADR 0009](0009-development-feedback.md)의 직접 stdio 실험 다음 단계로 [로컬 터널 실험](../../lab/performance/tunnel/README.md)을 사용한다.
[#17](https://github.com/ooMia/utility-mcp/issues/17)의 개발 피드백 비교 기준은 사전 검증 뒤 자식만 교체하는 R3다.
[#16](https://github.com/ooMia/utility-mcp/issues/16)의 운영 배포 검토는 독립적으로 유지한다.

[기능 검사 원자료](../../lab/performance/reports/p5-tunnel-capability.json)에서 다섯 방식의 도구 추가, schema 오류 복구, import 오류 복구가 15건 모두 성공했다.
R2와 R3은 proxy PID를 유지하고 stdio 자식 세대를 교체했다. 교체 직후 초기화 전 목록 조회는 409였고 다시 초기화한 뒤 호출에 성공했다.
기능 검사의 단일 표본으로 성능 채택을 결정하지 않는다.

정상 변경의 대응 중앙값이 500ms 및 30% 이상 줄고 HMR 단독 실패의 단측 95% 상한이 1%p 이하일 때 개발용 후보로 검토한다.
세대 오류, 중복 실행, 관측 유실, 불충분한 독립 표본, 자원 누적이 있으면 보류한다. 이득이 작으면 R3을 우선 검토한다.
각 run의 report.md와 summary.json에서 완료 여부와 조건별 판정을 확인한다. L3의 컨테이너와 L4의 실제 호스트 검증 전까지 운영 이미지는 유지한다.
