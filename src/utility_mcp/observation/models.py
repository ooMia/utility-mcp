"""Immutable values shared by the observation store and recorder."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class CaptureStatus(StrEnum):
    """Record the outcome of attempting to capture a request body."""

    STORED = "stored"
    NOT_ALLOWED = "not_allowed"
    STORED_SIZE_LIMIT = "stored_size_limit"
    SOURCE_SIZE_LIMIT = "source_size_limit"
    CANONICALIZATION_FAILED = "canonicalization_failed"
    RESOURCE_EXHAUSTED = "resource_exhausted"
    CAPTURE_FAILED = "capture_failed"
    LEGACY_UNAVAILABLE = "legacy_unavailable"


@dataclass(frozen=True, slots=True)
class ServerInstanceState:
    """Freeze the effective state associated with one server start."""

    started_at_us: int | None
    git_revision: str | None
    state_json: str


@dataclass(frozen=True, slots=True)
class StoreBinding:
    """Bind a server instance to the identity of one local database file."""

    server_instance_id: int
    file_id: tuple[int, int]


@dataclass(frozen=True, slots=True)
class MetadataOnly:
    """Carry a capture disposition for an observation with no body."""

    status: CaptureStatus


@dataclass(frozen=True, slots=True)
class CallContext:
    """Preserve request identity and catalog metadata at admission."""

    session_id: str
    run_id: str | None
    target_known: bool
    generation: int | None
    digest: str | None


@dataclass(frozen=True, slots=True)
class CompletedObservation:
    """Represent the final metadata of one invocation."""

    id: UUID
    server_instance_id: int
    endpoint: str
    tid: str | None
    started_at_us: int
    duration_ns: int
    request_bytes: int | None
    response_bytes: int | None
    error_code: str | None
    capture: MetadataOnly
    context: CallContext | None = None
