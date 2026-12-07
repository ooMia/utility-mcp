"""Literal external-engine responses used by direct adapter feature tests."""

from dataclasses import dataclass, field

from utility_mcp.registry import Object


@dataclass
class CLIResponses:
    executable: str
    replies: list[object] = field(default_factory=list)
    requests: list[tuple[str, list[str], bytes | None]] = field(default_factory=list)


@dataclass
class GraphResponse:
    executable: str
    graph: Object = field(default_factory=lambda: {"nodes": [], "edges": []})
    snapshots: list[dict[str, bytes]] = field(default_factory=list)


CLI_REWRITE = [
    {
        "text": "x + 1",
        "range": {"byteOffset": {"start": 41, "end": 46}},
        "replacementOffsets": {"start": 41, "end": 46},
        "replacement": "x + 2",
    }
]
CLI_OUTLINE_SCAN = [
    [{"name": "target", "kind": "function_definition"}],
    [
        {
            "text": "return outer(inner(x))",
            "range": {"byteOffset": {"start": 43, "end": 65}},
        }
    ],
    [
        {
            "text": "outer(inner(x))",
            "range": {"byteOffset": {"start": 50, "end": 65}},
            "replacementOffsets": {"start": 50, "end": 65},
            "replacement": "replacement()",
        },
        {
            "text": "inner(x)",
            "range": {"byteOffset": {"start": 56, "end": 64}},
            "replacementOffsets": {"start": 56, "end": 64},
            "replacement": "replacement()",
        },
    ],
    [
        {"text": "# Heading\r\n", "range": {"byteOffset": {"start": 0, "end": 11}}},
        {"text": "## Next\r\n", "range": {"byteOffset": {"start": 23, "end": 32}}},
    ],
]
CLI_MULTIPLE = [
    {
        "text": "f(1)",
        "range": {"byteOffset": {"start": 18, "end": 22}},
        "replacementOffsets": {"start": 18, "end": 22},
        "replacement": "g(1)",
    },
    {
        "text": "f(2)",
        "range": {"byteOffset": {"start": 28, "end": 32}},
        "replacementOffsets": {"start": 28, "end": 32},
        "replacement": "g(2)",
    },
]
TRAIL_FINAL_SPAN = {
    "nodes": [
        {
            "id": "sample.py#target",
            "name": "target",
            "path": "sample.py",
            "span": "L4-L5",
        },
        {
            "id": "sample.py#caller",
            "name": "caller",
            "path": "sample.py",
            "span": "L2-L2",
        },
    ],
    "edges": [
        {
            "source": "sample.py#caller",
            "target": "sample.py#target",
            "relation": "calls",
        }
    ],
}
TRAIL_CROSS_FILE = {
    "nodes": [
        {
            "id": "callee.py#target",
            "name": "target",
            "path": "callee.py",
            "span": "L1-L1",
        },
        {
            "id": "caller.py#invoke",
            "name": "invoke",
            "path": "caller.py",
            "span": "L2-L2",
        },
    ],
    "edges": [
        {
            "source": "caller.py#invoke",
            "target": "callee.py#target",
            "relation": "calls",
        }
    ],
}


CLI_REWRITE_ARGS = [
    "run",
    "--stdin",
    "--lang",
    "python",
    "--json=compact",
    "--pattern",
    "x + 1",
    "--rewrite",
    "x + 2",
]
CLI_OUTLINE_ARGS = ["outline", "--stdin", "--lang", "python", "--json=compact"]
CLI_NESTED_ARGS = [
    "run",
    "--stdin",
    "--lang",
    "python",
    "--json=compact",
    "--pattern",
    "$F($$$ARGS)",
    "--rewrite",
    "replacement()",
]
CLI_MARKDOWN_ARGS = [
    "run",
    "--stdin",
    "--lang",
    "markdown",
    "--json=compact",
    "--kind",
    "atx_heading",
]
CLI_MULTIPLE_ARGS = [
    "run",
    "--stdin",
    "--lang",
    "python",
    "--json=compact",
    "--pattern",
    "f($A)",
    "--rewrite",
    "g($A)",
]
CLI_SCAN_CONFIG = {
    "id": "observed",
    "language": "python",
    "severity": "hint",
    "message": "observed",
    "rule": {
        "kind": "block",
        "inside": {"kind": "function_definition", "field": "body"},
    },
}
