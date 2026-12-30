"""Move dated borders and paths along with the Events they follow.

A link never restricts an Event. A state that cannot follow keeps its date, and
the change to the Event goes ahead with a notice.

Planning is pure and works on the detached feature records of
``FeatureGeometryRepository.linked_features``.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import Any

from src.core.calendar import CalendarConverter
from src.core.event_binding import (
    EventBinding,
    describe_link,
    format_moment,
    lore_second,
)
from src.core.event_timing.exact import ExactDate, exact_event_date
from src.core.event_timing.resolution import TemporalWorldResolution

SECTION = "Borders and paths"

# A collision needs at least this many states in one second.
_PAIR = 2

_Resolve = Callable[[TemporalWorldResolution, EventBinding], ExactDate]


def _resolver() -> _Resolve:
    cache: dict[tuple[int, EventBinding], ExactDate] = {}

    def resolve(world: TemporalWorldResolution, link: EventBinding) -> ExactDate:
        key = (id(world), link)
        if key not in cache:
            cache[key] = exact_event_date(
                world, link.event_id, link.endpoint, link.offset_seconds
            )
        return cache[key]

    return resolve


def _blocked_moves(
    current: dict[str, float], candidates: dict[str, float]
) -> dict[str, str]:
    """Find moves that would put two states of a feature in the same second.

    A blocked state stays at its current date, which may in turn block another.
    Pairs in which neither state moves are left alone.

    Returns:
        Each blocked state ID with the ID of a state it would have met.
    """
    moving = dict(candidates)
    seconds: dict[int, set[str]] = {}
    for state_id, date in current.items():
        second = lore_second(moving.get(state_id, date))
        seconds.setdefault(second, set()).add(state_id)
    blocked: dict[str, str] = {}
    pending = list(seconds)
    while pending:
        second = pending.pop()
        group = seconds[second]
        movers = sorted(state_id for state_id in group if state_id in moving)
        if len(group) < _PAIR or not movers:
            continue
        for state_id in movers:
            blocked[state_id] = min(group - {state_id})
        for state_id in movers:
            group.discard(state_id)
            del moving[state_id]
            home = lore_second(current[state_id])
            seconds.setdefault(home, set()).add(state_id)
            pending.append(home)
    return blocked


def plan_borders(
    features: list[dict[str, Any]],
    before: TemporalWorldResolution,
    after: TemporalWorldResolution,
    old_converter: CalendarConverter | None,
    converter: CalendarConverter | None,
    event_names: dict[str, str],
    deleted: Collection[str] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Calculate new dates of followed states and explain each effect.

    Args:
        features: Features with a followed state, with all of their states.
        before: Resolution of the world as stored.
        after: Resolution of the proposed world.
        old_converter: Calendar of the stored world.
        converter: Calendar of the proposed world.
        event_names: Names of stored and proposed Events by ID.
        deleted: Events the change removes; their links are dropped.

    Returns:
        The state writes, and one review consequence for each moved, held or
        unlinked state.
    """
    resolve = _resolver()
    changes: list[dict[str, Any]] = []
    consequences: list[dict[str, Any]] = []
    for feature in features:
        states = {state["id"]: state for state in feature["states"]}
        current = {state_id: state["date"] for state_id, state in states.items()}
        candidates: dict[str, float] = {}
        affected: dict[str, ExactDate] = {}
        links: dict[str, EventBinding] = {}
        for state_id, state in states.items():
            if state["link"] is None:
                continue
            link = links[state_id] = EventBinding.from_dict(state["link"])
            new = resolve(after, link)
            if link.event_id in deleted:
                affected[state_id] = new
                continue
            if resolve(before, link) != new:
                affected[state_id] = new
            if new.date is not None and new.date != current[state_id]:
                candidates[state_id] = new.date
        blocked = _blocked_moves(current, candidates)
        moved = {
            state_id: date
            for state_id, date in candidates.items()
            if state_id not in blocked
        }
        order = _new_order(states, moved, links, event_names, converter)
        for state_id in states:
            if state_id not in links:
                continue
            link = links[state_id]
            date = current[state_id]
            follows = describe_link(
                link, event_names.get(link.event_id, "a missing Event")
            )
            new_date = moved.get(state_id)
            reason = ""
            if link.event_id in deleted:
                outcome = "unlinked"
                reason = "The Event is deleted. The date is kept and the link removed."
            elif state_id in moved:
                outcome = "moves"
                reason = "The date moves with the Event."
            elif state_id in blocked and state_id in affected:
                outcome = "stays"
                other = blocked[state_id]
                new_date = candidates[state_id]
                target = format_moment(new_date, converter)
                now = format_moment(current[other], old_converter)
                # Naming the other state's time only helps when it differs.
                reason = (
                    "The date stays. Following would move this state to "
                    f"{target}, where another state of this feature already is."
                    if now == target
                    else "The date stays. Following would put two states of this "
                    f"feature in the same second, at {target}: this one and the "
                    f"state now at {now}."
                )
            elif state_id in affected and affected[state_id].date is None:
                outcome = "paused"
                reason = (
                    "The date stays and the link pauses until the Event gives an "
                    f"exact date again. {affected[state_id].reason}"
                )
            else:
                continue
            if outcome in ("moves", "unlinked"):
                changes.append(
                    {
                        "state_id": state_id,
                        "marker_id": feature["marker_id"],
                        "map_id": feature["map_id"],
                        "before_date": date,
                        "after_date": moved.get(state_id, date),
                        "before_link": dict(states[state_id]["link"]),
                        "after_link": None
                        if outcome == "unlinked"
                        else dict(states[state_id]["link"]),
                    }
                )
            consequences.append(
                _consequence(
                    feature,
                    state_id,
                    outcome,
                    follows,
                    reason,
                    date,
                    new_date,
                    old_converter,
                    converter,
                    order if outcome == "moves" else [],
                )
            )
            if outcome == "moves":
                # Once per feature; repeating it would grow with the square.
                order = []
    return changes, consequences


def _new_order(
    states: dict[str, dict[str, Any]],
    moved: dict[str, float],
    links: dict[str, EventBinding],
    event_names: dict[str, str],
    converter: CalendarConverter | None,
) -> list[str]:
    """List a feature's states in their new order, if the order changes."""
    old = sorted(states, key=lambda key: (states[key]["date"], key))
    new = sorted(states, key=lambda key: (moved.get(key, states[key]["date"]), key))
    if old == new:
        return []
    lines = []
    for state_id in new:
        line = format_moment(moved.get(state_id, states[state_id]["date"]), converter)
        link = links.get(state_id)
        if link is not None:
            line += f" ({describe_link(link, event_names.get(link.event_id, '?'))})"
        lines.append(line)
    return lines


def _consequence(
    feature: dict[str, Any],
    state_id: str,
    outcome: str,
    follows: str,
    reason: str,
    date: float,
    new_date: float | None,
    old_converter: CalendarConverter | None,
    converter: CalendarConverter | None,
    order: list[str],
) -> dict[str, Any]:
    kind = "Path" if feature["feature_type"] == "path" else "Border"
    heading = f"{kind} of {feature['name']} — Map: {feature['map_name']}"
    before_text = format_moment(date, old_converter)
    after_text = before_text
    if outcome == "moves" and new_date is not None:
        after_text = format_moment(new_date, converter)
    explanation = f"Follows {follows}. {reason}"
    return {
        "kind": "border",
        "id": state_id,
        "name": feature["name"],
        "before": before_text,
        "after": after_text,
        "before_text": before_text,
        "after_text": after_text,
        "border": {
            "outcome": outcome,
            "map_id": feature["map_id"],
            "map_name": feature["map_name"],
            "marker_id": feature["marker_id"],
            "feature": feature["name"],
            "old_date": date,
            "new_date": new_date,
            "reason": reason,
            "new_order": order,
        },
        "review": {
            "section": SECTION,
            "heading": heading,
            "explanation": explanation,
            "boundaries": [],
            "before_text": before_text,
            "after_text": after_text,
            "timing_group": state_id,
            "details": f"Map: {feature['map_name']}\nState: {state_id}",
        },
    }


def notices(consequences: list[dict[str, Any]]) -> list[str]:
    """Summarize border effects for results without a review screen."""
    lines = []
    for item in consequences:
        if item["kind"] != "border":
            continue
        dates = item["before_text"]
        if item["border"]["outcome"] == "moves":
            dates += f" → {item['after_text']}"
        line = f"{item['review']['heading']}: {dates}. {item['review']['explanation']}"
        if item["border"]["new_order"]:
            line += " New order: " + "; ".join(item["border"]["new_order"])
        lines.append(line)
    return lines


def map_effects(changes: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Name each map whose dated states changed, so open maps reload."""
    by_map = {change["map_id"]: change["marker_id"] for change in changes}
    return [
        {
            "kind": "feature_geometry_states_changed",
            "map_id": map_id,
            "marker_id": marker_id,
        }
        for map_id, marker_id in by_map.items()
    ]
