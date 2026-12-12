"""통합 테스트의 클라이언트 측 지원 함수: registry 설정, STDIO 연결 및 MCP 응답 검증."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from utility_mcp.registry import Object

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

TEMP_SUFFIX = ".tmp"
UTF8_ENCODING = "utf-8"
MODULE_FLAG = "-m"
SERVER_MODULE = "utility_mcp.server"
ENABLED_FILE_ENV = "UTILITY_MCP_ENABLED_FILE"
EMPTY_VALUE = ""
FIXTURE_SERVER = Path(__file__).parent / "fixtures" / "server.py"
STATE_TEMP_PREFIX = "utility-mcp-test-"
ENV_FIELD = "env"
STATE_HOME_ENV = "XDG_STATE_HOME"
TEXT_CONTENT_TYPE = "text"
LIST_TOOLS_NAME = "list_tools"
TOOLS_KEY = "tools"
EXEC_TOOL_NAME = "exec_tool"
TID_KEY = "tid"
ARGS_KEY = "args"
MCP_TOOL_NAMES = ["exec_read_tool", EXEC_TOOL_NAME, "exec_write_tool", LIST_TOOLS_NAME]


def set_enabled(registry: Path, *tids: str) -> None:
    draft = registry.with_suffix(TEMP_SUFFIX)
    draft.write_text(json.dumps(list(tids)), encoding=UTF8_ENCODING)
    draft.replace(registry)


def production_stdio_params(registry: Path | None) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[MODULE_FLAG, SERVER_MODULE],
        env={ENABLED_FILE_ENV: str(registry) if registry is not None else EMPTY_VALUE},
    )


def fixture_stdio_params(
    registry: Path, *, marker: Path | None = None
) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[
            str(FIXTURE_SERVER),
            str(registry),
            *(["--marker", str(marker)] if marker is not None else []),
        ],
    )


@asynccontextmanager
async def connect(params: StdioServerParameters) -> AsyncGenerator[ClientSession]:
    with TemporaryDirectory(prefix=STATE_TEMP_PREFIX) as state:
        env = {
            STATE_HOME_ENV: state,
            "UTILITY_MCP_INSTANCE_MODE": "test",
            **(params.env or {}),
        }
        if env["UTILITY_MCP_INSTANCE_MODE"] == "test" and not env.get(
            "UTILITY_MCP_MEASUREMENT_FILE"
        ):
            env["UTILITY_MCP_MEASUREMENT_FILE"] = str(Path(state) / "test.sqlite3")
        isolated = params.model_copy(update={ENV_FIELD: env})
        async with (
            stdio_client(isolated) as (read, write),
            ClientSession(read, write, read_timeout_seconds=15.0) as client,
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
    assert response.is_error is error, (name, args, response)
    assert response.structured_content is not None, (name, args, response)
    # Both the structured and text representations must carry the same result.
    assert len(response.content) == 1
    assert response.content[0].type == TEXT_CONTENT_TYPE
    assert json.loads(response.content[0].text) == response.structured_content
    return response.structured_content


async def listing(client: ClientSession, **args: str) -> list[Object]:
    return (await call(client, LIST_TOOLS_NAME, args))[TOOLS_KEY]


async def execute(
    client: ClientSession,
    tid: str,
    args: Object,
    *,
    error: bool = False,
) -> Object:
    return await call(
        client,
        EXEC_TOOL_NAME,
        {TID_KEY: tid, ARGS_KEY: args},
        error=error,
    )


async def tool_names(client: ClientSession) -> list[str]:
    return sorted(tool.name for tool in (await client.list_tools()).tools)
