# ruff: noqa: INP001, T201
# Fixed lab inputs and explicit behavioral/data-integrity oracles.
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "snapshot/benchmarks/rf01_concurrency.py"
    p.parent.mkdir(parents=True)
    p.write_bytes(
        (root / "lab/performance/benchmarks/rf01_concurrency.py").read_bytes()
    )
    env = dict(os.environ)
    env.pop("RF01_CHECKOUT", None)
    with patch.dict(os.environ, env, clear=True):
        spec = importlib.util.spec_from_file_location(
            "rf01_snapshot_without_helpers", p
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        try:
            module.SingleCall().setup("B0", "direct")
        except NotImplementedError:
            pass
        else:
            raise AssertionError(
                "default snapshot profile should skip opt-in lab suite"
            )
e = root / "lab/performance/rf01/evidence/asv-discovery-compatibility.json"
data = json.loads(e.read_text())
data["helper_absent_snapshot_import_and_opt_out_verified"] = True
e.write_text(json.dumps(data, indent=2) + "\n")
print("default snapshot import/skip verified")
