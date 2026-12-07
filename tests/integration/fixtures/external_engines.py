"""Opt-in real-engine exchanges and literal transport/coordinate assets."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from utility_mcp.registry import Object
from utility_mcp.tools.independent_rw import AstGrepCLI, TrailGraph, Workspace
from utility_mcp.tools.sg_python import SgPython


@dataclass(frozen=True)
class ExternalExchange:
    name: str
    invoke: Callable[[], Object]
    expected: Object


@pytest.fixture(params=["ast-grep-cli"])
def json_exchange(request: pytest.FixtureRequest, tmp_path: Path) -> ExternalExchange:
    executable = os.environ.get("UTILITY_MCP_AST_GREP")
    if not executable:
        pytest.skip("UTILITY_MCP_AST_GREP is not configured")
    (tmp_path / "sample.py").write_bytes("# 한글😀\r\nx = 1 + 2\r\n".encode())
    adapter = AstGrepCLI(Workspace(tmp_path), executable)

    def invoke() -> Object:
        result = adapter.query("sample.py", "1 + 2")
        return {
            "matches": [
                {"text": match["text"], "byteOffset": match["range"]["byteOffset"]}
                for match in result["matches"]
            ]
        }

    return ExternalExchange(
        request.param,
        invoke,
        {"matches": [{"text": "1 + 2", "byteOffset": {"start": 18, "end": 23}}]},
    )


@pytest.fixture(params=["trail-cli"])
def artifact_exchange(
    request: pytest.FixtureRequest, tmp_path: Path
) -> ExternalExchange:
    executable = os.environ.get("UTILITY_MCP_TRAIL")
    if not executable:
        pytest.skip("UTILITY_MCP_TRAIL is not configured")
    (tmp_path / "sample.py").write_bytes(b"def entry(): return 1\n")
    adapter = TrailGraph(Workspace(tmp_path), executable)

    def invoke() -> Object:
        result = adapter.build(["sample.py"])
        return {
            "scope": result["scope"],
            "nodes": [
                {key: node[key] for key in ("name", "path", "span")}
                for node in result["nodes"]
                if node.get("name") == "entry"
            ],
            "artifacts": [
                item["path"]
                for item in result["generated_files"]
                if item["path"] == "graft/.graph/wiring.json"
            ],
        }

    return ExternalExchange(
        request.param,
        invoke,
        {
            "scope": ["sample.py"],
            "nodes": [{"name": "entry", "path": "sample.py", "span": "L1-L1"}],
            "artifacts": ["graft/.graph/wiring.json"],
        },
    )


@pytest.fixture(params=["ast-grep-py"])
def binding_exchange(
    request: pytest.FixtureRequest, tmp_path: Path
) -> ExternalExchange:
    if os.environ.get("UTILITY_MCP_SG_PY") != "1":
        pytest.skip("UTILITY_MCP_SG_PY is not enabled")
    (tmp_path / "sample.py").write_bytes("# 한글😀\r\nx = 1 + 2\r\n".encode())
    adapter = SgPython(Workspace(tmp_path))

    def invoke() -> Object:
        result = adapter.query("sample.py", {"pattern": "1 + 2"})
        return {
            "nodes": [
                {key: node[key] for key in ("text", "range", "byte_range")}
                for node in result["nodes"]
            ]
        }

    return ExternalExchange(
        request.param,
        invoke,
        {
            "nodes": [
                {
                    "text": "1 + 2",
                    "range": {"start": 11, "end": 16, "unit": "Unicode character"},
                    "byte_range": {"start": 18, "end": 23},
                }
            ]
        },
    )
