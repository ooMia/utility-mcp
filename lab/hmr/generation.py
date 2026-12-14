"""Lab-only trusted read fixtures with admission and retirement under one lock."""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from threading import Lock
from typing import Protocol

from utility_mcp.registry import READ, Catalog, Tool

_ENDPOINTS = {"list_tools", "exec_tool", "exec_read_tool", "exec_write_tool"}
_KINDS = {
    "dependency",
    "syntax-error",
    "repeat",
    "logic",
    "base",
    "edit",
    "add",
    "schema-error",
    "provider-error",
}


class Resource(Protocol):
    closed: bool

    def close(self) -> None: ...


def _tools(provider, kind: str) -> tuple[Tool, ...]:
    def echo(tid, field, handler):
        schema = {
            "type": "object",
            "properties": {field: {"type": "string"}},
            "required": [field],
            "additionalProperties": False,
        }
        if kind == "schema-error":
            schema["type"] = "not-a-type"
        return Tool(
            tid, "Echo the supplied string", (), schema, {field: "hello"}, handler, READ
        )

    stable = Tool(
        "fixture.stable",
        "Check availability",
        (),
        {"type": "object", "properties": {}, "additionalProperties": False},
        {},
        provider.stable,
        READ,
    )
    edit = (
        echo("fixture.edit", "value", provider.edited)
        if kind == "edit"
        else echo("fixture.edit", "text", provider.echo)
    )
    if kind == "add":

        def read(text):
            return provider.echo(text)

        return stable, edit, echo("fixture.hmr.read", "text", read)
    return stable, edit


@dataclass
class Generation:
    id: int
    catalog: Catalog
    provider: Resource
    readers: int = 0


def _prepare(path: Path, number: int) -> Generation:
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.keys() != {"kind", "token"}
        or not isinstance(data["kind"], str)
        or data["kind"] not in _KINDS
        or not isinstance(data["token"], str)
    ):
        raise ValueError("invalid candidate")
    kind = data["kind"]
    # A candidate never chooses an arbitrary module or workspace path.
    filename = "broken.py" if kind == "provider-error" else "provider.py"
    source = Path(__file__).parent / "fixtures" / filename
    spec = spec_from_file_location(f"fixture_{number}", source)
    if spec is None or spec.loader is None:
        raise ImportError(filename)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    provider = module.Provider(data["token"])
    provider.ordinal = 2 if kind == "logic" else 1
    try:
        tools = _tools(provider, kind)
        catalog = Catalog(None, tools)
        approved = {"fixture.stable", "fixture.edit"}
        if kind == "add":
            approved.add("fixture.hmr.read")
        if (
            _ENDPOINTS.intersection(catalog.names)
            or set(catalog.names) != approved
            or any(tool.behavior != READ or tool.aliases for tool in tools)
        ):
            raise ValueError("unapproved catalog")
        if (path.parent / "calendar.py").exists():
            from lab.performance.tunnel.source import load

            actual, digest = load(path.parent, kind)
            catalog = Catalog(None, (*tools, actual))
            provider.digest = digest
        return Generation(number, catalog, provider)
    except BaseException:
        provider.close()
        raise


def retire(gen):
    try:
        gen.provider.close()
    except Exception:
        logging.getLogger(__name__).exception(
            "Retirement failed for generation %s", gen.id
        )


class Manager:
    def __init__(self, root: Path):
        self._path = root / "candidate.json"
        self._active: Generation | None = _prepare(self._path, 1)
        self._publish = Lock()
        self._lock = Lock()
        self.completed: list[int] = []

    def activate(self) -> int:
        # Serialize publishers without blocking admission during candidate prep.
        with self._publish:
            previous = self._active
            if previous is None:
                raise RuntimeError("manager closed")
            candidate = _prepare(self._path, previous.id + 1)
            with self._lock:
                self._active = candidate
                idle = previous.readers == 0
        if idle:
            retire(previous)
        return candidate.id

    @contextmanager
    def pin(self) -> Iterator[Generation]:
        with self._lock:
            gen = self._active
            if gen is None:
                raise RuntimeError("manager closed")
            gen.readers += 1
        try:
            yield gen
        finally:
            with self._lock:
                self.completed.append(gen.id)
                del self.completed[:-128]
                gen.readers -= 1
                last = self._active is not gen and gen.readers == 0
            if last:
                retire(gen)

    def close(self) -> None:
        with self._publish, self._lock:
            previous = self._active
            self._active = None
            idle = previous and previous.readers == 0
        if idle:
            retire(previous)
