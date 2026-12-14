---
name: shipping-a-change
description: Utility-MCP에 내부 도구를 추가하거나 provider 계약을 변경하고 PR을 준비할 때 사용한다.
---

## 도구 추가

1. `src/utility_mcp/tools/`에서 같은 종류의 도구 옆에 처리기와 `Tool`을 정의한다. 정식 ID, 접근 모드, 입력 스키마, 실행 가능한 예시를 함께 지정한다. `registration.entry`는 read-write 분류에 사용하는 헬퍼다.
2. 기본 제공 도구는 `tools/__init__.py`의 `TOOLS`에, 작업 루트가 필요한 도구는 `provider_tools`의 해당 provider에 연결한다. 빈 기본 목록을 명시한 호출도 검사한다.
3. `registry.Catalog`의 별칭과 활성 목록, `server._register_measurement_names`의 정식 ID 연결을 확인한다. 기존 네 공개 MCP 도구로 탐색과 호출을 처리한다.
4. `uv run --locked pytest -q tests/test_provider_exports.py tests/test_registry.py tests/integration/test_mcp_catalog_boundary.py`로 예시 실행과 권한 거부 시 부작용 부재를 검증한다. 사용법이 달라지면 [운영 참조](../../../docs/reference/operations.md)를 함께 수정한다.

다른 변경은 [변경별 확인과 완료 기준](../../../AGENTS.md)을 적용한다. PR에 관련 이슈, 재현 명령, 실행 결과와 남은 영향을 기록한다.
