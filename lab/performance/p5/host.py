"""Isolated Codex app-server test. No inference, credentials or production config."""

import asyncio
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .matrix import MODES
from .runner import Manager, SchemaError, save


async def probe(root, mode):
    save(root, "base", "old")
    repo = Path.cwd()
    (root / "config.toml").write_text(f"""[mcp_servers.p5]
command = {json.dumps(sys.executable)}
cwd = {json.dumps(str(repo))}
args = ["-m","lab.hmr.server",{json.dumps(str(root))},"{mode}","off"]
""")
    proc = await asyncio.create_subprocess_exec(
        "codex",
        "app-server",
        cwd=root,
        env={
            "OPENAI_BASE_URL": "http://127.0.0.1:1/v1",
            "PATH": os.environ["PATH"],
            "HOME": str(root),
            "CODEX_HOME": str(root),
        },
        stdin=-1,
        stdout=-1,
    )
    seq = 0

    async def rpc(method, **params):
        nonlocal seq
        seq += 1
        proc.stdin.write(
            json.dumps(dict(id=seq, method=method, params=params)).encode() + b"\n"
        )
        while True:
            msg = json.loads(await proc.stdout.readline())
            if msg.get("id") == seq:
                if "error" in msg:
                    raise ValueError(msg["error"])
                return msg["result"]

    try:
        await rpc(
            "initialize",
            clientInfo=dict(name="p5", version="1"),
            capabilities=dict(experimentalApi=True),
        )
        proc.stdin.write(b'{"method":"initialized"}\n')
        thread = (await rpc("thread/start", ephemeral=True, cwd=str(root)))["thread"][
            "id"
        ]

        async def call(tool, **args):
            result = await rpc(
                "mcpServer/tool/call",
                threadId=thread,
                server="p5",
                tool=tool,
                arguments=args,
            )
            return json.loads(result["content"][0]["text"])

        tid = "fixture.hmr.read"
        assert not (await call("list_tools", query=tid))["tools"]
        for n, kind in enumerate(
            ["add", "schema-error", "edit", "logic", "add", "base"]
        ):
            start = perf_counter()
            save(root, kind, str(n))
            if mode == "hmr":
                (root / "activate").touch()
                reply = root / "reply"
                while not reply.exists():
                    await asyncio.sleep(0.005)
                status, gen, _ = reply.read_text().split()
                reply.unlink()
                assert status == (
                    "SchemaError" if kind == "schema-error" else "accepted"
                )
            else:
                status, gen = "restart", None
                if mode == "preflight-restart":
                    try:
                        Manager(root).close()
                    except SchemaError:
                        if kind != "schema-error":
                            raise
                        status = "rejected"
                    else:
                        assert kind != "schema-error"
                if status == "restart":
                    with (root / "config.toml").open("a") as cfg:
                        cfg.write(f'env.P5_REV_{n} = "{n}"\n')
                    await rpc("config/mcpServer/reload")
                    thread = (await rpc("thread/start", ephemeral=True, cwd=str(root)))[
                        "thread"
                    ]["id"]
                    if kind == "schema-error":
                        try:
                            await call("list_tools", query=tid)
                        except ValueError as exc:
                            print(mode, kind, "unavailable", str(exc)[:150], flush=True)
                            continue
                        raise AssertionError("invalid startup succeeded")
            tools = (await call("list_tools", query=tid))["tools"]
            added = kind in ("add", "schema-error")
            assert bool(tools) == added
            data = await call(
                "exec_read_tool",
                tid=tid if added else "fixture.edit",
                args={"value" if kind == "edit" else "text": "monday"},
            )
            assert data == dict(
                token="0" if kind == "schema-error" else str(n),
                date="2026-01-12" if kind == "logic" else "2026-01-05",
            ), data
            print(
                mode,
                kind,
                status,
                gen,
                round(1000 * (perf_counter() - start), 2),
                flush=True,
            )
    finally:
        proc.stdin.close()
        await proc.wait()


async def main():
    for mode in MODES:
        with TemporaryDirectory() as d:
            await asyncio.wait_for(probe(Path(d), mode), 60)


if __name__ == "__main__":
    asyncio.run(main())
