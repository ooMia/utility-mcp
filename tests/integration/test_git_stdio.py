# ruff: noqa: ANN001, ANN201, PLR2004, F811
"""GIT integration: actual production stdio transport to disposable Git checkout."""

import sys

import pytest
from mcp import StdioServerParameters

from .client_helpers import connect, execute, listing
from .fixtures.git_checkout import (
    change,
    checkout,  # noqa: F401 - pytest fixture
    git,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_git_stdio_workflow(checkout):
    working = change(checkout)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "utility_mcp.server"],
        env={"UTILITY_MCP_GIT_ROOT": str(checkout)},
    )
    async with connect(params) as client:
        manifest = await listing(client, query="git")
        assert len(manifest) == 4
        stage = next(t for t in manifest if "stage_hunks" in t["tid"])
        assert stage["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": False,
        }
        await execute(client, "git.status.pygit2", {})
        diff = await execute(client, "git.diff.pygit2", {})
        ref = diff["files"][0]["hunks"][0]["ref"]
        detail = await execute(client, "git.inspect_hunk.pygit2", {"ref": ref})
        result = await execute(
            client, "git.stage_hunks.pygit2", {"refs": [detail["ref"]]}
        )
        assert result["outcome"] == "applied"
        assert (checkout / "a.txt").read_bytes() == working
        assert b"changed 005" in git(checkout, "show", ":a.txt")
        stale = await execute(
            client, "git.stage_hunks.pygit2", {"refs": [detail["ref"]]}, error=True
        )
        assert stale["error"] == "stale_ref"
        (checkout / "a.txt").write_bytes(b"\0binary")
        unsupported = await execute(client, "git.diff.pygit2", {})
        assert not unsupported["files"][0]["stageable"]
