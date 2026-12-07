"""Test-only stdio bootstrap; lifecycle tests invoke the production main instead."""

import argparse
from dataclasses import replace
from pathlib import Path

from tool_assets import echo_handler, neutral_tools

from utility_mcp.measurement import Measurement
from utility_mcp.registry import Object
from utility_mcp.server import build_server


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("registry", type=Path)
    parser.add_argument("--marker", type=Path)
    args = parser.parse_args()
    tools = neutral_tools()
    if args.marker is not None:

        def record(text: str) -> Object:
            args.marker.write_text(text, encoding="utf-8")
            return echo_handler(text)

        tools = (replace(tools[0], run=record), *tools[1:])
    measurement = Measurement.from_environment()
    try:
        build_server(args.registry, tools, measurement=measurement).run(
            transport="stdio", show_banner=False
        )
    finally:
        measurement.close()


if __name__ == "__main__":
    main()
