"""Local-only proxy lifecycle and HTTP transport."""

import asyncio
import json
import os
import shlex
import shutil
import signal
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx2

from lab.performance.p5.wire import ProtocolClient


def check(value, reason):
    if not value:
        raise ValueError(reason)


class Tunnel(ProtocolClient):
    def __init__(self, root, row):
        self.root = root
        self.row = row
        self.child = None
        self.ready = False
        self.seq = 0

    def events(self):
        path = self.root / "events"
        if not path.exists():
            return []
        return [
            json.loads(line)
            for line in path.read_text().splitlines(keepends=True)
            if line.endswith("\n")
        ]

    async def health(self, component):
        return (await self.http.get(self.health_base + "/health/" + component)).json()

    async def rpc(self, method, params, notify=False):
        self.seq += 1
        key = self.seq
        packet = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            packet["id"] = key
        r = await self.http.post(self.url, json=packet)
        r.raise_for_status()
        if notify:
            return
        data = r.json()
        check(
            data.get("id") == key and "result" in data,
            "invalid rpc " + method + str(data.get("error", ""))[:100],
        )
        return data["result"]

    async def handshake(self):
        result = await self.rpc(
            "initialize",
            dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="lab", version="1"),
            ),
        )
        check(result["protocolVersion"] == "2025-11-25", "protocol")
        await self.rpc("notifications/initialized", {}, True)
        await self.surface()
        self.first_call = self.row["calls"]
        self.row["initializes"] += 1
        self.ready = True

    async def start(self, broken=False):
        command = shlex.join(
            [
                sys.executable,
                "-m",
                "lab.performance.tunnel.child",
                str(self.root),
                self.row["mode"],
                "on" if self.row["measure"] else "off",
            ]
        )
        await self.start_proxy(
            [
                shutil.which("tunnel-client"),
                "dev",
                "proxy",
                "--backend",
                "go",
                "--listen",
                "127.0.0.1:0",
                "--health-listen-addr",
                "127.0.0.1:0",
                "--mcp-command",
                command,
                "--print-json",
            ],
            env=dict(
                HOME=str(self.root), XDG_STATE_HOME=str(self.root), PATH=os.defpath
            ),
            broken=broken,
        )

    async def start_proxy(self, argv, *, env, broken=False):
        """Use the same connection checks for LAB commands and the product CLI."""
        self.ready = False
        self.offset = len(self.events())
        self.http = httpx2.AsyncClient(trust_env=False, timeout=15)
        self.child = await asyncio.create_subprocess_exec(
            *argv,
            env=env,
            stdout=-1,
            stderr=-1,
            start_new_session=True,
        )
        self.err = asyncio.create_task(self.child.stderr.read())
        self.row["pids"].append(self.child.pid)
        buf = b""
        while True:
            line = await self.child.stdout.readline()
            if not line:
                raise RuntimeError((await self.err)[-400:].decode(errors="replace"))
            buf += line
            if line.rstrip().endswith(b"}"):
                break
        info = json.loads(buf)
        for k in ("mcp_url", "health_url"):
            url = urlsplit(info[k])
            check(
                url.scheme == "http" and url.hostname == "127.0.0.1",
                "nonlocal endpoint",
            )
        self.url = info["mcp_url"]
        self.health_base = info["health_url"].rsplit("/", 1)[0]
        self.row["backend"] = info["backend"]
        self.row["plane"] = info["control_plane_transport"]
        if not broken:
            await self.handshake()

    async def replace(self, broken=False, crash=False, guard=False):
        self.ready = False
        events = self.events()
        self.offset = len(events)
        pid = [e[2] for e in events if e[0] == "spawn"][-1]
        check(
            Path(f"/proc/{pid}/stat").read_text().split()[3] == str(self.child.pid),
            "unexpected child",
        )
        os.kill(pid, signal.SIGKILL if crash else signal.SIGUSR1)
        while not any(e[0] == "spawn" for e in self.events()[self.offset :]):
            check(self.child.returncode is None, "proxy exited")
            await asyncio.sleep(0.01)
        if guard:
            try:
                await self.rpc("tools/list", {})
            except httpx2.HTTPStatusError as e:
                self.row["guard_status"] = e.response.status_code
                check(e.response.status_code == 409, "guard status")
            else:
                raise ValueError("unguarded")
        if not broken:
            await self.handshake()

    async def wait_for_records(self):
        """The proxy may kill the child before its asynchronous writer drains."""
        expected = self.row["calls"] - self.first_call
        if not expected:
            return
        boot = next(e[1] for e in reversed(self.events()) if e[0] == "spawn")
        db = self.root / f"calls-{boot}.sqlite3"
        started = monotonic()
        observed = None
        try:
            with closing(
                sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.1)
            ) as conn:
                while True:
                    observed = conn.execute(
                        "SELECT count(*) FROM calls JOIN responses USING(call_id)"
                    ).fetchone()[0]
                    if observed >= expected or monotonic() - started >= 3:
                        break
                    await asyncio.sleep(0.005)
        except sqlite3.Error as exc:
            self.row.setdefault("drain_errors", []).append(type(exc).__name__)
        self.row.setdefault("drains", []).append(
            dict(
                boot=boot,
                expected=expected,
                observed=observed,
                ms=(monotonic() - started) * 1000,
            )
        )

    async def stop(self):
        was_ready = self.ready
        self.ready = False
        if hasattr(self, "http"):
            await self.http.aclose()
        if self.child:
            if self.child.returncode is None:
                try:
                    if was_ready and self.row["measure"]:
                        await self.wait_for_records()
                finally:
                    if self.child.returncode is None:
                        self.child.terminate()
            try:
                await asyncio.wait_for(self.child.wait(), 6)
            except TimeoutError:
                self.row["forced_stop"] = True
                os.killpg(self.child.pid, signal.SIGKILL)
                await self.child.wait()
            self.row["stderr_tail"] = (await self.err)[-260:].decode(errors="replace")
            self.child = None
