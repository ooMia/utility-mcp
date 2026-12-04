# utility-mcp

전용 유틸리티를 제공하는 MCP 서버입니다.

## 1. 준비

- Python 3.15t (no-gil; freethreaded)
- [uv](https://docs.astral.sh/uv/)

```sh
uv sync --locked
```

## 2. 실행

### 1. stdio

```sh
uv run utility-mcp
```

### 2. tunnel-client (ChatGPT)

1. `CONTROL_PLANE_TUNNEL_ID`, `CONTROL_PLANE_API_KEY` 발급
    - [OpenAI Platform : tunnels](https://platform.openai.com/settings/organization/tunnels)
    - [OpenAI Platform : api-keys](https://platform.openai.com/settings/organization/api-keys)
      - Permissions: Tunnels[Read, Use]
2. [tunnel-client](https://github.com/openai/tunnel-client/releases/latest) 다운로드
    - [end-user-guide](https://github.com/openai/tunnel-client/blob/master/docs/end-user-guide.md)

```sh
tunnel-client run --profile utility-mcp
```

## 3. 관리

```sh
uv sync --locked

uv run --locked ruff check --fix
uv run --locked ruff format
uv run --locked ruff check
uv run --locked ruff format --check

uv run --locked pytest -m unit
uv run --locked pytest -m integration

uv build
```

## 4. 테스트 성능 관리

테스트 성능 최적화마다 변경 전후의 benchmark를 동일 조건에서 실행하고,
원시 측정값, 환경, 검증 결과 및 채택 여부를
[통합 테스트 성능 이력](docs/benchmarks/integration.md)에 누적한다.
기존 기준선은 덮어쓰지 않으며, 성능 측정과 테스트 격리·회귀 검증을 완료 기준에 포함한다.
