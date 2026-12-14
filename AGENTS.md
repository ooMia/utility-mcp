# Utility-MCP 작업 지침

시작할 때 목표를 한 줄로 남긴다. 작업 범위 안의 구현·이관·검증은 직접 수행하고 정책 결정만 사용자에게 묻는다. 기존 변경을 보존하고 병행 작업에는 독립 worktree를 쓴다.
저장소 루트에서 `uv sync --locked`로 준비한다. 개발 스택은 `./utility dev start`로 실행하고 `--hmr`은 명시적으로 선택한다. Trail이 있으면 소스 탐색 전에 `trail ask "질문" --source`, 심볼 변경 전에 `trail callers 심볼 --depth all`을 사용한다. 큰 변경 후 `trail build`, 커밋·PR 전 `trail check`를 실행한다.
공개 문서는 [운영 참조](docs/reference/operations.md)와 기능별 Markdown에 둔다. 결정 근거와 재현 절차는 GitHub에 요약하고 개인 경로·설정, 키, 터널 ID, 원자료는 로컬에 보존한다.

## 변경별 확인

| 변경 | 함께 확인할 계약 | 빠른 검증 |
| --- | --- | --- |
| `src/utility_mcp/tools/` | `registry.py`의 별칭·권한, `server.py`의 등록과 계측 | `scripts/check unit` |
| `hmr.py`, `utility` | [개발 환경](docs/reference/development-hmr.md)의 명시적 opt-in, 거절 후 세대와 접근 정책 | `scripts/check live` |
| `measurement.py`, `observation/` | [v3 기록과 기존 조회](docs/reference/measurement.md), [오프라인 변환](docs/reference/observation-migration.md), Observer 조회 | `scripts/check integration` |
| `apps/observer-ui/` | [백엔드와 화면](apps/observer-ui/README.md), 읽기 전용 통계 | `scripts/check observer` |
| `deploy/`, Compose | 기존 실행 경로와 [운영 연결 없는 스모크](deploy/README.md#운영-접속-없이-이미지-확인) | 두 Compose 파일의 `config -q`와 해당 스모크 |

새 도구 등록은 [변경 절차](.github/skills/shipping-a-change/SKILL.md), 권한과 저장 경계는 [검토 절차](.github/skills/security-review/SKILL.md)를 따른다. 테스트가 어렵다면 [단위와 통합 양쪽의 기존 fixture](docs/reference/integration-tests.md)를 먼저 확인한다.

## Done means

- 동작을 바꾸면 변경 전 실패하고 변경 후 통과하는 회귀 검사를 추가한다. `tests/`의 각 항목은 `unit`, `integration` 중 하나에 속한다.
- 제품 코드는 `scripts/check product`, Observer는 `scripts/check observer`를 통과한다. 실제 터널 계약은 `scripts/check live`로 별도 검증한다. 이 검사는 임시 디렉터리에서 실제 첫 실행도 확인한다. 건너뛴 검사는 결과에 명시한다.
- `git diff --check`와 `git diff --cached --check`가 통과해야 한다. 기존 서명 정책으로 작업 브랜치에 커밋하고 검증한 변경만 승인된 범위에서 로컬 main에 통합한다.

## Never merges without a human

다음 작업은 해당 변경에 대한 별도 승인이 필요하다.

- 원격 main 반영, 공유 이력 재작성, 운영 배포
- 서명·보안·접근 권한 정책 변경, 승인된 범위 밖의 변경
