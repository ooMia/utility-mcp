"""Drive the product's local Go proxy without relying on benchmark code."""

import asyncio
import json
import os
import signal
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2


class LocalTunnel:
    def __init__(self, http, info):
        for key in ("mcp_url", "health_url"):
            url = urlsplit(info[key])
            assert url.scheme == "http" and url.hostname == "127.0.0.1"
        self.http = http
        self.url = info["mcp_url"]
        self.health_base = info["health_url"].rsplit("/", 1)[0]
        self.seq = self.calls = self.initializes = 0

    async def health(self, component):
        response = await self.http.get(f"{self.health_base}/health/{component}")
        response.raise_for_status()
        return response.json()

    async def rpc(self, method, params, *, notify=False):
        self.seq += 1
        packet = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            packet["id"] = self.seq
        response = await self.http.post(self.url, json=packet)
        response.raise_for_status()
        if notify:
            return None
        data = response.json()
        assert data["id"] == self.seq and "result" in data, method
        self.calls += method == "tools/call"
        self.initializes += method == "initialize"
        return data["result"]

    async def call(self, name, **arguments):
        result = await self.rpc("tools/call", {"name": name, "arguments": arguments})
        assert result is not None
        value = result["structuredContent"]
        assert json.loads(result["content"][0]["text"]) == value
        assert bool(result.get("isError")) == ("error" in value)
        return value

    async def surface(self):
        result = await self.rpc("tools/list", {})
        assert result is not None
        assert sorted(t["name"] for t in result["tools"]) == [
            "exec_read_tool",
            "exec_tool",
            "exec_write_tool",
            "list_tools",
        ]


@asynccontextmanager
async def local_tunnel(argv, env):
    """Own the whole proxy lifetime, including failed startup and handshake."""
    child = await asyncio.create_subprocess_exec(
        *argv,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        assert child.stdout is not None
        lines = []
        while True:
            line = await child.stdout.readline()
            assert line, "proxy stopped before publishing its local endpoints"
            lines.append(line)
            if line.rstrip().endswith(b"}"):
                break
        async with httpx2.AsyncClient(trust_env=False, timeout=15) as http:
            tunnel = LocalTunnel(http, json.loads(b"".join(lines)))
            init = await tunnel.rpc(
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "utility-test", "version": "1"},
                },
            )
            assert init is not None and init["protocolVersion"] == "2025-11-25"
            await tunnel.rpc("notifications/initialized", {}, notify=True)
            await tunnel.surface()
            yield tunnel
            assert child.returncode is None
    finally:
        if child.returncode is None:
            child.terminate()
        try:
            await asyncio.wait_for(child.wait(), timeout=6)
        except TimeoutError, asyncio.CancelledError:
            os.killpg(child.pid, signal.SIGKILL)
            await child.wait()
            raise
