"""Borders move with the Events they follow and never restrict them."""

import json

import pytest

from src.cli.event_timing import execute_timing
from src.commands.calendar_commands import UpdateCalendarConfigCommand
from src.commands.event_commands import DeleteEventCommand, UpdateEventCommand
from src.commands.event_timing_commands import ApplyEventTimingPlanCommand
from src.commands.event_timing_intents import request_for_command
from src.commands.feature_geometry_commands import (
    ReplaceFeatureGeometryStatesCommand,
)
from src.commands.timeline_move_command import TimelineMoveCommand
from src.commands.transfer_commands import ApplyTransferCommand
from src.core.calendar import CalendarConfig
from src.core.event_binding import EventBinding
from src.core.event_timing.solver import resolve_world
from src.core.events import Event
from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map
from src.core.marker import Marker
from src.core.temporal_expression import TemporalExpression, TemporalPrecision
from src.services.event_timing.planning import prepare_change, snapshot_fingerprint
from src.services.event_timing.store import capture, register
from src.services.transfer_import import prepare_import

pytestmark = pytest.mark.ci_fast

OFFSET = 86400
LINK = EventBinding("treaty", "start", OFFSET)


def _ring(size: float) -> list[dict[str, float]]:
    return [{"x": 0.1, "y": 0.1}, {"x": size, "y": 0.1}, {"x": size, "y": size}]


def _timing(value: float, end: float | None = None, **start) -> dict:
    timing = {
        "start": {"kind": "manual", "instant": value, **start},
        "end_mode": "none",
    }
    if end is not None:
        timing["end"] = {"kind": "manual", "instant": end}
        timing["end_mode"] = "independent"
    return {"_temporal_v2": {"schema": 2, "timing": timing}}


def _event(identity: str, value: float, end: float | None = None) -> Event:
    return Event(
        id=identity,
        name=identity,
        lore_date=None,
        attributes=_timing(value, end),
    )


@pytest.fixture
def world(db_service):
    db_service.insert_event(_event("treaty", 100.0, end=110.0))
    for number in ("1", "2"):
        db_service.insert_map(
            Map(id=f"map{number}", name=f"Map {number}", image_path="map.png")
        )
        db_service.insert_marker(
            Marker(
                id=f"marker{number}",
                map_id=f"map{number}",
                object_id=f"object{number}",
                object_type="entity",
                label=f"Realm {number}",
                x=0.3,
                y=0.2,
                feature_type="region",
                geometry=_ring(0.4),
            )
        )
        _add(db_service, number, (101.0, LINK, "bound"))
    return db_service


def _add(db, number: str, *states) -> None:
    marker = f"marker{number}"
    existing = db.feature_geometry_repo.snapshot_by_marker(marker)
    added = [
        FeatureGeometryState(
            marker,
            date,
            _ring(0.5),
            0.3,
            0.2,
            id=f"{name}{number}",
            event_binding=link,
        )
        for date, link, name in states
    ]
    command = ReplaceFeatureGeometryStatesCommand(
        f"map{number}", marker, existing, [*existing, *added]
    )
    result = command.execute(db)
    assert result.success, result.message


def _states(db, number: str) -> list[dict]:
    return db.feature_geometry_repo.snapshot_by_marker(f"marker{number}")


def _world(db):
    return (
        {event.id: event.to_dict() for event in db.get_all_events()},
        _states(db, "1"),
        _states(db, "2"),
    )


def _dates(db, number: str) -> dict[str, float]:
    return {row["id"]: row["effective_date"] for row in _states(db, number)}


def _plan(db, command):
    snapshot = capture(db)
    return prepare_change(snapshot, request_for_command(command, snapshot))


def _update(attributes) -> UpdateEventCommand:
    return UpdateEventCommand("treaty", {"attributes": attributes})


def _apply(db, attributes):
    command = _update(attributes)
    plan = _plan(db, command)
    assert not plan.errors, plan.errors
    register(db, plan)
    wrapped = ApplyEventTimingPlanCommand(command, plan.identity, plan.fingerprint)
    result = wrapped.execute(db)
    assert result.success, result.message
    return plan, wrapped, result


def _restored(command):
    """Send a command through the JSON that history stores."""
    restored = type(command).from_dict(json.loads(json.dumps(command.to_dict())))
    restored.restore_base_state(command.base_state_dict())
    return restored


def _outcomes(plan) -> dict[str, str]:
    return {
        item["id"]: item["border"]["outcome"]
        for item in plan.consequences
        if item["kind"] == "border"
    }


def test_moving_an_event_moves_borders_on_two_maps_in_one_step(world):
    original = _world(world)
    plan, command, result = _apply(world, _timing(200.0, end=210.0))

    assert plan.needs_review
    assert _outcomes(plan) == {"bound1": "moves", "bound2": "moves"}
    notice = plan.consequences[-1]["border"]
    assert (notice["old_date"], notice["new_date"]) == (101.0, 201.0)
    assert _dates(world, "1") == {"bound1": 201.0}
    assert _dates(world, "2") == {"bound2": 201.0}
    assert {effect["map_id"] for effect in result.data["effects"]} == {"map1", "map2"}
    assert len(result.data["border_notices"]) == 2
    moved = _world(world)

    command = _restored(command)
    undone = command.undo(world)
    assert {effect["map_id"] for effect in undone.data["effects"]} == {"map1", "map2"}
    assert _world(world) == original
    command = _restored(command)
    assert command.execute(world).success
    assert _world(world) == moved


def test_a_collision_keeps_the_date_and_lets_the_event_change(world):
    _add(world, "1", (201.0, None, "fixed"))
    plan, _, _ = _apply(world, _timing(200.0, end=210.0))

    assert _outcomes(plan) == {"bound1": "stays", "bound2": "moves"}
    assert _dates(world, "1") == {"bound1": 101.0, "fixed1": 201.0}
    assert world.get_event("treaty").lore_date == 200.0
    item = next(item for item in plan.consequences if item["id"] == "bound1")
    assert "Realm 1" in item["review"]["heading"]
    reason = item["border"]["reason"]
    assert "where another state of this feature already is" in reason
    assert "state now at" not in reason


def test_a_blocked_move_blocks_the_move_into_its_place(world):
    later = EventBinding("treaty", "start", 2 * OFFSET)
    _add(world, "1", (102.0, later, "later"), (102.0 + 1 / 86400, None, "wall"))
    _add(world, "1", (103.0, None, "fixed"))
    # "later" meets the fixed state at 103, so "bound" may not take 102.
    plan, _, _ = _apply(world, _timing(101.0, end=110.0))

    assert _outcomes(plan)["bound1"] == "stays"
    assert _outcomes(plan)["later1"] == "stays"
    assert _dates(world, "1")["bound1"] == 101.0


def test_states_may_pass_each_other_and_the_new_order_is_shown(world):
    _add(world, "1", (150.0, None, "fixed"))
    original = _world(world)
    plan, command, _ = _apply(world, _timing(200.0, end=210.0))

    item = next(item for item in plan.consequences if item["id"] == "bound1")
    assert len(item["border"]["new_order"]) == 2
    assert _dates(world, "1") == {"fixed1": 150.0, "bound1": 201.0}
    command.undo(world)
    assert _world(world) == original


def test_a_state_may_move_onto_the_date_another_one_leaves(world):
    _add(world, "1", (102.0, EventBinding("treaty", "start", 2 * OFFSET), "next"))
    original = _world(world)
    _, command, _ = _apply(world, _timing(101.0, end=110.0))

    assert _dates(world, "1") == {"bound1": 102.0, "next1": 103.0}
    command.undo(world)
    assert _world(world) == original


def test_an_inexact_date_pauses_the_link_until_it_is_exact_again(world):
    calendar = CalendarConfig.create_default()
    calendar.is_active = True
    world.insert_calendar_config(calendar)
    year = TemporalExpression(
        calendar_id=calendar.id, precision=TemporalPrecision.YEAR, year=1
    )
    vague = _timing(100.0)
    vague["_temporal_v2"]["timing"]["start"] = {
        "kind": "manual",
        "expression": year.to_dict(),
    }
    plan, _, _ = _apply(world, vague)

    assert _outcomes(plan) == {"bound1": "paused", "bound2": "paused"}
    assert _dates(world, "1") == {"bound1": 101.0}
    assert _states(world, "1")[0]["event_binding"] == LINK.to_dict()

    plan, _, _ = _apply(world, _timing(300.0))
    assert _outcomes(plan) == {"bound1": "moves", "bound2": "moves"}
    assert _dates(world, "1") == {"bound1": 301.0}


def test_removing_the_followed_end_pauses_the_link(world):
    _add(world, "1", (111.0, EventBinding("treaty", "end", OFFSET), "end"))
    plan, _, _ = _apply(world, _timing(100.0))

    assert _outcomes(plan) == {"end1": "paused"}
    assert _dates(world, "1")["end1"] == 111.0


def test_an_unrelated_change_reports_no_paused_links(world):
    _apply(world, _timing(100.0))
    world.insert_event(_event("other", 5.0))
    command = UpdateEventCommand("other", {"attributes": _timing(6.0)})

    assert _outcomes(_plan(world, command)) == {}


def test_links_change_the_fingerprint_only_where_they_exist(world, db_service):
    snapshot = capture(world)
    assert snapshot["border_links"]
    without = {key: snapshot[key] for key in snapshot if key != "border_links"}
    assert snapshot_fingerprint({**without, "border_links": []}) == (
        snapshot_fingerprint(without)
    )
    assert snapshot_fingerprint(snapshot) != snapshot_fingerprint(without)


def test_a_state_edited_after_the_review_refuses_the_stale_plan(world):
    command = _update(_timing(200.0, end=210.0))
    plan = _plan(world, command)
    _add(world, "1", (500.0, None, "new"))

    with pytest.raises(ValueError, match="Timing inputs changed"):
        register(world, plan)


def test_an_unreviewed_timing_change_is_refused_as_before(world):
    result = _update(_timing(200.0, end=210.0)).execute(world)

    assert not result.success and result.data["timing_review_required"]


def test_a_failure_in_the_last_state_write_changes_nothing(world):
    original = _world(world)
    command = _update(_timing(200.0, end=210.0))
    plan = _plan(world, command)
    register(world, plan)
    world.require_connection().execute(
        "CREATE TEMP TRIGGER fail_second_map BEFORE UPDATE OF anchor_event_id "
        "ON feature_geometry_states WHEN NEW.id = 'bound2' "
        "BEGIN SELECT RAISE(ABORT, 'disk full'); END"
    )
    wrapped = ApplyEventTimingPlanCommand(command, plan.identity, plan.fingerprint)

    with pytest.raises(Exception, match="disk full"):
        wrapped.execute(world)
    assert _world(world) == original


def test_the_command_line_reviews_and_then_reports_borders(world):
    command = _update(_timing(200.0, end=210.0))
    first = execute_timing(command, world)
    assert not first.success
    token = first.data["timing_review"]["fingerprint"]

    result = execute_timing(command, world, token)
    assert result.success, result.message
    assert "Realm 1" in result.message and "Realm 2" in result.message


def test_deleting_a_followed_event_keeps_dates_and_is_one_step(world):
    original = _world(world)
    command = DeleteEventCommand("treaty")
    result = command.execute(world)

    assert result.success, result.message
    assert len(result.data["border_notices"]) == 2
    assert _dates(world, "1") == {"bound1": 101.0}
    assert "event_binding" not in _states(world, "1")[0]

    command = _restored(command)
    undone = command.undo(world)
    assert {effect["map_id"] for effect in undone.data["effects"]} == {"map1", "map2"}
    assert _world(world) == original
    command = _restored(command)
    assert command.execute(world).success
    assert world.get_event("treaty") is None


def test_a_screen_is_asked_to_show_links_before_deleting(world):
    original = _world(world)
    result = _restored_request(DeleteEventCommand("treaty", review_links=True)).execute(
        world
    )

    assert not result.success
    assert [row["name"] for row in result.data["linked_borders_review"]] == [
        "Realm 1",
        "Realm 2",
    ]
    assert _world(world) == original


def _restored_request(command):
    return type(command).from_dict(command.to_dict())


def test_deletion_redo_refuses_when_the_links_differ(world):
    command = DeleteEventCommand("treaty")
    command.execute(world)
    command.undo(world)
    _add(world, "1", (400.0, EventBinding("treaty", "start", 300 * 86400), "more"))

    assert not command.execute(world).success


def _run(db, command):
    plan = _plan(db, command)
    assert not plan.errors, plan.errors
    register(db, plan)
    wrapped = ApplyEventTimingPlanCommand(command, plan.identity, plan.fingerprint)
    result = wrapped.execute(db)
    assert result.success, result.message
    return plan, wrapped


def test_a_timeline_drag_moves_followed_borders(world):
    original = _world(world)
    events = world.get_all_events()
    command = TimelineMoveCommand(
        {
            "event_id": "treaty",
            "target": 105.0,
            "mode": "offset",
            "generation": resolve_world(events, None).fingerprint,
        }
    )
    plan, wrapped = _run(world, command)

    assert _outcomes(plan) == {"bound1": "moves", "bound2": "moves"}
    assert _dates(world, "1") == {"bound1": 106.0}
    wrapped.undo(world)
    assert _world(world) == original


def test_an_import_that_moves_a_followed_event_moves_its_borders(world):
    original = _world(world)
    incoming = world.get_event("treaty").to_dict()
    incoming["attributes"] = _timing(200.0, end=210.0)
    preview = prepare_import(
        world,
        {"events": [incoming], "entities": [], "relations": []},
        {"mode": "update"},
    )

    assert not preview["errors"], preview["errors"]
    assert preview["timing_review"]["needs_review"]
    assert not ApplyTransferCommand(preview).execute(world).success
    _, wrapped = _run(world, ApplyTransferCommand(preview))
    assert _dates(world, "1") == {"bound1": 201.0}
    wrapped.undo(world)
    assert _world(world) == original


def test_a_calendar_change_recalculates_a_link_to_a_calendar_date(world):
    calendar = CalendarConfig.create_default()
    calendar.is_active = True
    world.insert_calendar_config(calendar)
    day = TemporalExpression(
        calendar_id=calendar.id,
        precision=TemporalPrecision.DAY,
        year=2,
        month=3,
        day=1,
    )
    dated = _timing(100.0)
    dated["_temporal_v2"]["timing"]["start"] = {
        "kind": "manual",
        "expression": day.to_dict(),
    }
    _run(world, _update(dated))
    before = _dates(world, "1")["bound1"]
    longer = CalendarConfig.from_dict(calendar.to_dict())
    longer.months[0].days += 5
    plan, wrapped = _run(world, UpdateCalendarConfigCommand(longer))

    assert _outcomes(plan) == {"bound1": "moves", "bound2": "moves"}
    assert (
        _dates(world, "1")["bound1"] == before + 10
    )  # years one and two each gain five days
    wrapped.undo(world)
    assert _dates(world, "1")["bound1"] == before


def test_a_new_order_is_stored_once_for_each_feature(world):
    later = [
        (101.0 + day, EventBinding("treaty", "start", (day + 1) * OFFSET), f"s{day}-")
        for day in range(1, 6)
    ]
    _add(world, "1", *later, (150.0, None, "fixed"))
    command = _update(_timing(200.0, end=210.0))
    plan = _plan(world, command)

    orders = {}
    for item in plan.consequences:
        if item["kind"] == "border" and item["border"]["new_order"]:
            orders.setdefault(item["border"]["marker_id"], []).append(
                item["border"]["new_order"]
            )
    assert [len(order) for order in orders["marker1"]] == [7]
