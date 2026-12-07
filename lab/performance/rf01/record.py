# ruff: noqa: INP001, S603, T201
"""Capture an exact fixed lab command, timestamps, output and exit status."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

out = Path(os.environ.get("RF01_OUTPUT", str(Path(__file__).with_name("evidence"))))
out.mkdir(parents=True, exist_ok=True)
label = sys.argv[1]
command = sys.argv[2:]
started = datetime.now(UTC).isoformat()
with (out / (label + ".log")).open("w") as log:
    result = subprocess.run(
        command, stdout=log, stderr=subprocess.STDOUT, check=False, timeout=3600
    )
(out / (label + "-receipt.json")).write_text(
    json.dumps(
        {
            "command": command,
            "cwd": str(Path.cwd()),
            "start": started,
            "end": datetime.now(UTC).isoformat(),
            "exit_code": result.returncode,
        },
        indent=2,
    )
    + "\n"
)
print(label, result.returncode)
raise SystemExit(result.returncode)
