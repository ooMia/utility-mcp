# ruff: noqa: INP001, S101, PT018, PLR2004, T201
# Fixed lab inputs and explicit behavioral/data-integrity oracles.
import ast
import itertools
import json
import math
import statistics
from pathlib import Path

from lab.performance.analyze_rf01 import paired

E = Path(__file__).with_name("rf01") / "evidence"
raw = next((E / "corrected/asv-raw").rglob("04c70c19-*.json"))
data = json.loads(raw.read_text())
columns = data["result_columns"]
values = data["results"]["rf01_concurrency.SingleCall.time_single_call"]
assert len(values) <= len(columns) and len(values) > columns.index("samples")
fields = dict(itertools.zip_longest(columns, values, fillvalue=None))
parameters = list(
    itertools.product(
        *[[ast.literal_eval(v) for v in axis] for axis in fields["params"]]
    )
)
assert len(parameters) == 21
rows = []
for i, (mode, boundary) in enumerate(parameters):
    samples = fields["samples"][i]
    median = fields["result"][i]
    assert len(samples) == fields["stats_repeat"][i] == 25
    assert fields["stats_number"][i] == 16
    assert median is not None and math.isfinite(median) and median > 0
    assert math.isclose(median, statistics.median(samples), rel_tol=1e-12)
    row = {
        "mode": mode,
        "boundary": boundary,
        "median_us": median * 1e6,
        "q25_us": fields["stats_q_25"][i] * 1e6,
        "q75_us": fields["stats_q_75"][i] * 1e6,
        "ci99_us": [fields["stats_ci_99_a"][i] * 1e6, fields["stats_ci_99_b"][i] * 1e6],
        "samples": 25,
        "number": 16,
    }
    rows.append(row)
(E / "asv-summary.json").write_text(
    json.dumps(
        {
            "commit": data["commit_hash"],
            "cases": 21,
            "samples_per_case": 25,
            "number": 16,
            "timed_calls_per_case": 400,
            "timing_boundary": "ASV reports setup re-run between each of 16 individually timed calls/sample",
            "rows": rows,
        },
        indent=2,
    )
    + "\n"
)
analysis = json.loads((E / "analysis.json").read_text())
a = [
    c
    for c in analysis["cell_summaries"]
    if c["mode"] == "B1"
    and c["cap"] == 2
    and c["concurrency"] == 4
    and c["workload"] == "mixed"
]
b = [
    c
    for c in analysis["cell_summaries"]
    if c["mode"] == "B2"
    and c["cap"] == 2
    and c["concurrency"] == 4
    and c["workload"] == "mixed"
]
extra = {
    field: paired(a, b, field)
    for field in ("throughput", "p95_ns", "session_rss_peak_kib")
}
(E / "b2-vs-b1.json").write_text(json.dumps(extra, indent=2) + "\n")
print("ASV21cases25samples16calls; all finite; raw medians verified")
for row in rows:
    print(row["mode"], row["boundary"], round(row["median_us"], 3))
print("B2_vs_B1", json.dumps(extra))
print("TRAIL", (E / "trail-direct-controls.json").read_text())
