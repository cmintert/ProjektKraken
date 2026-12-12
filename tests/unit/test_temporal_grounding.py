"""Cross-surface temporal grounding regressions."""

import pytest

from scripts.temporal_cases import evidence, extra_cases, identity, seed
from src.core.authoring_context import EventAuthoringContext
from src.core.entities import Entity
from src.core.entity_context_mode import EntityContextMode
from src.core.events import Event
from src.services.authoring_context_builder import AuthoringContextBuilder
from src.services.context_read_inputs import relevant_inputs
from src.services.mcp_facts import enrich_context
from src.services.mcp_temporal import McpTemporalReader
from src.services.rag_service import RAGService
from src.services.retrieved_relations import qualified_relations

pytestmark = pytest.mark.ci_fast


def test_chronology_and_budget(db_service):
    seed(db_service)
    assert "capital" in evidence(db_service, "Port", 135)
    for name, neighbor in (("Death", "Revolt"), ("Revolt", "Death")):
        context = AuthoringContextBuilder(db_service).build_event_context(
            identity(name)
        )
        assert neighbor in [e.name for e in context.possible_overlap_events]
        assert EventAuthoringContext.from_dict(context.to_dict()) == context
        assert f"After: {neighbor}" not in evidence(db_service, name, None)
    assert "Overlaps: War" in evidence(db_service, "Meeting", None)


def test_span_boundaries_and_limits(db_service):
    root = Event("Root", 20)
    for event in [
        root,
        Event("War", 1, lore_duration=20),
        Event("Ended", 0, lore_duration=20),
        Event("Same", 20),
        Event("Later", 21),
        *(Event(str(i), float(i)) for i in range(1, 20)),
    ]:
        db_service.insert_event(event)
    full = AuthoringContextBuilder(db_service).build_event_context(root.id)
    inputs = relevant_inputs(db_service, "event", root.id, lambda: False, day=20)
    limited = AuthoringContextBuilder(db_service, inputs=inputs).build_event_context(
        root.id
    )
    assert limited == full
    assert [r.name for r in limited.previous_events] == ["19", "Ended"]
    assert {r.name for r in limited.concurrent_events} == {"Same", "War"}
    assert "At the same time" in limited.concurrent_events[0].temporal_label
    assert dict(limited.omitted_counts)["previous_events"] == 18
    assert [r.name for r in limited.next_events] == ["Later"]


def test_joint_order_and_mcp(db_service):
    seed(db_service)
    extra_cases(db_service)
    assert "Before: Revolt" in evidence(db_service, "Response", None)
    root = db_service.get_event(identity("Death"))
    inputs = relevant_inputs(
        db_service, "event", root.id, lambda: False, day=root.lore_date
    )
    snapshot = AuthoringContextBuilder(db_service, inputs=inputs).build_event_context(
        root.id
    )
    assert snapshot == AuthoringContextBuilder(db_service).build_event_context(root.id)
    data = snapshot.to_dict()
    enrich_context(db_service, data, "event", root.id, McpTemporalReader(db_service))
    refs = data["possible_overlap_events"]
    assert all(
        r["temporal_status"] == "possible"
        and "temporal" in r
        and r["lore_date"] is None
        for r in refs
    )
    assert {r["name"] for r in refs} == {"Revolt", "Response"}
    draft = AuthoringContextBuilder(db_service).build_event_context(
        root.id, context_date=135
    )
    assert "Reference day" in draft.reference_label
    assert {e.name for e in draft.concurrent_events} == {"War", "Meeting"}


def test_qualified_preserves_identity_and_direction(db_service):
    seed(db_service)
    keys = [identity("Northwatch"), identity("Ilyra")]
    for day, expected in [(110, "Mara"), (135, "Ilyra"), (155, "Rowan")]:
        result = qualified_relations(
            db_service, keys, day, EntityContextMode.AT_PLAYHEAD, 5
        )
        rules = [r for group in result.values() for r in group if r.rel_type == "rules"]
        assert len(rules) == 1
        assert rules[0].source.id == identity(expected)
        assert rules[0].target.id == keys[0]
        assert rules[0].id and rules[0].temporal_evidence
    history = qualified_relations(
        db_service, keys, 135, EntityContextMode.HISTORY_TO_PLAYHEAD, 5
    )
    assert {r.source.name for r in history[keys[0]] if r.rel_type == "rules"} == {
        "Mara",
        "Ilyra",
    }


def test_no_fallback_to_legacy(tmp_path, monkeypatch):
    rag = RAGService(str(tmp_path / "absent.kraken"))
    hits = [
        {
            "name": "Harbor",
            "object_type": "entity",
            "object_id": "harbor",
            "text_content": "Description: A port.",
        }
    ]
    monkeypatch.setattr(rag, "search", lambda *a, **k: hits)
    monkeypatch.setattr(
        rag,
        "_fetch_relations_for_results",
        lambda *_: pytest.fail("legacy enrichment attempted"),
    )
    plain = rag.get_context("Harbor", enrichment="none")
    assert "A port." in plain
    assert rag.get_context("Harbor", enrichment="qualified", context_date=135) == plain
    assert rag.last_error == "RELATION_QUALIFICATION_UNAVAILABLE"
    assert not (tmp_path / "absent.kraken").exists()


def test_limits_follow_eligibility(db_service):
    seed(db_service)
    root = identity("Northwatch")
    for i in range(8):
        item = Entity(str(i), "person")
        db_service.insert_entity(item)
        db_service.insert_relation(item.id, root, "rules", {"valid_from": 160 + i})
    selected = qualified_relations(
        db_service, [root], 135, EntityContextMode.AT_PLAYHEAD, 5
    )
    assert [f.source.name for f in selected[root]] == ["Ilyra"]
    browsing = AuthoringContextBuilder(db_service).build_entity_context(
        identity("Port"), mode=EntityContextMode.AT_PLAYHEAD, context_date=135
    )
    assert len(browsing.attributes) == 24
    assert "capital" not in [f.value for f in browsing.attributes]
    assert "additional attributes omitted" not in evidence(db_service, "Port", 135)


def test_frozen_trials():
    from scripts.temporal_benchmark import prepare

    inputs = prepare()
    assert len(inputs) >= 20
    for item in inputs:
        prompts = item["prompts"]
        for key in "BCDE":
            assert item["facts"] in prompts[key]["user"]
        for key in "DE":
            assert item["prose"] in prompts[key]["user"]
        assert "Relations (A" not in prompts["D"]["user"]
    assert "Rowan --rules" in inputs[4]["prompts"]["C"]["user"]
    assert "Rowan --rules" not in inputs[4]["prompts"]["E"]["user"]
    assert "Before: Revolt" in inputs[-1]["facts"]


def test_unresolved_anchor_has_no_guessed_date(db_service):
    from src.core.event_timing.definitions import (
        EndpointDefinition,
        EventTimingDefinition,
    )

    root = Event("Root", 135)
    timing = EventTimingDefinition(
        EndpointDefinition("event", anchor_id="event:missing")
    )
    child = Event("Dependent", 99, attributes=timing.apply({}))
    unrelated = Event("Unrelated", 90, attributes=timing.apply({}))
    for event in (root, child, unrelated):
        db_service.insert_event(event)
    db_service.insert_relation(root.id, child.id, "related")
    result = AuthoringContextBuilder(db_service).build_event_context(root.id)
    assert not result.previous_events
    assert [item.name for item in result.uncertain_order_events] == ["Dependent"]
    assert result.uncertain_order_events[0].lore_date is None
    assert result.uncertain_order_events[0].temporal_status == "indeterminate"


def test_legacy_snapshot_and_shared_budget(db_service):
    old = EventAuthoringContext.from_dict({"event_id": "root", "context_date": 12})
    assert not old.possible_overlap_events and not old.uncertain_order_events
    seed(db_service)
    root = db_service.get_event(identity("Death"))
    for i in range(13):
        db_service.insert_event(Event(str(i), root.lore_date))
    result = AuthoringContextBuilder(db_service).build_event_context(root.id)
    assert len(result.concurrent_events) == 12
    assert not result.possible_overlap_events
    assert dict(result.omitted_counts)["concurrent_events"] == 1
    assert dict(result.omitted_counts)["possible_overlap_events"] == 1
    unbounded = AuthoringContextBuilder(db_service, bounded=False).build_event_context(
        root.id
    )
    assert (
        len(unbounded.concurrent_events) == 13
        and len(unbounded.possible_overlap_events) == 1
    )


def test_streamed_legacy_neighbors_do_not_load_unrelated_prose(db_service):
    root = Event("Root", 135)
    db_service.insert_event(root)
    with db_service.transaction():
        for i in range(300):
            db_service.insert_event(Event(str(i), i, description="irrelevant" * 100))
    inputs = relevant_inputs(db_service, "event", root.id, lambda: False, day=135)
    assert not inputs.timing_events
    assert [event.id for event in inputs.events] == [root.id]
    result = AuthoringContextBuilder(db_service, inputs=inputs).build_event_context(
        root.id
    )
    assert [x.name for x in result.previous_events] == ["133", "134"]
    assert [x.name for x in result.next_events] == ["136", "137"]


def test_qualification_requires_explicit_time_and_resets_warnings(tmp_path):
    rag = RAGService(str(tmp_path / "unused.kraken"))
    assert rag.format_hits([], "qualified") == ""
    assert rag.last_error
    assert rag.format_hits([], "none") == ""
    assert not rag.last_error
