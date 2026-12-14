"""Minimal handshake-era JSON-RPC client; count requests at the actual write."""

import asyncio
import json
import sys
from pathlib import Path
from time import perf_counter_ns as clock


class ProtocolClient:
    async def call(self, name, **kwargs):
        response = await self.rpc("tools/call", dict(name=name, arguments=kwargs))
        self.row["calls"] += 1
        data = response["structuredContent"]
        if json.loads(response["content"][0]["text"]) != data or bool(
            response.get("isError")
        ) != ("error" in data):
            raise ValueError("response mismatch")
        return data

    async def surface(self):
        tools = await self.rpc("tools/list", {})
        if sorted(x["name"] for x in tools["tools"]) != [
            "exec_read_tool",
            "exec_tool",
            "exec_write_tool",
            "list_tools",
        ]:
            raise ValueError("endpoint drift")


class Wire(ProtocolClient):
    def __init__(self, root, row):
        self.root = root
        self.row = row
        self.ready = False
        self.child = None
        self.seq = 0
        self.pending = {}

    async def receive(self):
        try:
            while line := await self.child.stdout.readline():
                message = json.loads(line)
                f = self.pending.get(message.get("id"))
                if f and not f.done():
                    if "result" in message:
                        f.set_result(message["result"])
                    else:
                        f.set_exception(ValueError(str(message["error"])))
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError())

    async def rpc(self, method, params, notify=False):
        self.seq += 1
        key = self.seq
        packet = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            packet["id"] = key
        self.child.stdin.write(json.dumps(packet).encode() + b"\n")
        if method == "initialize":
            self.row["initializes"] += 1
        if not notify:
            self.pending[key] = asyncio.get_running_loop().create_future()
            try:
                return await self.pending[key]
            finally:
                del self.pending[key]

    async def start(self, broken=False):
        t = clock()
        root = self.root
        self.child_index = len(self.row["pids"])
        self.child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "lab.hmr.server",
            str(root),
            self.row["mode"],
            "on" if self.row["measure"] else "off",
            env={
                "PYTHONPATH": str(Path.cwd() / "src"),
                "UTILITY_MCP_MEASUREMENT_FILE": str(
                    root / f"calls-{self.child_index}.sqlite3"
                ),
                "XDG_STATE_HOME": str(root),
                "UTILITY_MCP_INSTANCE_MODE": "test",
                "FASTMCP_CHECK_FOR_UPDATES": "off",
                "HOME": str(root),
            },
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self.row["pids"].append(self.child.pid)
        self.reader = asyncio.create_task(self.receive())
        self.err = asyncio.create_task(self.child.stderr.read())
        if broken:
            await self.child.wait()
            if not self.child.returncode:
                raise ValueError("expected invalid startup")
            return
        init = await self.rpc(
            "initialize",
            dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="lab", version="1"),
            ),
        )
        self.row["protocol"] = init["protocolVersion"]
        self.row["capabilities"] = init["capabilities"]
        await self.rpc("notifications/initialized", {}, True)
        await self.surface()
        self.ready = True
        self.row["start_ms"].append((clock() - t) / 1e6)

    async def stop(self):
        self.ready = False
        if not self.child:
            return
        self.child.stdin.close()
        try:
            await asyncio.wait_for(self.child.wait(), 4)
        except TimeoutError:
            self.child.kill()
            await self.child.wait()
            self.row["forced_stop"] = True
        await self.reader
        error = await self.err
        if self.child.returncode:
            self.row.setdefault("startup_errors", []).append(
                [
                    next(
                        (
                            name
                            for name in ("SchemaError", "ImportError")
                            if name.encode() + b":" in error
                        ),
                        "other",
                    )
                ]
            )
        self.child = None
