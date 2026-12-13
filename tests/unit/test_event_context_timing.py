"""Event World Context uses one timing authority per request."""

import json

import pytest

from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.date_parser import DateParser
from src.core.entities import Entity
from src.core.event_timing.definitions import EndpointDefinition, EventTimingDefinition
from src.core.events import Event
from src.services.authoring_context_builder import AuthoringContextBuilder


def _seed(db, root):
    db.insert_event(root)
    for name, attrs in {
        "legacy": {"valid_at_event": True},
        "binding": {"temporal": {"at": {"binding": "source_event"}}},
        "explicit": {"temporal": {"at": {"anchor": {"anchor_id": f"event:{root.id}"}}}},
        "fixed": {"temporal": {"at": {"exact": 20}}},
    }.items():
        target = Entity(name=name, type="person")
        db.insert_entity(target)
        db.insert_relation(root.id, target.id, name, attrs)


def _statuses(context):
    return {r.rel_type: r.temporal_status for r in context.direct_relations}


@pytest.mark.parametrize("complete", [False, True])
@pytest.mark.parametrize("semantic", [False, True])
def test_preview_and_historical_query_are_isolated(db_service, complete, semantic):
    saved = EventTimingDefinition(EndpointDefinition(instant=10))
    root = Event(
        name="Root", lore_date=10, attributes=saved.apply({}) if semantic else {}
    )
    _seed(db_service, root)
    builder = AuthoringContextBuilder(db_service, complete_anchors=complete)
    draft = EventTimingDefinition(EndpointDefinition(instant=20))
    preview = builder.build_event_context(
        root.id,
        context_date=20,
        draft_timing=json.dumps(draft.to_dict()) if semantic else "",
    )
    assert _statuses(preview) == dict.fromkeys(
        ["legacy", "binding", "explicit", "fixed"], "definite"
    )
    historical = builder.build_event_context(root.id, context_date=20, historical=True)
    assert _statuses(historical) == {"fixed": "definite"}
    assert _statuses(builder.build_event_context(root.id)) == dict.fromkeys(
        ["legacy", "binding", "explicit"], "definite"
    )
    assert db_service.get_event(root.id).attributes == root.attributes
    assert db_service.get_event(root.id).lore_date == 10


def test_draft_year_retains_uncertainty(db_service):
    config = CalendarConfig.create_default()
    db_service.insert_calendar_config(config)
    db_service.set_active_calendar_config(config.id)
    parser = DateParser(config)
    saved = parser.parse_expression("961")
    draft = parser.parse_expression("963")
    converter = CalendarConverter(config)
    root = Event(
        name="Root",
        lore_date=saved.representative_time(converter),
        attributes={"_temporal_v2": {"schema": 1, "expression": saved.to_dict()}},
    )
    _seed(db_service, root)
    definition = EventTimingDefinition(EndpointDefinition(expression=draft.to_dict()))
    context = AuthoringContextBuilder(db_service).build_event_context(
        root.id,
        context_date=draft.representative_time(converter),
        draft_timing=json.dumps(definition.to_dict()),
    )
    assert _statuses(context) == dict.fromkeys(
        ["legacy", "binding", "explicit"], "possible"
    )
    assert not context.reference_exact


def test_follow_draft_uses_resolved_anchor_not_layout_coordinate(db_service):
    anchor = Event(name="Anchor", lore_date=20)
    db_service.insert_event(anchor)
    root = Event(name="Root", lore_date=10)
    _seed(db_service, root)
    definition = EventTimingDefinition(
        EndpointDefinition(kind="event", anchor_id=f"event:{anchor.id}")
    )
    context = AuthoringContextBuilder(db_service).build_event_context(
        root.id, context_date=15, draft_timing=json.dumps(definition.to_dict())
    )
    assert context.context_date == 20
    assert _statuses(context) == dict.fromkeys(
        ["legacy", "binding", "explicit", "fixed"], "definite"
    )


def test_unresolved_draft_never_promotes_a_layout_date_to_fact(db_service):
    root = Event(name="Root", lore_date=10)
    _seed(db_service, root)
    definition = EventTimingDefinition(
        EndpointDefinition(kind="event", anchor_id="event:missing")
    )
    context = AuthoringContextBuilder(db_service).build_event_context(
        root.id, context_date=15, draft_timing=json.dumps(definition.to_dict())
    )
    assert _statuses(context) == dict.fromkeys(
        ["legacy", "binding", "explicit"], "indeterminate"
    )
    assert not context.reference_exact
