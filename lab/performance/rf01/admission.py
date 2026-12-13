# ruff: noqa: INP001, ANN001, ANN201, ANN202, ANN204, ANN205, ARG005, PLR0913, PLR0917
# Lab fixtures and trusted CLI inputs; no production policy exceptions.
"""Lab-only admission; production Catalog and registration remain unchanged."""

import asyncio
from collections.abc import Callable
from functools import partial

import anyio
from jsonschema.exceptions import ValidationError

from utility_mcp.execution import dispatch
from utility_mcp.mcp_adapter import result
from utility_mcp.registry import (
    AccessDeniedError,
    AccessMode,
    Catalog,
    InvalidToolArgumentsError,
    Object,
    RegistryError,
    ToolUnavailableError,
    World,
)


class Admission:
    """Admit only explicitly classified domains; keep legacy validation semantics."""

    def __init__(
        self,
        catalog: Catalog,
        classification: dict[str, str | None],
        cap: int = 2,
        queue_limit: int = 64,
        on_phase: Callable[[str, str], None] = lambda p, t: None,
    ):
        self.catalog = catalog
        self.classification = classification
        self.domains = {
            x: anyio.Lock() for x in set(classification.values()) if x is not None
        }
        self.workers = anyio.CapacityLimiter(cap)
        self.cap = cap
        self.queue_limit = queue_limit
        self.pending = 0
        self.active_workers = 0
        self.peak_workers = 0
        self.on_phase = on_phase

    def _validate(self, tid: str, args: Object, access: AccessMode | None) -> str:
        canonical = self.catalog.names.get(tid, tid)
        if canonical not in self.catalog.active_tids():
            raise ToolUnavailableError(tid)
        behavior = self.catalog.tools[canonical].behavior
        if access is not None and (
            behavior.access is not access or behavior.world is not World.CLOSED
        ):
            raise AccessDeniedError(tid)
        try:
            self.catalog.validators[canonical].validate(args)
        except ValidationError as exc:
            raise InvalidToolArgumentsError(tid) from exc
        if canonical not in self.classification:
            raise AccessDeniedError("NOT_VERIFIED")
        return canonical

    @staticmethod
    def _error(exc):
        codes = {
            RegistryError: "registry_unavailable",
            ToolUnavailableError: "unknown_tool",
            AccessDeniedError: "access_denied",
            InvalidToolArgumentsError: "invalid_args",
        }
        return result({"error": codes[type(exc)]}, error=True)

    async def execute(self, tid: str, args: Object, access: AccessMode | None):
        """Keep task ownership until the actual worker exits, even on native cancel."""
        try:
            canonical = self._validate(tid, args, access)
        except (
            RegistryError,
            ToolUnavailableError,
            AccessDeniedError,
            InvalidToolArgumentsError,
        ) as exc:
            return self._error(exc)
        domain = self.classification[canonical]
        if domain is None:
            return dispatch(self.catalog, tid, args, access)
        if self.pending >= self.queue_limit + self.cap:
            return result({"error": "resource_exhausted"}, error=True)
        self.pending += 1
        state = {"running": False}
        # The retained child owns both domain and capacity, not the cancelled caller.
        child = asyncio.create_task(
            self._run(tid, canonical, args, access, domain, state)
        )
        child.add_done_callback(self._release_pending)
        try:
            return await asyncio.shield(child)
        except asyncio.CancelledError:
            if not state["running"]:
                child.cancel()
            self.on_phase("draining", canonical)
            with anyio.CancelScope(shield=True):
                while not child.done():
                    try:
                        await asyncio.shield(child)
                    except asyncio.CancelledError:
                        continue
            # Retrieve a completed child's exception so shutdown has no unhandled task.
            if not child.cancelled():
                child.exception()
            raise

    async def _run(self, tid, canonical, args, access, domain, state):
        try:
            self.on_phase("queued", canonical)
            async with self.domains[domain], self.workers:
                self._validate(canonical, args, access)
                state["running"] = True
                self.active_workers += 1
                self.peak_workers = max(self.peak_workers, self.active_workers)
                self.on_phase("admitted", canonical)
                try:
                    return await anyio.to_thread.run_sync(
                        partial(dispatch, self.catalog, tid, args, access),
                        abandon_on_cancel=False,
                    )
                finally:
                    self.active_workers -= 1
                    self.on_phase("finished", canonical)
        except (
            RegistryError,
            ToolUnavailableError,
            AccessDeniedError,
            InvalidToolArgumentsError,
        ) as exc:
            return self._error(exc)

    def _release_pending(self, _task) -> None:
        self.pending -= 1
