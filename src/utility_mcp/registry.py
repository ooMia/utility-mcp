"""Catalog of trusted handlers with an optional operator-managed allowlist."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema.exceptions import ValidationError
from jsonschema.validators import Draft202012Validator

Object = dict[str, Any]


@dataclass(frozen=True)
class Utility:
    """신뢰된 유틸리티의 메타데이터와 실행 핸들러를 정의한다.

    입력 스키마와 예제 인자를 보관하고 검색에 필요한 메타데이터를 제공한다.
    인스턴스 생성 후 필드의 재할당은 허용되지 않는다.

    Attributes:
        tid (str): 유틸리티 고유 식별자.
        description (str): 유틸리티의 기능 설명.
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

    def manifest(self) -> Object:
        """유틸리티 검색 결과에 포함할 메타데이터를 반환한다.

        Returns:
            Object: tid, 설명, 라벨, 입력 스키마 및 예제 인자를 담은 사전.

        """
        return {
            "tid": self.tid,
            "description": self.description,
            "labels": list(self.labels),
            "input_schema": self.input_schema,
            "example_args": self.example_args,
        }


class RegistryError(Exception):
    """The activation file could not be read or validated."""


class Catalog:
    """등록된 유틸리티의 활성화, 검색 및 실행을 관리한다.

    등록 시 입력 스키마와 예제 인자의 유효성을 검증하고, 검색 또는 실행 시
    활성화 목록을 조회한다. 실행 전 입력 인자를 해당 스키마로 검증한다.

    Attributes:
        path (Path | None): 활성화할 tid 목록을 담은 JSON 파일 경로.
            None이면 모든 등록 유틸리티를 활성화한다.
        utilities (dict[str, Utility]): tid별로 등록된 유틸리티.
        validators (dict[str, Draft202012Validator]): tid별 입력 스키마 검증기.

    """

    def __init__(self, path: Path | None, utilities: tuple[Utility, ...]) -> None:
        """등록된 유틸리티와 입력 스키마 검증기를 초기화한다.

        Args:
            path (Path | None): 활성화할 유틸리티 tid 목록을 담은 JSON 파일 경로.
                None이면 모든 등록 유틸리티를 활성화한다.
            utilities (tuple[Utility, ...]): 등록할 신뢰된 유틸리티 목록.

        Raises:
            ValueError: 중복된 유틸리티 tid가 존재할 경우.
            SchemaError: 등록된 입력 스키마가 유효하지 않을 경우.
            ValidationError: 예제 인자가 해당 입력 스키마를 위반할 경우.

        """
        self.path = path
        self.utilities = {utility.tid: utility for utility in utilities}
        if len(self.utilities) != len(utilities):
            raise ValueError("Duplicate utility tid")
        self.validators = {
            utility.tid: Draft202012Validator(utility.input_schema)
            for utility in utilities
        }
        for utility in utilities:
            Draft202012Validator.check_schema(utility.input_schema)
            self.validators[utility.tid].validate(utility.example_args)

    def active_tids(self) -> tuple[str, ...]:
        """현재 활성화된 유틸리티의 tid를 조회한다.

        Returns:
            tuple[str, ...]: tid를 오름차순으로 정렬한 튜플.

        Raises:
            RegistryError: 활성화 파일을 읽거나 해석할 수 없거나,
                등록되지 않은 tid, 중복 tid 또는 잘못된 형식이 포함된 경우.

        """
        if self.path is None:
            return tuple(sorted(self.utilities))
        try:
            tids = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError, UnicodeError, ValueError, RecursionError:
            raise RegistryError from None
        if not isinstance(tids, list) or any(
            not isinstance(tid, str) or tid not in self.utilities for tid in tids
        ):
            raise RegistryError
        if len(tids) != len(set(tids)):
            raise RegistryError
        return tuple(sorted(tids))

    def search(self, query: str = "") -> list[Object]:
        """활성화된 유틸리티를 검색한다.

        Args:
            query (str): tid, 설명 또는 라벨에 포함된 문자열을 검색할 질의.
                앞뒤 공백과 대소문자는 무시하며, 빈 질의는 전체를 조회한다.

        Returns:
            list[Object]: 검색 조건에 맞는 유틸리티 메타데이터 목록.
                유틸리티 tid의 오름차순으로 정렬된다.

        Raises:
            RegistryError: 활성화 파일을 읽거나 검증할 수 없는 경우.

        """
        q = query.strip().casefold()
        matches = []
        for tid in self.active_tids():
            utility = self.utilities[tid]
            if not q or any(
                q in field.casefold()
                for field in (tid, utility.description, *utility.labels)
            ):
                matches.append(utility.manifest())
        return matches

    def execute(self, tid: str, args: Object) -> Object:
        """활성화된 유틸리티의 입력을 검증하고 실행한다.

        Args:
            tid (str): 실행할 유틸리티의 tid.
            args (Object): 입력 스키마에 따라 검증할 실행 인자.

        Returns:
            Object: 유틸리티 핸들러가 반환한 실행 결과.

        Raises:
            RegistryError: 활성화 파일을 읽거나 검증할 수 없는 경우.
            KeyError: 유틸리티가 등록되지 않았거나 비활성화된 경우.
            ValidationError: 실행 인자가 입력 스키마를 위반할 경우.

        Note:
            핸들러에서 발생한 예외는 별도로 처리하지 않고 호출자에게 전파한다.

        """
        if tid not in self.active_tids():
            raise KeyError(tid)
        validator = self.validators[tid]
        validator.validate(args)
        return self.utilities[tid].run(**args)


__all__ = ["Catalog", "Object", "RegistryError", "Utility", "ValidationError"]
