"""Dated geometry can follow an Event without ever changing that Event."""

import dataclasses
import json
import sqlite3
from contextlib import closing

import pytest

from src.commands.feature_geometry_commands import (
    ReplaceFeatureGeometryStatesCommand,
    UpdateFeatureBaseGeometryCommand,
)
from src.commands.layer_commands import DeleteLayerSubtreeCommand
from src.commands.map_crud_commands import DeleteMapCommand
from src.commands.marker_commands import DeleteMarkerCommand
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.event_binding import EventBinding
from src.core.events import Event
from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map, MapLayerNode
from src.core.marker import Marker
from src.core.temporal_expression import TemporalExpression, TemporalPrecision
from src.services import geometry_binding_service
from src.services.db_service import DatabaseService

pytestmark = pytest.mark.ci_fast

TREATY_DAY = 100.0
OFFSET = 2 * 86400 + 3 * 3600 + 5
BOUND_DATE = 100.0 + OFFSET / 86400
BINDING = EventBinding("treaty", "start", OFFSET)
SECOND = 1 / 86400


def _ring(size: float) -> list[dict[str, float]]:
    return [{"x": 0.1, "y": 0.1}, {"x": size, "y": 0.1}, {"x": size, "y": size}]


def _event(identity: str, start: dict, **metadata) -> Event:
    return Event(
        id=identity,
        name=identity,
        lore_date=None,
        attributes={
            "_temporal_v2": {
                "schema": 2,
                "timing": {"start": start, "end_mode": "none"},
                **metadata,
            }
        },
    )


def _instant(value: float) -> dict:
    return {"kind": "manual", "instant": value}


def _follows(identity: str, days: float = 0.0) -> dict:
    return {
        "kind": "event",
        "anchor_id": f"event:{identity}",
        "endpoint": "start",
        "offset": {"unit": "days", "value": days},
    }


def _state(date: float, state_id: str = "state", binding=None, size: float = 0.5):
    return FeatureGeometryState(
        "marker", date, _ring(size), 0.3, 0.2, id=state_id, event_binding=binding
    )


def _populate(service) -> None:
    root = MapLayerNode(id="root", name="Root")
    root.children.append(MapLayerNode(id="object", name="Border", layer_type="region"))
    service.insert_map(Map(id="map", name="Map", image_path="map.png", layers=root))
    service.insert_marker(
        Marker(
            id="marker",
            map_id="map",
            object_id="object",
            object_type="entity",
            x=0.3,
            y=0.2,
            feature_type="region",
            geometry=_ring(0.4),
        )
    )
    service.insert_event(_event("treaty", _instant(TREATY_DAY)))


@pytest.fixture
def world(db_service):
    _populate(db_service)
    return db_service


def _states(db):
    return db.feature_geometry_repo.get_states("marker")


def _snapshot(db):
    return db.feature_geometry_repo.snapshot_by_marker("marker")


def _replace(db, *states):
    return ReplaceFeatureGeometryStatesCommand(
        "map", "marker", _snapshot(db), list(states)
    )


def _reload(command):
    """Send a command through the JSON that history stores."""
    restored = type(command).from_dict(json.loads(json.dumps(command.to_dict())))
    restored.restore_base_state(command.base_state_dict())
    return restored


def _events(db):
    return {event.id: event.to_dict() for event in db.get_all_events()}


@pytest.fixture
def bound(world):
    assert _replace(world, _state(BOUND_DATE, binding=BINDING)).execute(world).success
    return world


def test_a_state_without_a_binding_serialises_as_before():
    assert set(_state(1.0).to_dict()) == {
        "id",
        "marker_id",
        "effective_date",
        "geometry",
        "anchor_x",
        "anchor_y",
        "created_at",
        "modified_at",
    }


@pytest.mark.parametrize(
    "values",
    [
        ("", "start", 0),
        ("treaty", "middle", 0),
        ("treaty", "start", 1.5),
        ("treaty", "start", True),
        ("treaty", "start", 10**18),
    ],
)
def test_invalid_bindings_are_rejected(values):
    with pytest.raises(ValueError):
        EventBinding(*values)


def test_binding_survives_undo_redo_and_history_transport(world):
    before_events = _events(world)
    command = _replace(world, _state(BOUND_DATE, binding=BINDING))
    assert command.execute(world).success
    saved = _snapshot(world)
    assert _states(world)[0].event_binding == BINDING
    command = _reload(command)
    assert command.undo(world).success
    assert _snapshot(world) == []
    command = _reload(command)
    assert command.execute(world).success
    assert _snapshot(world) == saved
    assert _events(world) == before_events


def test_binding_survives_reopen_and_backup(tmp_path):
    path, copy = tmp_path / "world.kraken", tmp_path / "copy.kraken"
    with closing(DatabaseService(str(path))) as service:
        service.connect()
        _populate(service)
        command = _replace(service, _state(BOUND_DATE, binding=BINDING))
        assert command.execute(service).success
        saved = _snapshot(service)
        with closing(sqlite3.connect(copy)) as target:
            service.get_connection().backup(target)
    for database in (path, copy):
        with closing(DatabaseService(str(database))) as service:
            service.connect()
            assert _snapshot(service) == saved
            assert _states(service)[0].event_binding == BINDING


def test_loading_a_map_includes_the_binding(bound):
    rows = bound.feature_geometry_repo.get_states_for_map("map")
    assert [FeatureGeometryState.from_dict(row).event_binding for row in rows] == [
        BINDING
    ]


@pytest.mark.parametrize(
    "delete",
    [
        lambda path: DeleteMarkerCommand("marker"),
        lambda path: DeleteLayerSubtreeCommand("map", "object", world_root=str(path)),
        lambda path: DeleteMapCommand("map"),
    ],
    ids=["feature", "layer", "map"],
)
def test_deleting_and_restoring_a_feature_keeps_its_binding(bound, tmp_path, delete):
    saved, events = _snapshot(bound), _events(bound)
    command = delete(tmp_path)
    assert command.execute(bound).success
    assert _snapshot(bound) == []
    _reload(command).undo(bound)
    assert _snapshot(bound) == saved
    assert _events(bound) == events


def test_editing_a_shape_keeps_the_binding_even_while_the_event_is_inexact(bound):
    bound.insert_event(_event("treaty", _instant(500.0)))
    edited = dataclasses.replace(_states(bound)[0], geometry=_ring(0.8))
    events = _events(bound)
    assert _replace(bound, edited).execute(bound).success
    state = _states(bound)[0]
    assert (state.event_binding, state.effective_date) == (BINDING, BOUND_DATE)
    assert state.geometry == _ring(0.8)
    assert _events(bound) == events


def test_detaching_keeps_the_date_and_can_be_undone(bound):
    saved = _snapshot(bound)
    detached = dataclasses.replace(_states(bound)[0], event_binding=None)
    command = _replace(bound, detached)
    assert command.execute(bound).success
    assert _states(bound)[0].effective_date == BOUND_DATE
    assert _states(bound)[0].event_binding is None
    assert command.undo(bound).success
    assert _snapshot(bound) == saved


def test_detaching_cannot_move_the_date_in_the_same_step(bound):
    saved = _snapshot(bound)
    detached = dataclasses.replace(_states(bound)[0], event_binding=None)
    moved = dataclasses.replace(detached, effective_date=999.0)
    result = _replace(bound, moved).execute(bound)
    assert not result.success
    assert "keeps its current date" in result.message
    assert _snapshot(bound) == saved
    assert _replace(bound, detached).execute(bound).success
    assert _replace(bound, moved).execute(bound).success
    assert _states(bound)[0].effective_date == 999.0


@pytest.mark.parametrize("attributes", ["{broken", "", "[1]", "null", None])
def test_unreadable_attributes_of_another_event_do_not_block_a_binding(
    world, attributes
):
    world.insert_event(_event("legacy", _instant(1.0)))
    with world.transaction() as conn:
        conn.execute("UPDATE events SET attributes=? WHERE id='legacy'", (attributes,))
    result = _replace(world, _state(BOUND_DATE, binding=BINDING)).execute(world)
    assert result.success, result.message


def test_unreadable_attributes_of_the_followed_event_use_its_stored_date(world):
    """The repository reads such an Event as one with only its plain date."""
    with world.transaction() as conn:
        conn.execute(
            "UPDATE events SET attributes='{broken', lore_date=? WHERE id='treaty'",
            (TREATY_DAY,),
        )
    result = _replace(world, _state(BOUND_DATE, binding=BINDING)).execute(world)
    assert result.success, result.message


def test_connections_survive_text_that_only_python_reads(world):
    """Python writes Infinity, which strict JSON does not allow."""
    follower = _event("follower", _follows("treaty", 1.0))
    text = json.dumps({"zoom": float("inf"), **follower.attributes})
    world.insert_event(follower)
    with world.transaction() as conn:
        conn.execute("UPDATE events SET attributes=? WHERE id='follower'", (text,))
    link = EventBinding("follower", "start", 0)
    result = _replace(world, _state(101.0, binding=link)).execute(world)
    assert result.success, result.message


def test_removing_a_bound_state_undoes_and_redoes_with_its_binding(bound):
    saved, events = _snapshot(bound), _events(bound)
    command = _replace(bound)
    assert command.execute(bound).success
    assert _snapshot(bound) == []
    assert command.undo(bound).success
    assert _snapshot(bound) == saved
    assert _reload(command).execute(bound).success
    assert _snapshot(bound) == []
    assert _events(bound) == events


def test_changing_base_geometry_leaves_binding_and_event_alone(bound):
    saved, events = _snapshot(bound), _events(bound)
    marker = bound.get_marker("marker")
    before = {"geometry": marker.geometry, "x": marker.x, "y": marker.y}
    after = {"geometry": _ring(0.9), "x": 0.6, "y": 0.4}
    assert (
        UpdateFeatureBaseGeometryCommand("marker", before, after).execute(bound).success
    )
    assert _snapshot(bound) == saved
    assert _events(bound) == events


def test_a_binding_is_refused_when_the_event_moved_meanwhile(world):
    command = _replace(world, _state(BOUND_DATE, binding=BINDING))
    world.insert_event(_event("treaty", _instant(TREATY_DAY + 1)))
    result = command.execute(world)
    assert not result.success
    assert "no longer matches the Event" in result.message
    assert _snapshot(world) == []


def test_a_bound_state_cannot_be_given_a_different_date(bound):
    saved = _snapshot(bound)
    moved = dataclasses.replace(_states(bound)[0], effective_date=300.0)
    assert not _replace(bound, moved).execute(bound).success
    assert _snapshot(bound) == saved


def test_a_missing_event_or_end_gives_a_reason(world):
    for binding, words in (
        (EventBinding("gone", "start", 0), "no longer available"),
        (EventBinding("treaty", "end", 0), "no authored end"),
    ):
        result = _replace(world, _state(100.0, binding=binding)).execute(world)
        assert not result.success
        assert words in result.message
    assert _snapshot(world) == []


def test_an_uncertain_event_cannot_be_followed(world):
    calendar = CalendarConfig.create_default()
    world.insert_calendar_config(calendar)
    world.set_active_calendar_config(calendar.id)
    for precision, parts, accepted in (
        (TemporalPrecision.YEAR, {}, False),
        (TemporalPrecision.DAY, {"month": 3, "day": 12}, True),
    ):
        expression = TemporalExpression(calendar.id, 1218, precision=precision, **parts)
        world.insert_event(
            _event("treaty", {"kind": "manual", "expression": expression.to_dict()})
        )
        date = CalendarConverter(calendar).start_of_day(1218, 3, 12)
        state = _state(date, binding=EventBinding("treaty", "start", 0))
        assert _replace(world, state).execute(world).success is accepted


def test_only_connected_events_are_resolved(world, monkeypatch):
    world.insert_event(_event("feast", _follows("treaty", 1.0)))
    world.insert_event(
        _event(
            "siege",
            _instant(50.0),
            constraints=[
                {
                    "anchor_a": "event:siege",
                    "relation": "before",
                    "anchor_b": "event:treaty",
                }
            ],
        )
    )
    world.insert_event(_event("unrelated", _instant(1.0)))
    seen = []
    original = geometry_binding_service.resolve_world

    def record(events, converter):
        seen.append({event.id for event in events})
        return original(events, converter)

    monkeypatch.setattr(geometry_binding_service, "resolve_world", record)
    state = _state(101.0, binding=EventBinding("feast", "start", 0))
    assert _replace(world, state).execute(world).success
    assert seen == [{"treaty", "feast", "siege"}]


def test_states_in_the_same_second_conflict(world):
    result = _replace(
        world, _state(10.0, "first"), _state(10.0 + SECOND / 10, "second")
    ).execute(world)
    assert not result.success
    assert "same" in result.message
    assert (
        _replace(world, _state(10.0, "first"), _state(10.0 + SECOND, "second"))
        .execute(world)
        .success
    )


def _crowded(world):
    """Store two states closer than a second, as an older build could."""
    for state in (
        _state(10.0, "first"),
        _state(10.0 + SECOND / 10, "second"),
        _state(20.0, "third"),
    ):
        world.feature_geometry_repo.restore_snapshot(state.to_dict())
    return _states(world)


def test_an_older_world_with_crowded_states_stays_editable(world):
    first, second, third = _crowded(world)
    command = _replace(
        world,
        dataclasses.replace(first, geometry=_ring(0.7)),
        second,
        dataclasses.replace(third, effective_date=30.0),
    )
    assert command.execute(world).success
    assert command.undo(world).success
    assert _states(world) == [first, second, third]


def test_a_state_cannot_be_moved_into_a_crowded_second(world):
    first, second, third = _crowded(world)
    moved = dataclasses.replace(third, effective_date=10.0 + SECOND / 5)
    assert not _replace(world, first, second, moved).execute(world).success


def test_storage_blocks_removing_a_followed_event(bound):
    with pytest.raises(sqlite3.IntegrityError):
        bound.delete_event("treaty")
    assert _states(bound)[0].event_binding == BINDING


def test_history_from_before_bindings_still_undoes_and_redoes(world):
    """Older snapshots have no binding key, so equality must not need one."""
    old = _replace(world, _state(5.0))
    assert old.execute(world).success
    data = json.loads(json.dumps(old.to_dict()))
    assert "event_binding" not in json.dumps(data)
    command = _reload(old)
    assert command.undo(world).success
    assert _reload(command).execute(world).success
