"""Worker-side placement regressions through the Longform command."""

import json
import math
from unittest.mock import patch

import pytest

from src.commands.longform_commands import MoveLongformEntryCommand
from src.core.entities import Entity
from src.core.events import Event
from src.services import longform_builder as longform

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def insert_section(db_service):
    def insert(row_id, position, parent=None, *, event=False):
        attrs = {
            "authored": row_id,
            "_longform": {
                "default": {"position": position, "parent_id": parent, "depth": 0}
            },
        }
        if event:
            db_service.insert_event(
                Event(id=row_id, name=row_id, lore_date=1.0, attributes=attrs)
            )
        else:
            db_service.insert_entity(
                Entity(id=row_id, name=row_id, type="test", attributes=attrs)
            )
        return attrs

    return insert


def _move(
    row_id,
    mode,
    target=None,
    *,
    parent=None,
    target_parent=None,
    event=False,
    target_event=False,
    adjacent=False,
):
    return MoveLongformEntryCommand(
        "events" if event else "entities",
        row_id,
        {"parent_id": parent},
        {},
        placement={
            "mode": mode,
            "target_table": ("events" if target_event else "entities")
            if target
            else None,
            "target_id": target,
            "target_parent_id": target_parent,
            "adjacent": adjacent,
        },
    )


def _order(db_service):
    return [
        row["id"]
        for row in longform.build_longform_sequence(db_service.require_connection())
    ]


def test_drop_before_negative_first_and_move_down_share_order(
    db_service, insert_section
):
    insert_section("first", -100)
    insert_section("moved", 10, event=True)
    before_first = _move("moved", "before", "first", event=True)
    assert before_first.execute(db_service).success
    assert _order(db_service) == ["moved", "first"]
    assert (
        longform.get_longform_meta(db_service.require_connection(), "events", "moved")[
            "position"
        ]
        < -100
    )
    move_down = _move("moved", "after", "first", event=True, adjacent=True)
    assert move_down.execute(db_service).success
    assert _order(db_service) == ["first", "moved"]


@pytest.mark.parametrize("right", [1.0, math.nextafter(1.0, math.inf)])
def test_exhausted_gap_respacing_is_local_and_undoable(
    db_service, insert_section, right
):
    insert_section("root", 5)
    original = {
        "left": insert_section("left", 1.0, "root", event=True),
        "right": insert_section("right", right, "root"),
        "moved": insert_section("moved", 40),
        "unrelated": insert_section("unrelated", 41),
    }
    getters = {"left": db_service.get_event}

    def attrs(row_id):
        return getters.get(row_id, db_service.get_entity)(row_id).attributes

    command = _move("moved", "before", "right", target_parent="root")
    pending = type(command).from_dict(json.loads(json.dumps(command.to_dict())))
    assert pending.execute(db_service).success
    assert _order(db_service) == ["root", "left", "moved", "right", "unrelated"]
    after = {row_id: attrs(row_id) for row_id in original}
    assert after["unrelated"] == original["unrelated"]
    assert [
        after[row_id]["_longform"]["default"]["position"]
        for row_id in ("left", "moved", "right")
    ] == [100, 200, 300]
    assert after["moved"]["_longform"]["default"]["depth"] == 1
    restored = type(command).from_dict(json.loads(json.dumps(pending.to_dict())))
    restored.undo(db_service)
    assert {row_id: attrs(row_id) for row_id in original} == original
    assert restored.execute(db_service).success
    assert {row_id: attrs(row_id) for row_id in original} == after


def test_repeated_insertions_preserve_requested_order(db_service, insert_section):
    insert_section("left", 1.0)
    insert_section("fixed", 2.0)
    inserted = []
    for index in range(60):
        row_id = f"entry-{index}"
        insert_section(row_id, 1000)
        assert _move(row_id, "before", "fixed").execute(db_service).success
        inserted.append(row_id)
    assert _order(db_service) == ["left", *inserted, "fixed"]


def test_drop_inside_and_back_to_root(db_service, insert_section):
    insert_section("moved", 1)
    insert_section("target", 2, event=True)
    insert_section("existing-child", 100, "target")
    insert_section("descendant", 100, "moved")
    assert (
        _move("moved", "inside", "target", target_event=True)
        .execute(db_service)
        .success
    )
    assert _order(db_service) == ["target", "existing-child", "moved", "descendant"]
    assert _move("moved", "root", parent="target").execute(db_service).success
    assert _order(db_service) == ["target", "existing-child", "moved", "descendant"]
    assert [
        row["heading_level"]
        for row in longform.build_longform_sequence(db_service.require_connection())
    ] == [1, 2, 1, 2]


def test_invalid_or_stale_placement_leaves_saved_outline_intact(
    db_service, insert_section
):
    insert_section("root", 1)
    insert_section("child", 20, "root")
    insert_section("other", 2)
    conn = db_service.require_connection()
    before = tuple(conn.iterdump())
    commands = [
        _move("root", "inside", "child", target_parent="root"),
        _move("root", "before", "missing"),
        _move("root", "after", "child", target_parent=None),
        _move("root", "before", "root"),
        _move("child", "before", "other", parent="root", adjacent=True),
    ]
    for command in commands:
        assert not command.execute(db_service).success
        assert tuple(conn.iterdump()) == before


def test_failed_respacing_rolls_back_every_update(db_service, insert_section):
    insert_section("left", 1, event=True)
    insert_section("right", 1)
    insert_section("moved", 50)
    conn = db_service.require_connection()
    before = tuple(conn.iterdump())
    insert = longform.insert_or_update_longform_meta

    def fail_second(conn, table, row_id, **kwargs):
        if row_id == "moved":
            raise ValueError("could not write this section")
        insert(conn, table, row_id, **kwargs)

    command = _move("moved", "before", "right")
    with patch.object(
        longform, "insert_or_update_longform_meta", side_effect=fail_second
    ):
        assert not command.execute(db_service).success
    assert tuple(conn.iterdump()) == before
    assert command.execute(db_service).success
