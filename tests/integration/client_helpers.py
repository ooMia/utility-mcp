"""통합 테스트의 클라이언트 측 지원 함수: registry 설정, STDIO 연결 및 MCP 응답 검증."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from utility_mcp.registry import Object

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

MCP_TOOL_NAMES = ["exec_utility", "list_utilities"]


def set_enabled(registry: Path, *tids: str) -> None:
    draft = registry.with_suffix(".tmp")
    draft.write_text(json.dumps(list(tids)), encoding="utf-8")
    draft.replace(registry)


def production_stdio_params(registry: Path | None) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "utility_mcp.server"],
        env={"UTILITY_MCP_ENABLED_FILE": str(registry) if registry is not None else ""},
    )


def fixture_stdio_params(registry: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server_helpers.py")), str(registry)],
    )


@asynccontextmanager
async def connect(params: StdioServerParameters) -> AsyncGenerator[ClientSession]:
    async with (
        stdio_client(params) as (read, write),
        ClientSession(
            read, write, read_timeout_seconds=timedelta(seconds=15)
        ) as client,
    ):
        async with asyncio.timeout(15):
            await client.initialize()
        yield client


async def call(
    client: ClientSession,
    name: str,
    args: Object,
    *,
    error: bool = False,
) -> Object:
    response = await client.call_tool(name, args)
    assert response.isError is error, (name, args, response)
    assert response.structuredContent is not None, (name, args, response)
    # Both the structured and text representations must carry the same result.
    assert len(response.content) == 1
    assert response.content[0].type == "text"
    assert json.loads(response.content[0].text) == response.structuredContent
    return response.structuredContent


async def listing(client: ClientSession, **args: str) -> list[Object]:
    return (await call(client, "list_utilities", args))["utilities"]


async def execute(
    client: ClientSession,
    tid: str,
    args: Object,
    *,
    error: bool = False,
) -> Object:
    return await call(
        client,
        "exec_utility",
        {"tid": tid, "args": args},
        error=error,
    )


async def tool_names(client: ClientSession) -> list[str]:
    return sorted(tool.name for tool in (await client.list_tools()).tools)
