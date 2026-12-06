from pathlib import Path

import pytest

from .client_helpers import (
    connect,
    execute,
    listing,
    production_stdio_params,
    tool_names,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_symbol_edit_over_production_stdio(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    target = root / "sample.py"
    original = 'def target(): return "첫째"\n\n@(\n    left\n@ right\n)\nasync def target(): return "둘째"'
    target.write_text(original, encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text(original, encoding="utf-8")
    (root / "link.py").symlink_to(outside)
    params = production_stdio_params(None)
    params.env = {**(params.env or {}), "UTILITY_MCP_SYMBOL_ROOT": str(root)}

    async with connect(params) as client:
        assert await tool_names(client) == [
            "exec_read_tool",
            "exec_tool",
            "exec_write_tool",
            "list_tools",
        ]
        names = {entry["tid"] for entry in await listing(client, query="symbols")}
        assert names == {
            "fs.read.symbols.search",
            "fs.read.symbols.inspect",
            "fs.write.symbols.edit",
            "fs.read.symbols.inspect_change",
        }

        for path in ("../outside.py", "link.py"):
            assert await execute(
                client, "search", {"path": path, "name": "target"}, error=True
            ) == {"error": "invalid_python_path"}

        inspected = await execute(client, "inspect", {"path": target.name})
        assert inspected["source"] == original
        matches = await execute(
            client, "search", {"path": target.name, "name": "target"}
        )
        first, second = matches["matches"]
        assert (first["start"], second["start"]) == (1, 3)
        symbol = await execute(client, "inspect", {"symbol_id": second["symbol_id"]})
        assert symbol["source"] == original[original.index("@") :]
        args = {
            "edit_ref": symbol["edit_ref"],
            "replacement": 'async def target(): return "변경"',
            "request_id": "edit-one",
        }

        invalid = {**args, "replacement": "def target("}
        await execute(client, "edit", invalid, error=True)
        assert target.read_text(encoding="utf-8") == original

        edit = await execute(client, "edit", args)
        receipt = await execute(
            client, "inspect_change", {"receipt_id": edit["receipt_id"]}
        )
        expected = 'def target(): return "첫째"\n\nasync def target(): return "변경"'
        assert target.read_text(encoding="utf-8") == expected
        assert receipt["syntax_valid"]
        assert '+async def target(): return "변경"\n' in receipt["diff"]

        edited_stat = target.stat()
        assert await execute(client, "edit", args) == edit
        assert target.stat().st_ino == edited_stat.st_ino
        assert target.stat().st_mtime_ns == edited_stat.st_mtime_ns
        assert await execute(
            client, "edit", {**args, "replacement": "def target(): pass"}, error=True
        ) == {"error": "request_id_conflict"}
        assert await execute(
            client, "edit", {**args, "request_id": "stale-edit"}, error=True
        ) == {"error": "stale_symbol"}
        assert target.read_text(encoding="utf-8") == expected
        assert outside.read_text(encoding="utf-8") == original
