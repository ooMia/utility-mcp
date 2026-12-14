"""Observe Codex CLI tool scheduling against a fixture-only lab server."""

# ruff: noqa: S603 - explicit local executables and generated arguments

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns

from run_matrix import CELLS, SERVER, SOURCE, provenance


def client_provenance() -> dict:
    """Fingerprint the CLI and the driver alongside the shared server and provider."""
    binary = Path(os.environ["UTILITY_LAB_CODEX"]).resolve()
    return {
        **provenance(),
        "driver_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
    }


def main(destination: Path) -> None:  # independent trial and event collection
    """Retain only event type, tool name and timing, plus fixture handler intervals."""
    destination.mkdir(exist_ok=False, parents=True)
    before = client_provenance()
    with TemporaryDirectory() as fixture:
        root = Path(fixture)
        for name in ("a.py", "b.py"):
            (root / name).write_bytes(SOURCE)
        for cell in CELLS:
            name = "exec_read_tool" if cell in {"C01", "C03"} else "exec_tool"
            trace = root / f"{cell}-handlers.jsonl"
            config = {
                "command": sys.executable,
                "args": [str(SERVER), cell, fixture, str(trace)],
                "env": {"UTILITY_MCP_MEASUREMENT_FILE": str(root / f"{cell}.db")},
            }
            args = [
                os.environ["UTILITY_LAB_CODEX"],
                "exec",
                "--ignore-user-config",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--cd",
                fixture,
                "--json",
            ]
            for key, value in config.items():
                if key == "env":
                    args.extend(
                        [
                            "-c",
                            'mcp_servers.utility_lab.env.UTILITY_MCP_INSTANCE_MODE="benchmark"',
                            "-c",
                            f"mcp_servers.utility_lab.env.UTILITY_MCP_MEASUREMENT_FILE={json.dumps(value['UTILITY_MCP_MEASUREMENT_FILE'])}",
                        ]
                    )
                else:
                    args.extend(
                        ["-c", f"mcp_servers.utility_lab.{key}={json.dumps(value)}"]
                    )
            args.append(
                f"Use only utility_lab {name}. Submit two independent calls together in parallel if supported, one each for a.py and b.py. For both use tid fs.read.native.literal_search with args path and text needle. Report their line numbers. No shell or other tools."
            )
            events = []
            start = monotonic_ns()
            try:
                result = subprocess.run(
                    args,
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=100,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                events.append({"status": "timeout"})
            else:
                for line in result.stdout.splitlines():
                    try:
                        evt = json.loads(line)
                    except ValueError:
                        continue
                    item = evt.get("item", {})
                    events.append(
                        {
                            "event": evt.get("type"),
                            "type": item.get("type"),
                            "tool": item.get("tool"),
                            "status": item.get("status"),
                            "error": item.get("error"),
                        }
                    )
                events.append(
                    {
                        "returncode": result.returncode,
                        "elapsed_ns": monotonic_ns() - start,
                    }
                )
                if result.returncode:
                    events.append(
                        {
                            "error": result.stderr.splitlines()[-1][:280]
                            if result.stderr
                            else "client failed"
                        }
                    )
            (destination / f"{cell}-events.json").write_text(
                json.dumps(events, indent=2)
            )
            if trace.exists():
                (destination / trace.name).write_bytes(trace.read_bytes())
    if before != client_provenance():
        raise RuntimeError("Source changed during Codex probe")
    (destination / "metadata.json").write_text(
        json.dumps(
            {
                "source": before,
                "model_selection": "CLI default; resolved model not exposed in retained events",
                "codex": subprocess.check_output(
                    [os.environ["UTILITY_LAB_CODEX"], "--version"], text=True
                ).strip(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
