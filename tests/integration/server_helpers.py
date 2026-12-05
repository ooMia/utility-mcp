"""통합 테스트의 서버 측 지원 함수와 테스트 전용 MCP subprocess 진입점."""

import sys
from pathlib import Path

from utility_mcp.registry import Utility
from utility_mcp.server import build_server


def echo_handler(text: str) -> dict[str, str]:
    return {"text": text}


def make_utility(tid: str, description: str, labels: tuple[str, ...]) -> Utility:
    return Utility(
        tid=tid,
        description=description,
        labels=labels,
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        example_args={"text": "hello"},
        run=echo_handler,
    )


if __name__ == "__main__":
    build_server(
        Path(sys.argv[1]),
        (
            make_utility("fixture.base", "Return the supplied text", ("sample",)),
            make_utility("fixture.echo", "Echo fixture", ("echo",)),
        ),
    ).run()
