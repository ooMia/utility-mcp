"""LAB entrypoint. Each replacement claims a fresh database and boot ID."""

import json
import os
import signal
import sys
import threading
import time
import uuid
from pathlib import Path

root = Path(sys.argv[1])
boot = uuid.uuid4().hex
os.environ.update(
    UTILITY_MCP_INSTANCE_MODE="test",
    UTILITY_MCP_MEASUREMENT_FILE=str(root / f"calls-{boot}.sqlite3"),
    FASTMCP_CHECK_FOR_UPDATES="off",
    P5_BOOT=boot,
)


def event(name):
    with (root / "events").open("a") as f:
        print(json.dumps([name, boot, os.getpid(), time.monotonic_ns()]), file=f)


event("spawn")

source = os.dup(0)
reader, writer = os.pipe()
os.dup2(reader, 0)
os.close(reader)


def forward():
    while data := os.read(source, 65536):
        while data:
            data = data[os.write(writer, data) :]
    os.close(writer)


threading.Thread(target=forward, daemon=True).start()
signal.signal(signal.SIGUSR1, lambda *_: os.close(writer))
try:
    from lab.hmr.server import serve

    serve(root, sys.argv[2] == "H0", sys.argv[3] == "on")
except Exception as e:
    event(type(e).__name__)
    raise
finally:
    event("exit")
