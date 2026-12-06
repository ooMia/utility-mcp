"""Catalog of trusted handlers with an optional operator-managed allowlist."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from jsonschema.exceptions import ValidationError
from jsonschema.validators import Draft202012Validator

Object = dict[str, Any]

TID_KEY = "tid"
DESCRIPTION_KEY = "description"
LABELS_KEY = "labels"
INPUT_SCHEMA_KEY = "input_schema"
EXAMPLE_ARGS_KEY = "example_args"
DUPLICATE_TID_MESSAGE = "Duplicate tool tid"
UTF8_ENCODING = "utf-8"
DEFAULT_QUERY = ""


__all__ = [
    "Catalog",
    "InvalidToolArgumentsError",
    "Object",
    "RegistryError",
    "Tool",
    "ToolUnavailableError",
]


class AccessDeniedError(Exception):
    """The endpoint does not permit this operation."""


class AccessMode(StrEnum):
    READ = "read"
    WRITE = "write"


class Effect(StrEnum):
    READ = "read"
    APPEND = "append"
    ENSURE = "ensure"
    MUTATE = "mutate"
    RECONCILE = "reconcile"


class World(StrEnum):
    CLOSED = "closed"
    OPEN = "open"


@dataclass(frozen=True)
class ToolBehavior:
    effect: Effect
    world: World = World.CLOSED

    @property
    def access(self) -> AccessMode:
        """Derive authority from the registered effect."""
        return AccessMode.READ if self.effect is Effect.READ else AccessMode.WRITE


READ = ToolBehavior(Effect.READ)
MUTATE = ToolBehavior(Effect.MUTATE)


@dataclass(frozen=True)
class Tool:
    """신뢰된 도구의 메타데이터와 실행 핸들러를 정의한다.

    입력 스키마와 예제 인자를 보관하고 검색에 필요한 메타데이터를 제공한다.
    인스턴스 생성 후 필드의 재할당은 허용되지 않는다.

    Attributes:
        tid (str): 도구 외부 이름.
        description (str): 도구의 기능 설명.
        labels (tuple[str, ...]): 검색에 사용할 라벨 목록.
        input_schema (Object): 실행 인자를 검증할 JSON Schema.
        example_args (Object): 입력 스키마에 대응하는 예제 인자.
        run (Callable[..., Object]): 실행 인자를 받아 결과를 반환하는 핸들러.

    """

    tid: str
    description: str
    labels: tuple[str, ...]
    input_schema: Object
    example_args: Object
    run: Callable[..., Object]

    behavior: ToolBehavior = MUTATE
    aliases: tuple[str, ...] = ()

    def manifest(self) -> Object:
        """도구 검색 결과에 포함할 메타데이터를 반환한다.

        Returns:
            Object: tid, 설명, 라벨, 입력 스키마 및 예제 인자를 담은 사전.

        """
        return {
            TID_KEY: self.tid,
            "aliases": list(self.aliases),
            "access": self.behavior.access.value,
            "effect": self.behavior.effect.value,
            "world": self.behavior.world.value,
            DESCRIPTION_KEY: self.description,
            LABELS_KEY: list(self.labels),
            INPUT_SCHEMA_KEY: self.input_schema,
            EXAMPLE_ARGS_KEY: self.example_args,
        }


class RegistryError(Exception):
    """The activation file could not be read or validated."""


class ToolUnavailableError(Exception):
    """The requested tool is not registered or active."""


class InvalidToolArgumentsError(Exception):
    """The supplied arguments violate the tool input schema."""


class Catalog:
    """등록된 도구의 활성화, 검색 및 실행을 관리한다.

    등록 시 입력 스키마와 예제 인자의 유효성을 검증하고, 검색 또는 실행 시
    활성화 목록을 조회한다. 실행 전 입력 인자를 해당 스키마로 검증한다.

    Attributes:
        path (Path | None): 활성화할 tid 목록을 담은 JSON 파일 경로.
            None이면 모든 등록 도구를 활성화한다.
        tools (dict[str, Tool]): tid별로 등록된 도구.
        validators (dict[str, Draft202012Validator]): tid별 입력 스키마 검증기.

    """

    def __init__(self, path: Path | None, tools: tuple[Tool, ...]) -> None:
        """등록된 도구와 입력 스키마 검증기를 초기화한다.

        Args:
            path (Path | None): 활성화할 도구 tid 목록을 담은 JSON 파일 경로.
                None이면 모든 등록 도구를 활성화한다.
            tools (tuple[Tool, ...]): 등록할 신뢰된 도구 목록.

        Raises:
            ValueError: 중복된 도구 tid가 존재할 경우.
            SchemaError: 등록된 입력 스키마가 유효하지 않을 경우.
            ValidationError: 예제 인자가 해당 입력 스키마를 위반할 경우.

        """
        self.path = path
        self.tools = {tool.tid: tool for tool in tools}
        if len(self.tools) != len(tools):
            raise ValueError(DUPLICATE_TID_MESSAGE)
        self.names = {tid: tid for tid in self.tools}
        for tool in tools:
            for alias in tool.aliases:
                if alias in self.names:
                    raise ValueError(DUPLICATE_TID_MESSAGE)
                self.names[alias] = tool.tid
        self.validators = {
            tool.tid: Draft202012Validator(tool.input_schema) for tool in tools
        }
        for tool in tools:
            behavior = tool.behavior
            if not (
                isinstance(behavior, ToolBehavior)
                and isinstance(behavior.effect, Effect)
                and isinstance(behavior.world, World)
            ):
                raise TypeError("Invalid tool behavior")
            Draft202012Validator.check_schema(tool.input_schema)
            self.validators[tool.tid].validate(tool.example_args)

    def active_tids(self) -> tuple[str, ...]:
        """현재 활성화된 도구의 tid를 조회한다.

        Returns:
            tuple[str, ...]: tid를 오름차순으로 정렬한 튜플.

        Raises:
            RegistryError: 활성화 파일을 읽거나 해석할 수 없거나,
                등록되지 않은 tid, 중복 tid 또는 잘못된 형식이 포함된 경우.

        """
        if self.path is None:
            return tuple(sorted(self.tools))
        try:
            tids = json.loads(self.path.read_text(encoding=UTF8_ENCODING))
        except OSError, UnicodeError, ValueError, RecursionError:
            raise RegistryError from None
        if not isinstance(tids, list) or any(
            not isinstance(tid, str) or tid not in self.names for tid in tids
        ):
            raise RegistryError
        tids = [self.names[tid] for tid in tids]
        if len(tids) != len(set(tids)):
            raise RegistryError
        return tuple(sorted(tids))

    def search(self, query: str = DEFAULT_QUERY) -> list[Object]:
        """활성화된 도구를 검색한다.

        Args:
            query (str): tid, 설명 또는 라벨에 포함된 문자열을 검색할 질의.
                앞뒤 공백과 대소문자는 무시하며, 빈 질의는 전체를 조회한다.

        Returns:
            list[Object]: 검색 조건에 맞는 도구 메타데이터 목록.
                도구 tid의 오름차순으로 정렬된다.

        Raises:
            RegistryError: 활성화 파일을 읽거나 검증할 수 없는 경우.

        """
        q = query.strip().casefold()
        matches = []
        for tid in self.active_tids():
            tool = self.tools[tid]
            if not q or any(
                q in field.casefold()
                for field in (tid, *tool.aliases, tool.description, *tool.labels)
            ):
                matches.append(tool.manifest())
        return matches

    def execute(
        self,
        tid: str,
        args: Object,
        *,
        access: AccessMode | None = None,
        world: World | None = None,
    ) -> Object:
        """활성화된 도구의 입력을 검증하고 실행한다.

        Args:
            tid (str): 실행할 도구의 tid.
            access: Required endpoint access mode, when constrained.
            world: Required endpoint world, when constrained.
            args (Object): 입력 스키마에 따라 검증할 실행 인자.

        Returns:
            Object: 도구 핸들러가 반환한 실행 결과.

        Raises:
            RegistryError: 활성화 파일을 읽거나 검증할 수 없는 경우.
            ToolUnavailableError: 도구가 등록되지 않았거나 비활성화된 경우.
            InvalidToolArgumentsError: 실행 인자가 입력 스키마를 위반할 경우.

        Note:
            핸들러에서 발생한 예외는 별도로 처리하지 않고 호출자에게 전파한다.

        """
        tid = self.names.get(tid, tid)
        if tid not in self.active_tids():
            raise ToolUnavailableError(tid)
        behavior = self.tools[tid].behavior
        if (access is not None and behavior.access is not access) or (
            world is not None and behavior.world is not world
        ):
            raise AccessDeniedError(tid)
        validator = self.validators[tid]
        try:
            validator.validate(args)
        except ValidationError as error:
            raise InvalidToolArgumentsError(tid) from error
        return self.tools[tid].run(**args)
