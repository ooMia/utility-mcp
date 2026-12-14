#!/usr/bin/env bash
set -euo pipefail
rev=${1:?Pass a full Git revision}
[[ "$rev" =~ ^[0-9a-f]{40}$ ]] || exit 2
image="utility-mcp:$rev"
# The container gets loopback and temporary filesystems only. No host volumes or keys.
[[ "$(docker image inspect "$image" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" == "$rev" ]]
docker run --pull=never --rm --init -i --network=none --read-only --user 1000:1000 \
  --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp \
  --tmpfs /workspace:uid=1000,gid=1000,mode=0700 \
  --tmpfs /state/production:uid=1000,gid=1000,mode=0700 \
  --tmpfs /observer:uid=1000,gid=1000,mode=0700 \
  -w /workspace --entrypoint /usr/local/bin/start-workspace \
  -e UTILITY_MCP_INSTANCE_MODE=production \
  -e UTILITY_MCP_MEASUREMENT_FILE=/state/production/measurement.sqlite3 \
  -e UTILITY_MCP_RW_ROOT=/workspace -e UTILITY_MCP_GIT_ROOT=/workspace \
  -e UTILITY_MCP_SYMBOL_ROOT=/workspace -e UTILITY_MCP_AST_GREP=/usr/local/bin/ast-grep \
  -e UTILITY_MCP_TRAIL=/usr/local/bin/trail -e UTILITY_MCP_SG_PY=1 \
  -e NODEPULSE_LOCAL=1 -e NODEPULSE_DB_PATH=/observer/observer.db \
  -e NODEPULSE_USAGE_EXECUTABLE=/usr/local/bin/utility-mcp-usage \
  -e NODEPULSE_MEASUREMENT_DB=/state/production/measurement.sqlite3 \
  -e FASTMCP_CHECK_FOR_UPDATES=off "$image" python3 -I - <<'PY'
import itertools
import json
import os
import signal
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import httpx2

signal.alarm(60)
assert Path(".git/index").is_file()
marker = Path("marker")
marker.write_text("staged")
subprocess.run(["git", "add", "marker"], check=True)
index = Path(".git/index").read_bytes()
marker.write_text("unstaged")
subprocess.run(["start-workspace", "true"], check=True)
assert Path(".git/index").read_bytes() == index
assert marker.read_text() == "unstaged"
denied = subprocess.run(
    ["python3", "-I", "-m", "utility_mcp.server"], input=b"", capture_output=True,
    env=dict(os.environ, UTILITY_MCP_HMR="1"), timeout=12,
)
assert denied.returncode and b"requires development" in denied.stderr, denied.stderr
db = Path(os.environ["UTILITY_MCP_MEASUREMENT_FILE"])
assert not db.exists()
proxy = subprocess.Popen(
    ["tunnel-client", "dev", "proxy", "--backend", "go", "--listen", "127.0.0.1:0",
     "--health-listen-addr", "127.0.0.1:0", "--mcp-command", "python3 -I -m utility_mcp.server",
     "--print-json"], stdout=subprocess.PIPE, text=True,
)
try:
    buf = ""
    for line in proxy.stdout:
        buf += line
        if line.rstrip().endswith("}"):
            break
    url = json.loads(buf)["mcp_url"]
    assert urlsplit(url).hostname == "127.0.0.1"
    sequence = itertools.count(1)
    with httpx2.Client(trust_env=False, timeout=12) as http:
        def rpc(method, params):
            packet = dict(jsonrpc="2.0", method=method, params=params)
            if not method.startswith("notifications/"):
                packet["id"] = next(sequence)
            response = http.post(url, json=packet)
            response.raise_for_status()
            if "id" in packet:
                body = response.json()
                assert body["id"] == packet["id"] and "result" in body, body
                return body["result"]

        rpc("initialize", dict(protocolVersion="2025-11-25", capabilities={}, clientInfo=dict(name="smoke", version="1")))
        rpc("notifications/initialized", {})
        assert len(rpc("tools/list", {})["tools"]) == 4
        tools = rpc("tools/call", dict(name="list_tools", arguments={}))["structuredContent"]["tools"]
        calendar = next(t for t in tools if t["tid"] == "calendar.compute.nth_weekday_of_month")
        assert any(t["tid"] == "git.status.pygit2" for t in tools)
        for tid, args in [(calendar["aliases"][0], calendar["example_args"]), ("git.status.pygit2", {})]:
            result = rpc("tools/call", dict(name="exec_read_tool", arguments=dict(tid=tid,args=args)))
            assert not result.get("isError"), result
            if tid.startswith("git."):
                assert result["structuredContent"]["entries"]
            assert "utility-mcp/catalog" not in result.get("_meta", {})
            if tid.startswith("calendar."):
                assert result["structuredContent"] == {"date":"2026-12-09"}
        with closing(sqlite3.connect(db)) as store:
            for _ in range(100):
                if store.execute("SELECT count(*) FROM responses").fetchone() == (3,):
                    break
                time.sleep(0.02)
            assert store.execute("PRAGMA user_version").fetchone() == (3,)
            assert store.execute("SELECT count(*) FROM observations").fetchone() == (3,)
            assert store.execute("SELECT count(*) FROM calls JOIN responses USING(call_id)").fetchone() == (3,)
            assert not store.execute("SELECT 1 FROM sqlite_schema WHERE name='catalog_calls'").fetchall()
            assert store.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        ui = subprocess.Popen(["/opt/ui/bin/python3","-m","uvicorn","web:app","--host","127.0.0.1","--port","8000"],cwd="/app")
        try:
            for _ in range(80):
                try:
                    health = http.get("http://127.0.0.1:8000/api/health")
                except httpx2.ConnectError:
                    time.sleep(0.1)
                    continue
                health.raise_for_status()
                break
            else:
                raise RuntimeError("Observer did not start")
            assert http.get("http://127.0.0.1:8000/").status_code == 200
            print(f"OK workspace index preserved, static proxy, {len(tools)} tools, 3 SQLite pairs, HMR denied, Observer healthy")
        finally:
            ui.terminate()
            ui.wait(timeout=6)
finally:
    proxy.terminate()
    proxy.wait(timeout=8)
PY
