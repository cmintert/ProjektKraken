"""Turn an Event endpoint plus an offset into one exact date, or say why not.

Callers use this to take a date from an Event. It only reads a completed
resolution and never changes or constrains the Event.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from src.core.event_timing.constraints import Interval
from src.core.event_timing.resolution import (
    EndpointResolution,
    TemporalWorldResolution,
)
from src.core.temporal_expression import (
    MAX_LORE_DAY,
    TemporalExpression,
    TemporalPrecision,
    TemporalQualifier,
)

_SECONDS_PER_DAY = 86400
# Followers are solved with fractions but their evidence with floats.
_FLOAT_NOISE = 1e-9
_NAMED_DAY_OR_FINER = frozenset(
    {
        TemporalPrecision.DAY,
        TemporalPrecision.HOUR,
        TemporalPrecision.MINUTE,
        TemporalPrecision.SECOND,
    }
)


@dataclass(frozen=True)
class ExactDate:
    """Either an exact lore date or a creator-facing reason for refusing one."""

    date: float | None = None
    reason: str = ""


def exact_event_date(
    resolution: TemporalWorldResolution,
    event_id: str,
    endpoint: Literal["start", "end"] = "start",
    offset_seconds: int = 0,
) -> ExactDate:
    """Read an exact date from an Event's start or end.

    A date that names at least the day takes effect at the start of the period
    it names. A midpoint is never used.

    Args:
        resolution: A completed resolution of the world that holds the Event.
        event_id: The Event to read.
        endpoint: Which end of the Event to read.
        offset_seconds: Signed whole seconds added to that endpoint.

    Raises:
        ValueError: If the endpoint or offset is not a supported value.
    """
    if endpoint not in ("start", "end"):
        raise ValueError("Choose the start or end of the Event.")
    if type(offset_seconds) is not int:
        raise ValueError("The offset must be a whole number of seconds.")
    node = f"event:{event_id}" + (":end" if endpoint == "end" else "")
    solved = resolution.endpoints.get(node)
    if solved is None:
        return ExactDate(reason="That Event is no longer available.")
    moment, reason = _moment(resolution, solved)
    if moment is None:
        return ExactDate(reason=reason)
    return _stored(moment + Fraction(offset_seconds, _SECONDS_PER_DAY))


def _moment(
    resolution: TemporalWorldResolution, solved: EndpointResolution
) -> tuple[Fraction | None, str]:
    """Find the single moment an endpoint stands for."""
    if solved.error:
        return None, solved.error
    if not solved.verified or len(solved.ranges) != 1:
        return None, "This Event's date does not resolve to one period."
    period = solved.ranges[0]
    if period.lower is not None and period.lower == period.upper:
        return period.lower, ""
    reason = _refusal(resolution, solved.identity)
    if reason:
        return None, reason
    if period.lower is None or not _as_authored(period, solved):
        return None, "Chronology rules narrow this Event's date to part of a period."
    return period.lower, ""


def _refusal(resolution: TemporalWorldResolution, node: str) -> str:
    """Judge the manual date an endpoint ultimately rests on."""
    seen: set[str] = set()
    while True:
        definition = resolution.definitions.get(node)
        if definition is None or node in seen:
            return "This Event's date cannot be traced to an authored date."
        if definition.kind == "manual":
            break
        seen.add(node)
        node = definition.source
    if definition.expression is None:
        return ""
    expression = TemporalExpression.from_dict(definition.expression)
    if expression.qualifier is not TemporalQualifier.ASSERTED:
        return "This date is approximate, uncertain or estimated."
    if expression.precision not in _NAMED_DAY_OR_FINER:
        return "This date does not name a day."
    if (
        expression.explicit_outer_start is not None
        or expression.explicit_outer_end is not None
    ):
        return "This date has its own possible-date limits."
    return ""


def _as_authored(period: Interval, solved: EndpointResolution) -> bool:
    """Whether the solved period is still the whole period that was authored."""
    bounds = solved.authored
    return (
        _same(period.lower, bounds.hard_start)
        and _same(period.upper, bounds.hard_end)
        and period.lower_closed == bounds.lower_inclusive
        and period.upper_closed == bounds.upper_inclusive
    )


def _same(solved: Fraction | None, authored: float | None) -> bool:
    if solved is None or authored is None:
        return False
    slack = max(_FLOAT_NOISE, 4 * math.ulp(authored))
    return abs(float(solved) - authored) <= slack


def _stored(moment: Fraction) -> ExactDate:
    """Convert to the stored number once, refusing a visible loss of precision."""
    if abs(moment) > MAX_LORE_DAY:
        return ExactDate(reason="The date is outside the supported range.")
    date = float(moment)
    if abs(Fraction(date) - moment) * _SECONDS_PER_DAY >= Fraction(1, 2):
        return ExactDate(reason="Seconds cannot be stored this far from day zero.")
    return ExactDate(date=date)
