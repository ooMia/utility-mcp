import os
from pathlib import Path

import pytest

from .client_helpers import (
    call,
    connect,
    execute,
    listing,
    production_stdio_params,
    tool_names,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_independent_contracts_over_stdio(tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    original = b"def target(x):\r\n    return x + 1"
    target.write_bytes(original)
    params = production_stdio_params(None)
    params.env = {
        **(params.env or {}),
        "UTILITY_MCP_RW_ROOT": str(tmp_path),
        **{
            key: os.environ[key]
            for key in (
                "UTILITY_MCP_AST_GREP",
                "UTILITY_MCP_TRAIL",
                "UTILITY_MCP_SG_PY",
                "PYTHONPATH",
            )
            if key in os.environ
        },
    }
    async with connect(params) as client:
        assert await tool_names(client) == [
            "exec_read_tool",
            "exec_tool",
            "exec_write_tool",
            "list_tools",
        ]
        names = {entry["tid"] for entry in await listing(client, query="read-write")}
        assert "fs.read.native.lines" in names
        observed = await call(
            client,
            "exec_read_tool",
            {
                "tid": "fs.read.native.lines",
                "args": {"path": "sample.py", "start": 2, "end": 2},
            },
        )
        denied = await call(
            client,
            "exec_read_tool",
            {
                "tid": "native_replace_lines",
                "args": {"read_ref": observed["read_ref"], "replacement": "pass"},
            },
            error=True,
        )
        assert denied == {"error": "access_denied"}
        assert target.read_bytes() == original
        receipt = await call(
            client,
            "exec_write_tool",
            {
                "tid": "native_replace_lines",
                "args": {
                    "read_ref": observed["read_ref"],
                    "replacement": "    return x + 2",
                },
            },
        )
        assert receipt["verified"]
        assert target.read_bytes() == original.replace(b"+ 1", b"+ 2")
        rejected = await execute(
            client,
            "native_replace_lines",
            {"read_ref": observed["read_ref"], "replacement": "    pass"},
            error=True,
        )
        assert rejected["error"] == "stale_observation"
        if "fs.read.ast_grep.query" in names:
            query = await execute(
                client,
                "sg_query",
                {"path": "sample.py", "pattern": "x + 2", "rewrite": "x + 3"},
            )
            applied = await execute(
                client, "sg_apply_candidate", {"candidate_ref": query["candidate_ref"]}
            )
            assert applied["verified"]
            assert target.read_bytes() == original.replace(b"+ 1", b"+ 3")
        if "fs.index.trail.build_scope" in names:
            graph = await execute(client, "trail_build_scope", {"paths": ["sample.py"]})
            node = next(node for node in graph["nodes"] if node["name"] == "target")
            span = await execute(
                client, "trail_inspect_span", {"symbol_id": node["id"]}
            )
            applied = await execute(
                client,
                "trail_replace_span",
                {
                    "span_ref": span["span_ref"],
                    "replacement": "def target(x):\r\n    return x + 4",
                },
            )
            assert applied["verified"]
            assert target.read_bytes() == original.replace(b"+ 1", b"+ 4")

        if "fs.read.sgpy.query" in names:
            found = await execute(
                client,
                "sgpy_query",
                {"path": "sample.py", "rule": {"kind": "function_definition"}},
            )
            body = await execute(
                client,
                "sgpy_inspect_node",
                {"node_ref": found["nodes"][0]["node_ref"], "field": "body"},
            )
            receipt = await execute(
                client,
                "sgpy_replace_nodes",
                {"node_refs": [body["node_ref"]], "replacements": ["return x + 5"]},
            )
            assert receipt["verified"]
            assert target.read_bytes() == original.replace(b"+ 1", b"+ 5")
