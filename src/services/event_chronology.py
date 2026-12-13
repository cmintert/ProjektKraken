"""Classify Event neighbors by joint timing evidence before applying display limits."""

from bisect import insort
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from fractions import Fraction
from itertools import chain

from src.core.authoring_context import ContextEvent
from src.core.calendar import CalendarConverter
from src.core.event_timing.constraints import ZERO, Constraint, checkpoint
from src.core.event_timing.definitions import EventTimingDefinition
from src.core.event_timing.presentation import present_event
from src.core.event_timing.projection import project_event
from src.core.event_timing.resolution import TemporalWorldResolution
from src.core.event_timing.solver import resolve_world
from src.core.events import Event
from src.services.context_read_inputs import timing_references

EARLIER, LATER, OVERLAP, POSSIBLE, UNCERTAIN = range(5)
SIDE_LIMIT = 2
SHARED_LIMIT = 12

SECTIONS = (
    "previous_events",
    "next_events",
    "concurrent_events",
    "possible_overlap_events",
    "uncertain_order_events",
)


@dataclass(frozen=True)
class Chronology:
    """Bounded section membership and reference evidence."""

    groups: dict[str, tuple[ContextEvent, ...]]
    omitted: dict[str, int] = field(default_factory=dict)
    reference: str = ""
    exact: bool = True
    day: float | None = None
    resolution: TemporalWorldResolution | None = field(default=None, compare=False)

    def for_draft(self, day: float) -> "Chronology":
        """Distinguish a preview from saved timing without claiming false precision."""
        label = _reference_day(day) if self.exact else f"Draft timing: {self.reference}"
        return replace(self, reference=label)


def _reference_day(day: float) -> str:
    return f"Reference day {day:g} (separate from saved Event timing)"


@dataclass(frozen=True)
class Span:
    """Endpoint identities with separate display coordinates and certainty."""

    start: str
    end: str
    day: float | None
    finish: float | None
    exact: bool
    usable: bool = True


def _span(event: Event, model: TemporalWorldResolution) -> Span:
    key = f"event:{event.id}"
    try:
        definition = EventTimingDefinition.from_event(event)
    except (ValueError, TypeError, KeyError):
        return Span(key, key, None, None, False, False)
    end = (
        key
        if definition.end_mode == "none" or model.exact_duration(event.id) == 0
        else key + ":end"
    )
    start_node, end_node = model.endpoints[key], model.endpoints[end]
    nodes = (start_node, end_node)
    usable = all(n.verified and not n.error and n.ranges for n in nodes)
    exact = usable and all(
        len(n.ranges) == 1
        and n.ranges[0].lower == n.ranges[0].upper
        and n.ranges[0].lower is not None
        for n in nodes
    )
    return Span(key, end, start_node.coordinate, end_node.coordinate, exact, usable)


def _before(a: Span, b: Span) -> Constraint:
    # A span excludes its end. A point includes its single coordinate.
    source = ZERO if b.exact else b.start
    target = ZERO if a.exact else a.end
    limit = Fraction(b.day if b.exact and b.day is not None else 0) - Fraction(
        a.finish if a.exact and a.finish is not None else 0
    )
    return Constraint(source, target, limit, strict=a.start == a.end)


def _classify(a: Span, b: Span, model: TemporalWorldResolution) -> int:
    if not a.usable or not b.usable:
        return UNCERTAIN
    if a.exact and b.exact:
        assert a.day is not None and b.day is not None
        assert a.finish is not None and b.finish is not None
        if a.finish < b.day or (a.finish == b.day and a.start != a.end):
            return EARLIER
        if b.finish < a.day or (b.finish == a.day and b.start != b.end):
            return LATER
        return OVERLAP
    earlier, later = _before(a, b), _before(b, a)
    if model.definite((earlier,)):
        return EARLIER
    if model.definite((later,)):
        return LATER
    overlap = (earlier.negated(), later.negated())
    if model.definite(overlap):
        return OVERLAP
    return POSSIBLE if model.possible(overlap) else UNCERTAIN


def _caption(
    event: Event, model: TemporalWorldResolution, converter: CalendarConverter | None
) -> str:
    projected = (
        project_event(event, model) if f"event:{event.id}" in model.endpoints else event
    )
    timing = present_event(projected, converter)
    return timing.presence.caption


def _reference(
    event: Event,
    span: Span,
    subject: Span,
    group: int,
    model: TemporalWorldResolution,
    converter: CalendarConverter | None,
) -> ContextEvent:
    label = ""
    if group == UNCERTAIN:
        label = "Order uncertain"
    elif group == OVERLAP and span.start == span.end and subject.start == subject.end:
        label = "At the same time"
    if event.attributes.get("_temporal_v2") or span.start != span.end:
        label = " · ".join(filter(None, (label, _caption(event, model, converter))))
    status = ("definite", "definite", "definite", "possible", "indeterminate")[group]
    return ContextEvent(
        event.id,
        event.name,
        span.day if span.exact else None,
        event.type,
        status,
        label,
    )


def _legacy(event: Event) -> Span:
    day = event.lore_date
    end = event.id + ":end" if event.lore_duration else event.id
    return Span(
        event.id,
        end,
        day,
        day + (event.lore_duration or 0) if day is not None else None,
        day is not None,
        day is not None,
    )


def chronology(
    events: Iterable[Event],
    subject: Event,
    day: float,
    converter: CalendarConverter | None,
    bounded: bool,
    cancel: Callable[[], bool] | None,
    linked: set[str],
    independent: Iterable[Event] = (),
    prefer: Callable[[str], bool] | None = None,
) -> Chronology:
    """Resolve correlated endpoints once and keep only the nearest bounded rows."""
    records = [subject if e.id == subject.id else e for e in events]
    joint = {e.id for e in records if e.attributes.get("_temporal_v2")}
    for e in records:
        if e.id in joint:
            joint.update(timing_references(e.attributes.get("_temporal_v2")))
    model = resolve_world([e for e in records if e.id in joint], converter, cancel)
    root = _span(subject, model) if subject.id in joint else _legacy(subject)
    caption = ""
    if day not in (subject.lore_date, root.day):
        root = Span("reference", "reference", day, day, True)
        caption = _reference_day(day)
    elif subject.attributes.get("_temporal_v2"):
        if root.day is not None:
            day = root.day
        caption = _caption(subject, model, converter)
    return _select(
        chain(records, independent),
        subject,
        root,
        day,
        model,
        converter,
        bounded,
        cancel,
        linked,
        caption,
        prefer,
    )


def _select(
    records: Iterable[Event],
    subject: Event,
    root: Span,
    day: float,
    model: TemporalWorldResolution,
    converter: CalendarConverter | None,
    bounded: bool,
    cancel: Callable[[], bool] | None,
    linked: set[str],
    caption: str,
    prefer: Callable[[str], bool] | None,
) -> Chronology:
    buckets: list[list[tuple[bool, float, str, Event, Span]]] = [[] for _ in SECTIONS]
    counts = [0] * len(SECTIONS)
    for event in records:
        checkpoint(cancel)
        if event.id == subject.id:
            continue
        span = (
            _span(event, model)
            if f"event:{event.id}" in model.endpoints
            else _legacy(event)
        )
        if span.day is None and event.id not in linked:
            continue
        index = _classify(span, root, model)
        anchor = span.finish if index == EARLIER else span.day
        distance = abs(anchor - day) if anchor is not None else float("inf")
        counts[index] += 1
        candidate = (
            bool(prefer and not prefer(event.name)),
            distance,
            event.id,
            event,
            span,
        )
        if bounded:
            insort(buckets[index], candidate)
            if len(buckets[index]) > (SIDE_LIMIT if index < OVERLAP else SHARED_LIMIT):
                buckets[index].pop()
        else:
            buckets[index].append(candidate)
    if prefer and bounded:
        shared = sorted(
            (row[0], index, row[1], row[2])
            for index, rows in enumerate(buckets)
            if index >= OVERLAP
            for row in rows
        )
        keep = {row[-1] for row in shared[:SHARED_LIMIT]}
        for index in range(OVERLAP, len(buckets)):
            buckets[index] = [row for row in buckets[index] if row[2] in keep]
    groups = {}
    omitted = {}
    remaining = SHARED_LIMIT
    for i, rows in enumerate(buckets):
        rows.sort(key=lambda row: row[:3])
        selected = rows[: SIDE_LIMIT if i < OVERLAP else remaining] if bounded else rows
        if i >= OVERLAP:
            remaining -= len(selected)
        if counts[i] > len(selected):
            omitted[SECTIONS[i]] = counts[i] - len(selected)
        selected.sort(key=lambda row: row[1:3])
        if i == EARLIER:
            selected.reverse()
        groups[SECTIONS[i]] = tuple(
            _reference(e, s, root, i, model, converter) for _, _, _, e, s in selected
        )
    return Chronology(groups, omitted, caption, root.exact, day, model)
