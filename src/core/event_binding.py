"""How a dated map state follows an Event: which one, which end, how far away."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from fractions import Fraction
from typing import Any, Literal, cast

from src.core.calendar import CalendarConverter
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


def lore_second(date: float) -> int:
    """Return the whole second a date rounds to, counted from day zero.

    Dates calculated separately can differ by a tiny fraction, so two states of
    one feature count as simultaneous when this matches. Creators are shown the
    same second. The arithmetic is exact, because float rounding is off by
    several seconds far from day zero.
    """
    return round(Fraction(date) * _SECONDS_PER_DAY)


def format_moment(date: float, converter: CalendarConverter | None) -> str:
    """Write a stored date for a creator, to the second.

    Seconds matter here because an offset from an Event may include them.
    """
    day, seconds = divmod(lore_second(date), _SECONDS_PER_DAY)
    if converter is None:
        text = f"Lore day {day}"
    else:
        text = converter.format_date(float(day))
    if not seconds:
        return text
    hour, remainder = divmod(seconds, 3600)
    minute, second = divmod(remainder, 60)
    clock = f"{hour:02d}:{minute:02d}"
    return f"{text}, {clock}:{second:02d}" if second else f"{text}, {clock}"


def describe_link(binding: EventBinding, event_name: str) -> str:
    """Say what a link follows, such as "2 days after the end of the Treaty"."""
    target = f"the {binding.endpoint} of {event_name}"
    remaining = abs(binding.offset_seconds)
    if not remaining:
        return f"at {target}"
    parts = []
    for size, unit in (
        (_SECONDS_PER_DAY, "day"),
        (3600, "hour"),
        (60, "minute"),
        (1, "second"),
    ):
        amount, remaining = divmod(remaining, size)
        if amount:
            parts.append(f"{amount} {unit}" + ("" if amount == 1 else "s"))
    direction = "after" if binding.offset_seconds > 0 else "before"
    return f"{' '.join(parts)} {direction} {target}"
