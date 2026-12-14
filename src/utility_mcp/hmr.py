"""Reload one trusted, stateless development provider on validated handler entry."""

import inspect
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from threading import Lock
from types import ModuleType

from utility_mcp.measurement import Measurement
from utility_mcp.registry import READ, Catalog, Tool

LOGGER = logging.getLogger(__name__)
SOURCE = Path(__file__).parent / "tools/calendar/nth_weekday_of_month.py"
TID = "calendar.compute.nth_weekday_of_month"
ALIASES = ("calendar.nth_weekday_of_month",)


@dataclass(frozen=True)
class Generation:
    """An admitted request keeps this catalog alive through its own strong reference."""

    catalog: Catalog
    number: int
    digest: str
    status: str = "active"


def _read() -> bytes:
    # Only the operator's checkout can supply code. No path or code comes from MCP.
    if SOURCE.resolve(strict=True) != SOURCE or not SOURCE.is_file():
        raise ValueError("Expected a regular provider file in the checkout")
    return SOURCE.read_bytes()


def _load(source: bytes) -> tuple[Tool, ...]:
    # A fresh globals dict keeps pending calls independent, even for A -> B -> A.
    module = ModuleType("utility_mcp.tools.calendar._development")
    module.__file__ = str(SOURCE)
    code = compile(source, str(SOURCE), "exec", dont_inherit=True)
    exec(code, vars(module))  # noqa: S102 - explicitly enabled, trusted local Python only
    primary = module.TOOL
    if primary.tid != TID or primary.aliases != ALIASES:
        raise ValueError("Calendar identities are fixed")
    extras = vars(module).get("EXTRA_TOOLS", ())
    if not isinstance(extras, tuple) or any(
        not re.fullmatch(r"calendar\.dev\.[a-z][a-z0-9_]*", tool.tid) or tool.aliases
        for tool in extras
    ):
        raise ValueError("Only unaliased calendar.dev tools may be added")
    tools = (primary, *extras)
    for tool in tools:
        if (
            not isinstance(tool, Tool)
            or tool.behavior != READ
            or not isinstance(tool.description, str)
            or not isinstance(tool.labels, tuple)
            or not all(isinstance(label, str) for label in tool.labels)
            or not inspect.isfunction(tool.run)
            or inspect.iscoroutinefunction(tool.run)
            or inspect.isgeneratorfunction(tool.run)
            or inspect.isasyncgenfunction(tool.run)
        ):
            raise ValueError("Expected a synchronous closed-world read function")
        json.dumps(tool.manifest(), allow_nan=False)
        inspect.signature(tool.run).bind(**tool.example_args)
    return tools


class DevelopmentCatalog:
    """Serialize publishers. Only pure read functions can retire by reference release."""

    def __init__(
        self,
        build: Callable[[tuple[Tool, ...]], Catalog],
        measurement: Measurement,
    ) -> None:
        self._build = build
        self._measurement = measurement
        self._lock = Lock()
        self._rejected: str | None = None
        source = _read()
        self.active = Generation(build(_load(source)), 1, sha256(source).hexdigest())

    def snapshot(self) -> Generation:
        """Prepare off to the side, publish once and leave execution outside the lock."""
        with self._lock:
            previous = self.active
            try:
                source = _read()
            except OSError, ValueError:
                LOGGER.warning(
                    "Calendar unavailable, retaining generation %d", previous.number
                )
                return replace(previous, status="unavailable")
            digest = sha256(source).hexdigest()
            if digest == self._rejected:
                return replace(previous, status="rejected")
            if digest == previous.digest:
                return previous
            try:
                tools = _load(source)
                catalog = self._build(tools)
            except Exception as error:  # noqa: BLE001 - isolate provider import and validation failures
                self._rejected = digest
                LOGGER.warning(
                    "Rejected calendar %s (%s), retaining generation %d",
                    digest,
                    type(error).__name__,
                    previous.number,
                )
                return replace(previous, status="rejected")
            try:
                self._prepare_publication(source, catalog)
            except Exception as error:  # noqa: BLE001 - retry transient storage failures next call
                LOGGER.warning(
                    "Calendar publication deferred (%s)", type(error).__name__
                )
                return replace(previous, status="deferred")
            self.active = Generation(catalog, previous.number + 1, digest)
            self._rejected = None
            LOGGER.info(
                "Published calendar generation %d (%s)", self.active.number, digest
            )
            return self.active

    def _prepare_publication(self, source: bytes, catalog: Catalog) -> None:
        if _read() != source:
            raise ValueError("Calendar changed during validation")
        additions = set(catalog.names).difference(self.active.catalog.names)
        if additions:
            self._measurement.register_names(additions)
