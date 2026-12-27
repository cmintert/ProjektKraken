"""Turn an Event endpoint plus an offset into one exact date, or say why not.

Callers use this to take a date from an Event. It only reads a completed
resolution and never changes or constrains the Event.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.event_offsets import offset_steps
from src.core.event_timing.constraints import Interval, rational
from src.core.event_timing.definitions import EndpointDefinition
from src.core.event_timing.resolution import (
    EndpointResolution,
    TemporalWorldResolution,
    domain,
)
from src.core.temporal_expression import (
    MAX_LORE_DAY,
    ResolvedTemporalBounds,
    TemporalExpression,
    TemporalPrecision,
    TemporalQualifier,
)
from src.core.temporal_shift import calendar_shift

_SECONDS_PER_DAY = 86400
_CALENDAR_ERRORS = (ValueError, OverflowError, IndexError)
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
    """Find the single moment an endpoint stands for.

    A solved instant is not enough: chronology can pin a vague date to one
    moment, so the authored date is judged first.
    """
    if solved.error:
        return None, solved.error
    if not solved.verified or len(solved.ranges) != 1:
        return None, "This Event's date does not resolve to one period."
    chain = _chain(resolution, solved.identity)
    if chain is None:
        return None, "This Event's date cannot be traced to an authored date."
    source, offsets = chain
    root = resolution.definitions[source]
    reason = _refusal(root)
    if reason:
        return None, reason
    authored = resolution.endpoints[source].authored
    if solved.ranges[0] != _unnarrowed(resolution, authored, offsets):
        return None, "Chronology rules narrow this Event's date to part of a period."
    try:
        return _authored_moment(resolution, root, offsets), ""
    except _CALENDAR_ERRORS:
        # Far from day zero the solver can work from a neighbouring day.
        return None, "The calendar offset cannot be applied to this Event's date."


def _chain(
    resolution: TemporalWorldResolution, node: str
) -> tuple[str, list[dict]] | None:
    """Find the manual date an endpoint rests on, and the offsets from it."""
    seen: set[str] = set()
    offsets: list[dict] = []
    while True:
        definition = resolution.definitions.get(node)
        if definition is None or node in seen:
            return None
        if definition.kind == "manual":
            return node, offsets[::-1]
        seen.add(node)
        offsets.append(definition.offset or {"unit": "days", "value": 0})
        node = definition.source


def _refusal(root: EndpointDefinition) -> str:
    """Judge the manual date an endpoint ultimately rests on."""
    if root.expression is None:
        return ""
    expression = TemporalExpression.from_dict(root.expression)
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


def _unnarrowed(
    resolution: TemporalWorldResolution,
    authored: ResolvedTemporalBounds,
    offsets: list[dict],
) -> Interval | None:
    """Give the period the solver finds when chronology removes nothing.

    It repeats the solver's rational arithmetic on the stored bounds, so the
    two can be compared exactly. A tolerance would hide small chronology gaps.
    """
    periods = domain(authored)
    if len(periods) != 1:
        return None
    period = periods[0]
    if period.lower is None or period.upper is None:
        return None
    converter = _converter(resolution)
    delta = Fraction(0)
    for offset in offsets:
        steps = offset_steps(offset)
        if all(step["unit"] == "days" or not step.get("value") for step in steps):
            delta += rational(sum(float(step.get("value", 0)) for step in steps))
            continue
        for step in steps:
            if step["unit"] == "days":
                delta += rational(step["value"])
                continue
            assert converter is not None
            try:
                day = converter.from_float(float(math.floor(period.lower + delta)))
                month = converter.start_of_day(day.year, day.month, 1)
                shifted = calendar_shift(
                    month, int(step["value"]), step["unit"], converter
                )
            except _CALENDAR_ERRORS:
                # Chronology excluded the part the calendar cannot shift.
                return None
            delta += Fraction(shifted) - Fraction(month)
    return Interval(
        period.lower + delta,
        period.upper + delta,
        period.lower_closed,
        period.upper_closed,
    )


def _converter(resolution: TemporalWorldResolution) -> CalendarConverter | None:
    if not resolution.calendar_json:
        return None
    return CalendarConverter(CalendarConfig.from_json(resolution.calendar_json))


def _authored_moment(
    resolution: TemporalWorldResolution,
    root: EndpointDefinition,
    offsets: list[dict],
) -> Fraction:
    """Recalculate the moment without the rounding in the solved period.

    The solver works from stored numbers, which have already lost the time of
    day in part far from day zero. Whole days are exact, so time and offsets
    are added to them as fractions.
    """
    converter = _converter(resolution)
    if root.expression is None:
        assert root.instant is not None
        moment = Fraction(root.instant)
    else:
        assert converter is not None
        date = TemporalExpression.from_dict(root.expression)
        assert date.year is not None
        assert date.month is not None and date.day is not None
        seconds = (date.hour or 0) * 3600 + (date.minute or 0) * 60 + (date.second or 0)
        day = converter.start_of_day(date.year, date.month, date.day)
        moment = Fraction(day) + Fraction(seconds, _SECONDS_PER_DAY)
    for offset in offsets:
        for step in offset_steps(offset):
            unit, value = step.get("unit", "days"), step.get("value", 0)
            if not value:
                continue
            if unit == "days":
                moment += rational(float(value))
            else:
                assert converter is not None
                whole = math.floor(moment)
                shifted = calendar_shift(float(whole), int(value), unit, converter)
                moment = Fraction(shifted) + (moment - whole)
    return moment


def _stored(moment: Fraction) -> ExactDate:
    """Convert to the stored number once, refusing a visible loss of precision."""
    if abs(moment) > MAX_LORE_DAY:
        return ExactDate(reason="The date is outside the supported range.")
    date = float(moment)
    if abs(Fraction(date) - moment) * _SECONDS_PER_DAY >= Fraction(1, 2):
        return ExactDate(reason="Seconds cannot be stored this far from day zero.")
    return ExactDate(date=date)
