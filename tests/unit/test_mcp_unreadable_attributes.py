"""One record with unreadable attributes never breaks reads about others."""

import json

import pytest

from src.core.entities import Entity
from src.core.events import Event
from src.services.context_read_inputs import relevant_inputs
from src.services.mcp_read_service import McpReadService

pytestmark = pytest.mark.ci_fast

UNREADABLE = ["{broken", "", "[1]", "null", None]


def call(db, tool, **arguments):
    return McpReadService().execute(
        db,
        {
            "tool": tool,
            "arguments": arguments,
            "world_id": "world-a",
            "world_name": "World A",
            "generation": "session-a",
            "scopes": ["longform"],
        },
        lambda: False,
    )["data"]


def store(db, table, identity, text):
    with db.transaction() as conn:
        conn.execute(f"UPDATE {table} SET attributes=? WHERE id=?", (text, identity))


def stored(db):
    conn = db.require_connection()
    return [
        tuple(row)
        for table in ("events", "entities")
        for row in conn.execute(f"SELECT id, attributes FROM {table} ORDER BY id")
    ]


def start(kind, **values):
    return {
        "_temporal_v2": {
            "schema": 2,
            "timing": {"start": {"kind": kind, **values}, "end_mode": "none"},
        }
    }


@pytest.fixture
def world(db_service):
    longform = {"_longform": {"default": {"position": 1.0, "parent_id": None}}}
    for identity in ("asked", "other"):
        attributes = {"_tags": [f"{identity} tag", "Shared"], **longform}
        db_service.insert_entity(
            Entity(f"Harbor {identity}", "place", id=identity, attributes=attributes)
        )
        db_service.insert_event(
            Event(
                f"Harbor siege {identity}",
                5.0,
                id=f"event-{identity}",
                attributes={**attributes, **start("manual", instant=5.0)},
            )
        )
    return db_service


def read_everything(db):
    """Run each read that inspects the attributes of records nobody asked for."""
    return {
        "event": call(db, "get_context", kind="event", id="event-asked"),
        "entity": call(db, "get_context", kind="entity", id="asked", date=5.0),
        "search": call(db, "search_world", query="Harbor", tags=["asked tag"]),
        "shared": call(db, "search_shared_content", query="Harbor"),
        "tags": call(db, "browse_facets", category="tags"),
    }


@pytest.mark.parametrize("text", UNREADABLE)
@pytest.mark.parametrize(
    ("table", "identity"), [("events", "event-other"), ("entities", "other")]
)
def test_unreadable_attributes_count_as_empty(world, table, identity, text):
    store(world, table, identity, "{}")
    expected = read_everything(world)
    store(world, table, identity, text)
    before = stored(world)
    assert read_everything(world) == expected
    assert stored(world) == before


def test_text_that_only_python_reads_keeps_tags_and_longform(world):
    """Python writes Infinity, which strict JSON does not allow."""
    expected = read_everything(world)
    for table, identity in (("events", "event-other"), ("entities", "other")):
        text = next(value for key, value in stored(world) if key == identity)
        attributes = {"zoom": float("inf"), **json.loads(text)}
        store(world, table, identity, json.dumps(attributes))
    actual = read_everything(world)
    for key in ("search", "shared", "tags"):
        assert actual[key] == expected[key]
    found = call(world, "search_world", query="Harbor", tags=["other tag"])
    assert {row["id"] for row in found["rows"]} == {"other", "event-other"}


def test_text_that_only_python_reads_keeps_associations_and_timing(world):
    text = next(value for key, value in stored(world) if key == "other")
    store(
        world,
        "entities",
        "other",
        json.dumps({"zoom": float("inf"), **json.loads(text)}),
    )
    inputs = relevant_inputs(world, "entity", "asked", lambda: False)
    assert "other" in {entity.id for entity in inputs.entities}

    timing = start("event", anchor_id="event:event-asked", endpoint="start")
    store(
        world,
        "events",
        "event-other",
        json.dumps({"zoom": float("inf"), **timing}),
    )
    inputs = relevant_inputs(world, "event", "event-asked", lambda: False, day=5.0)
    joint = {event.id: event.attributes for event in inputs.timing_events}
    assert joint["event-other"] == timing


@pytest.mark.parametrize("tags", ["plain", 5, {"a": 1}, None])
def test_tags_that_are_not_a_list_count_as_none(world, tags):
    store(world, "entities", "other", json.dumps({"_tags": tags}))
    inputs = relevant_inputs(world, "entity", "asked", lambda: False)
    assert "other" not in {entity.id for entity in inputs.entities}
