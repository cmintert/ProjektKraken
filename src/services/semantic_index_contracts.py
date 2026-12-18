"""Detached data shared by synchronous and queued semantic indexing."""

from dataclasses import dataclass
from enum import Enum, auto
from typing import Literal, TypedDict


@dataclass(frozen=True, slots=True)
class IndexDocument:
    """Snapshot of the indexed text and its display metadata."""

    object_id: str
    text: str
    text_hash: str
    name: str
    object_type: str


class PreparationStatus(Enum):
    """Result of checking a saved record against the current model."""

    READY = auto()
    UNCHANGED = auto()
    MISSING = auto()


@dataclass(frozen=True, slots=True)
class PreparationResult:
    """Only ready records carry text for inference."""

    status: PreparationStatus
    document: IndexDocument | None = None

    def __post_init__(self) -> None:
        """Reject inconsistent preparation snapshots."""
        if (self.status is PreparationStatus.READY) != (self.document is not None):
            raise ValueError("Only ready results must carry a document")


class ProviderInitialized(TypedDict):
    """Validated provider identity and vector width."""

    kind: Literal["initialized"]
    model: str
    dimension: int


class BatchEmbedded(TypedDict):
    """Ordered embedding rows for one outstanding batch."""

    kind: Literal["embedded"]
    model: str
    dimension: int
    vectors: list[list[float]]


class InferenceFailed(TypedDict):
    """Operation and exception class without provider secrets."""

    kind: Literal["failed"]
    operation: Literal["initialize", "embed"]
    error: str


class InferenceCancelled(TypedDict):
    """Work cancelled before provider access."""

    kind: Literal["cancelled"]


InferenceResult = (
    ProviderInitialized | BatchEmbedded | InferenceFailed | InferenceCancelled
)
