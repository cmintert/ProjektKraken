"""Check Event links of dated geometry against the Events stored right now."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from src.core.calendar import CalendarConverter
from src.core.event_binding import EventBinding
from src.core.event_timing.exact import ExactDate, exact_event_date
from src.core.event_timing.solver import resolve_world
from src.services.context_read_inputs import timing_graph
from src.services.db_service import DatabaseService
from src.services.repositories.event_repository import EventRepository


def resolve_bindings(
    db: DatabaseService, bindings: Iterable[EventBinding]
) -> dict[EventBinding, ExactDate]:
    """Resolve links from the followed Events and every Event connected to them.

    Must run on the thread that owns the database. It never changes an Event.
    """
    wanted = set(bindings)
    if not wanted:
        return {}
    graph = timing_graph(db, lambda: False)
    connected = {binding.event_id for binding in wanted}
    pending = list(connected)
    while pending:
        found = graph.get(pending.pop(), set()) - connected
        connected.update(found)
        pending.extend(found)
    events = EventRepository(db.require_connection()).get_by_ids(sorted(connected))
    config = db.get_active_calendar_config()
    resolution = resolve_world(
        list(events.values()), CalendarConverter(config) if config else None
    )
    return {
        binding: exact_event_date(
            resolution, binding.event_id, binding.endpoint, binding.offset_seconds
        )
        for binding in wanted
    }


def check_new_bindings(
    db: DatabaseService, marker_id: str, states: Iterable[dict[str, Any]]
) -> None:
    """Refuse links that do not give the stated date, and detaching that moves it.

    A link that keeps both its target and its date is left alone, so the other
    states and the shape stay editable while an Event is not exact. Removing a
    link keeps the current date; changing that date is a separate step.

    Raises:
        ValueError: With a creator-facing reason.
    """
    stored = {
        state.id: (state.event_binding, state.effective_date)
        for state in db.feature_geometry_repo.get_states(marker_id)
    }
    changed: list[tuple[EventBinding, float]] = []
    for state in states:
        date = float(state["effective_date"])
        old_link, old_date = stored.get(str(state.get("id")), (None, date))
        if state.get("event_binding") is None:
            if old_link is not None and date != old_date:
                raise ValueError(
                    "A border or path that stops following an Event keeps its "
                    "current date. Stop following first, then change the date."
                )
            continue
        link = EventBinding.from_dict(state["event_binding"])
        if (old_link, old_date) != (link, date):
            changed.append((link, date))
    resolved = resolve_bindings(db, (link for link, _ in changed))
    for link, date in changed:
        result = resolved[link]
        if result.date is None:
            raise ValueError(result.reason)
        if result.date != date:
            raise ValueError(
                "This date no longer matches the Event it follows. Check the new "
                "date, or stop following the Event to keep your own."
            )
