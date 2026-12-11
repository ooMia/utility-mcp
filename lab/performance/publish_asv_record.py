"""Publish a verified ASV archive to a separate durable JSONL store.

The command's exit code describes persistence, not benchmark success. Raw
archives remain the recovery authority. This is an explicit offline step;
it neither runs ASV nor changes the source archive.
"""

# ruff: noqa: INP001

import argparse
import json
from pathlib import Path
from typing import Any

from append_run_record import RunStoreError, append_run_record
from collect_asv_results import ArchiveValidationError, collect_asv_record

_STATES = ("measured", "failed", "skipped", "missing", "unselected")


def _failure(
    archive: Path,
    stage: str,
    code: str,
    *,
    may_have_appended: bool = False,
) -> dict[str, object]:
    return {
        "status": "failed",
        "stage": stage,
        "code": code,
        "recovery_path": str(archive),
        "may_have_appended": may_have_appended,
    }


def _outcome(record: dict[str, Any]) -> dict[str, object]:
    result = record["result"]
    counts = dict.fromkeys(_STATES, 0)
    for env in result["environments"]:
        for state in _STATES:
            counts[state] += env["counts"][state]
    measurement_succeeded = None
    if record["mode"] == "formal":
        measurement_succeeded = (
            record["exit_code"] == 0
            and result["measurement_state"] == "complete"
            and counts["measured"] > 0
            and counts["failed"] == 0
        )
    return {
        "mode": record["mode"],
        "process_exit_code": record["exit_code"],
        "measurement_state": result["measurement_state"],
        "measurement_succeeded": measurement_succeeded,
        "case_counts": counts,
    }


def publish_asv_record(archive: Path, store: Path) -> dict[str, object]:
    """Persist exactly one collected record; retain original evidence."""
    try:
        source = archive.resolve()
        if store.resolve().is_relative_to(source) or store.absolute().is_relative_to(
            source
        ):
            return _failure(archive, "preflight", "destination_inside_archive")
    except OSError, RuntimeError, ValueError:
        return _failure(archive, "preflight", "invalid_path")

    try:
        record = collect_asv_record(archive)
    except ArchiveValidationError:
        return _failure(archive, "collect", "invalid_archive")

    outcome = _outcome(record)
    try:
        receipt = append_run_record(store, record, recovery_path=archive)
    except RunStoreError as error:
        return _failure(
            archive,
            "append",
            error.code,
            may_have_appended=error.may_have_appended,
        )
    return {"status": "persisted", **outcome, "receipt": receipt}


def main() -> int:
    """Publish to an explicitly supplied existing-parent destination."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    result = publish_asv_record(args.archive, args.store)
    print(json.dumps(result, allow_nan=False, sort_keys=True))  # noqa: T201
    return 0 if result["status"] == "persisted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
