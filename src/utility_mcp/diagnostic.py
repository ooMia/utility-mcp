"""Run an isolated stdio server for manual checks."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from utility_mcp.server import main as serve


def main() -> None:
    """Discard this server's observations when it exits."""
    with TemporaryDirectory(prefix="utility-check-") as state:
        os.environ["UTILITY_MCP_INSTANCE_MODE"] = "diagnostic"
        os.environ["UTILITY_MCP_MEASUREMENT_FILE"] = str(Path(state) / "check.sqlite3")
        os.environ.pop("UTILITY_MCP_LEGACY_ARCHIVE", None)
        serve()


if __name__ == "__main__":
    main()
