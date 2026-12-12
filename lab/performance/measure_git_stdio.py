"""Measure actual CallToolResult UTF-8 bytes for the stable Git stdio task.

Initialization/discovery and JSON-RPC framing are excluded; all diff pages and
post-stage status are included. Run with the locked benchmark environment.
"""

# ruff: noqa: E402
import asyncio
import json
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

r = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(r / "lab/performance/benchmarks"))
from git_workloads import build_fixture, cli


async def run(count):
    with tempfile.TemporaryDirectory(prefix="git-stdio-measure-") as tmp:
        root = Path(tmp) / "repo"
        fixture = build_fixture(root, count)
        expected = cli(root, "show", "HEAD:file-0000.txt").replace(
            b"line 0005", b"changed 0005"
        )
        working = {p.name: p.read_bytes() for p in root.glob("*.txt")}
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "utility_mcp.server"],
            env={
                "UTILITY_MCP_GIT_ROOT": str(root),
                "UTILITY_MCP_INSTANCE_MODE": "benchmark",
                "UTILITY_MCP_MEASUREMENT_FILE": str(Path(tmp) / "benchmark.sqlite3"),
                "XDG_STATE_HOME": str(Path(tmp) / "state"),
            },
        )
        calls = []
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(tid, args) -> dict:
                response = await client.call_tool(
                    "exec_tool", {"tid": tid, "args": args}
                )
                if response.is_error:
                    raise AssertionError(response)
                result = response.structured_content
                size = len(
                    response.model_dump_json(by_alias=True, exclude_none=True).encode()
                )
                calls.append(
                    {
                        "tid": tid,
                        "request_args_bytes": len(
                            json.dumps(
                                {"tid": tid, "args": args}, ensure_ascii=False
                            ).encode()
                        ),
                        "call_tool_result_bytes": size,
                    }
                )
                assert size <= 32768
                return result

            await call("git.status.pygit2", {})
            files = []
            cursor = None
            while True:
                page = await call("git.diff.pygit2", {"cursor": cursor})
                files.extend(page["files"])
                cursor = page["continuation"]
                if cursor is None:
                    break
            assert len(files) == count
            detail = await call(
                "git.inspect_hunk.pygit2", {"ref": files[0]["hunks"][0]["ref"]}
            )
            staged = await call("git.stage_hunks.pygit2", {"refs": [detail["ref"]]})
            assert staged["outcome"] == "applied"
            await call("git.status.pygit2", {})
        assert cli(root, "show", ":file-0000.txt") == expected
        assert cli(root, "show", ":preserved.txt") == b"previously staged\n"
        assert all((root / name).read_bytes() == data for name, data in working.items())
        return {
            "fixture": fixture,
            "calls": calls,
            "workflow_calls": len(calls),
            "serialized_result_bytes": sum(c["call_tool_result_bytes"] for c in calls),
            "max_result_bytes": max(c["call_tool_result_bytes"] for c in calls),
            "independent_oracle": "passed",
            "includes": "status, all diff pages, inspect, stage, post-status; initialization/discovery excluded",
            "token_count": "not measured",
        }


async def main():
    return [await run(n) for n in (1, 16, 64)]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: measure_git_stdio.py NEW_OUTPUT.json")
    output_path = Path(sys.argv[1]).resolve()
    if output_path.exists():
        raise SystemExit("Refusing to overwrite existing measurement")
    output = asyncio.run(main())
    with output_path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(output, indent=2) + "\n")
    print(
        json.dumps(
            [
                {
                    k: row[k]
                    for k in (
                        "workflow_calls",
                        "serialized_result_bytes",
                        "max_result_bytes",
                    )
                }
                for row in output
            ]
        )
    )
