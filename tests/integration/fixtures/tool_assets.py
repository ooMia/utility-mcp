"""Neutral descriptors shared by transport and observation boundary tests."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace

import pytest
from jsonschema.exceptions import ValidationError

from utility_mcp.registry import MUTATE, READ, Object, Tool, ToolBehavior

BASE_TID = "fixture.base"
EXTRA_TID = "fixture.echo"
READ_TID = "fixture.read"
LEGACY_TID = "fixture.legacy"
EXAMPLE = {"text": "hello"}
SCHEMA = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


def echo_handler(text: str) -> Object:
    if text == "__raise_key_error__":
        raise KeyError("fixture failure")
    if text == "__raise_validation_error__":
        raise ValidationError("fixture failure")
    if text == "__raise__":
        raise RuntimeError("fixture failure")
    nonfinite = {
        "__nan__": float("nan"),
        "__inf__": float("inf"),
        "__negative_inf__": -float("inf"),
    }
    return {"value": nonfinite[text]} if text in nonfinite else {"text": text}


def make_neutral_tool(
    tid: str, *, handler: Callable[..., Object], behavior: ToolBehavior
) -> Tool:
    return Tool(
        tid,
        "Return the supplied text",
        ("sample",),
        deepcopy(SCHEMA),
        EXAMPLE.copy(),
        handler,
        behavior=behavior,
    )


def neutral_tools() -> tuple[Tool, ...]:
    return (
        make_neutral_tool(BASE_TID, handler=echo_handler, behavior=MUTATE),
        replace(
            make_neutral_tool(EXTRA_TID, handler=echo_handler, behavior=MUTATE),
            description="Echo fixture",
            labels=("echo",),
        ),
        replace(
            make_neutral_tool(READ_TID, handler=echo_handler, behavior=READ),
            aliases=(LEGACY_TID,),
        ),
    )


@pytest.fixture
def advertised_manifest() -> Object:
    return {
        "tid": "fixture.read",
        "aliases": ["fixture.legacy"],
        "access": "read",
        "effect": "read",
        "world": "closed",
        "description": "Return the supplied text",
        "labels": ["sample"],
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "example_args": {"text": "hello"},
    }
