"""How a dated map state follows an Event: which one, which end, how far away."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, Literal, cast

from src.core.temporal_expression import MAX_LORE_DAY

_SECONDS_PER_DAY = 86400
# Wide enough to reach from one end of the supported range to the other.
_MAX_OFFSET_SECONDS = 2 * int(MAX_LORE_DAY) * _SECONDS_PER_DAY


@dataclass(frozen=True)
class EventBinding:
    """A link from a dated state to one end of an Event.

    It only says where the state's date came from. The Event never depends on
    it, and the state always keeps its own resolved date.
    """

    event_id: str
    endpoint: Literal["start", "end"] = "start"
    offset_seconds: int = 0

    def __post_init__(self) -> None:
        """Reject a link that could not be stored or resolved."""
        if not isinstance(self.event_id, str) or not self.event_id:
            raise ValueError("Choose an Event to follow.")
        if self.endpoint not in ("start", "end"):
            raise ValueError("Choose the start or end of the Event.")
        if type(self.offset_seconds) is not int:
            raise ValueError("The offset must be a whole number of seconds.")
        if abs(self.offset_seconds) > _MAX_OFFSET_SECONDS:
            raise ValueError("The offset is outside the supported range.")

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-safe data."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EventBinding:
        """Read stored data without guessing missing parts."""
        return cls(
            event_id=data["event_id"],
            endpoint=cast(Literal["start", "end"], data["endpoint"]),
            offset_seconds=data["offset_seconds"],
        )
