"""Derive a private container profile from the existing local tunnel profile."""

from pathlib import Path

config = Path.home() / ".config"
source = (config / "tunnel-client/utility-mcp.yaml").read_text()
prefix, command = source.split("      command: >-\n")
if 'exec uv run --project "$MCP_PROJECT" --locked utility-mcp' not in command:
    raise ValueError("Check the profile launch command first")
old = "file:" + str(config / "utility-mcp/runtime.key")
if prefix.count(old) != 1:
    raise ValueError("Expected one key file reference")
target = config / "utility-mcp/compose-profile.yaml"
target.touch(mode=0o600, exist_ok=False)
target.write_text(
    prefix.replace(old, "file:/run/secrets/runtime_key")
    + "      command: python3 -I -m utility_mcp.server\n"
)
