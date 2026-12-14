"""Best-effort observation of completed application invocations."""

import json
import math
from collections.abc import Callable
from contextlib import suppress
from time import monotonic_ns, time_ns
from typing import Protocol
from uuid import uuid7

from mcp.types import CallToolResult

from utility_mcp.observation.models import (
    CaptureStatus,
    CompletedObservation,
    MetadataOnly,
    StoreBinding,
)

_MAX_INTEGER_BITS = 4096
_INTERRUPTED = "tool_execution_interrupted"
_EXECUTION_FAILED = "tool_execution_failed"


class _Recorder(Protocol):
    @property
    def binding(self) -> StoreBinding | None: ...

    def try_submit(self, event: CompletedObservation) -> bool: ...

    def report_failure(self, reason: str) -> None: ...


def _text_bytes(value: object, remaining: int) -> int:
    if isinstance(value, str):
        if len(value) > remaining:
            raise ValueError("observation envelope text limit exceeded")
        return len(value.encode())
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("observation envelope number is non-finite")
    elif isinstance(value, int):
        if value.bit_length() > _MAX_INTEGER_BITS:
            raise ValueError("observation envelope integer limit exceeded")
    elif value is not None:
        raise TypeError("observation envelope is not JSON-compatible")
    return 0


def _preflight_json(
    value: object, *, max_depth: int, max_nodes: int, max_text_bytes: int
) -> None:
    pending = [(value, 0)]
    nodes_left = max_nodes
    text_budget = max_text_bytes
    while pending:
        item, depth = pending.pop()
        nodes_left -= 1
        if depth > max_depth or nodes_left < 0:
            raise ValueError("observation envelope traversal limit exceeded")
        if isinstance(item, dict):
            if 2 * len(item) + len(pending) > nodes_left:
                raise ValueError("observation envelope node limit exceeded")
            for key, entry in item.items():
                if not isinstance(key, str):
                    raise TypeError("observation envelope key is not a string")
                pending.extend(((key, depth + 1), (entry, depth + 1)))
        elif isinstance(item, (list, tuple)):
            if len(item) + len(pending) > nodes_left:
                raise ValueError("observation envelope node limit exceeded")
            pending.extend((entry, depth + 1) for entry in item)
        else:
            text_budget -= _text_bytes(item, text_budget)
            if text_budget < 0:
                raise ValueError("observation envelope text limit exceeded")


def safe_envelope_size(
    value: object,
    *,
    max_bytes: int = 1048576,
    max_depth: int = 64,
    max_nodes: int = 8192,
) -> int | None:
    """Return compact JSON bytes when they can be counted within the budgets."""
    try:
        _preflight_json(
            value, max_depth=max_depth, max_nodes=max_nodes, max_text_bytes=max_bytes
        )
        encoder = json.JSONEncoder(
            ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
        size = 0
        for chunk in encoder.iterencode(value):
            size += len(chunk.encode())
            if size > max_bytes:
                return None
    except ValueError, TypeError, RuntimeError:
        return None
    return size


def _notify_failure(recorder: _Recorder) -> None:
    with suppress(Exception):  # Diagnostics cannot affect primary execution.
        recorder.report_failure("capture_failed")


def _error_code(response: CallToolResult | None) -> str | None:
    if response is None:
        return _INTERRUPTED
    if not response.is_error:
        return None
    detail = response.structured_content or {}
    code = detail.get("error")
    return code if isinstance(code, str) and code else _EXECUTION_FAILED


def observe_invocation(
    recorder: _Recorder,
    endpoint: str,
    arguments: object,
    invoke: Callable[[None], CallToolResult],
    *,
    tid: str | None = None,
) -> CallToolResult:
    """Observe one completed call without interfering with the application result."""
    capture = None
    try:
        binding = recorder.binding
        if binding is not None:
            capture = (
                binding,
                monotonic_ns(),
                time_ns() // 1000,
                safe_envelope_size(arguments),
            )
    except Exception:  # noqa: BLE001 - observation startup is best effort
        _notify_failure(recorder)
    if capture is None:
        return invoke(None)

    binding, start, start_us, request_bytes = capture
    response = None
    try:
        response = invoke(None)
        return response
    finally:
        try:
            duration = monotonic_ns() - start
            body = None if response is None else response.structured_content
            response_bytes = None if body is None else safe_envelope_size(body)
            recorder.try_submit(
                CompletedObservation(
                    uuid7(),
                    binding.server_instance_id,
                    endpoint,
                    tid,
                    start_us,
                    duration,
                    request_bytes,
                    response_bytes,
                    _error_code(response),
                    MetadataOnly(CaptureStatus.NOT_ALLOWED),
                ),
            )
        except Exception:  # noqa: BLE001 - observation cannot mask a tool result or interruption
            _notify_failure(recorder)
