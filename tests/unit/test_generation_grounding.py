"""Production-path checks for the paired generation experiment."""

from dataclasses import replace

import pytest

from scripts.grounding_cases import seed
from src.core.ai_generation import GenerationRequest, PreparedGeneration
from src.core.authoring_context import ContextItem, ContextRelation
from src.core.generation_grounding import RULES, GroundingPolicy
from src.services.generation_evidence import GenerationEvidenceSelector
from src.services.generation_experiments import GenerationExperiments
from src.services.generation_worker import GenerationWorker
from src.services.prompt_builder import DESCRIPTION_DATE_POLICY


@pytest.mark.parametrize(
    "i,added,arms",
    [
        (0, "(Warden) guards Amber Vale (Keep)", "CE"),
        (11, "Ended by the viewing date", "CE"),
        (20, "Visit ended before Onyx Pier Opening began", "CE"),
        (24, "Their exact sequence is unknown", "CE"),
        (39, "zMaterial: basalt", "DE"),
        (38, "curates", "ABCDE"),
        (47, "assigned", ""),
    ],
)
def test_preparation(tmp_path, i, added, arms):
    path = tmp_path / "case.kraken"
    case = seed(path, i)
    exp = GenerationExperiments()
    for arm in "ABCDE":
        entry = exp._prepare(
            case["snapshot"],
            dict(case["args"], grounding_variant=arm),
            str(path),
            {"_embedding": {"provider": "offline"}},
            maps=True,
        )
        prompt = entry["baseline"]
        assert (added in prompt["user"]) == (arm in arms)
        assert ("Missing evidence means unknown" in prompt["system"]) == (arm in "BE")
        assert entry["diagnostics"]["variant"] == arm
        assert str(path) not in str(entry["diagnostics"])
        if i == 39:
            assert entry["diagnostics"]["budget_omissions"] == 9


def test_condense_mcp_and_frozen_restoration(tmp_path):
    path = tmp_path / "case.kraken"
    case = seed(path, 61)
    entry = GenerationExperiments()._prepare(
        case["snapshot"],
        dict(case["args"], grounding_variant="E"),
        str(path),
        {"_embedding": {"provider": "offline"}},
        maps=True,
    )
    assert entry["parameters"]["operation"] == "condense"
    assert set(entry["blocks"]) == {"task", "subject"}
    frozen = PreparedGeneration.from_dict(entry["prepared"])
    request = GenerationRequest(**{**entry["request"], "prepared": frozen})
    result = GenerationWorker(None, {}, 512, 0.7, request=request).prepare_context()
    assert result == frozen
    assert result.prompt["system"].count(DESCRIPTION_DATE_POLICY) == 1


@pytest.mark.parametrize("operation", RULES)
def test_author_control(operation):
    request = GenerationRequest(
        {"system": "Speak as a pilot.", "user": "Three lines."},
        operation=operation,
        grounding_variant="B",
        rag_enabled=False,
        authoring_context_enabled=False,
    )
    prompt = (
        GenerationWorker(None, {}, 512, 0.7, request=request).prepare_context().prompt
    )
    assert prompt["system"].startswith("Speak as a pilot.")
    assert RULES[operation] in prompt["system"]
    assert prompt["user"] == "Three lines."


def test_identity_and_whole_terms():
    selector = GenerationEvidenceSelector(
        GroundingPolicy("E"), "Rosewood, Chief   Steward", "a"
    )
    a = ContextItem("a", "entity", "Rose")
    b = ContextItem("b", "entity", "Rose", "Flower")
    assert ContextItem.from_dict(a.to_dict()) == a
    assert ContextItem.from_dict(b.to_dict()) == b
    fact = ContextRelation("id", a, b, "keeps", 0, "interval")
    assert selector.rank(fact) > 0
    selector.labels = {"keeps": {"forward_label": "chief_steward"}}
    assert selector.rank(fact) == 0
    other = replace(fact, id="id2", valid_from=120)
    assert selector.unique([fact, fact, other]) == [fact, other]
    hit = {"object_type": "entity", "object_id": "a", "text_content": "one", "score": 1}
    passages = selector.passages(
        [hit], [hit, dict(hit, text_content="two"), dict(hit, object_id="b")], 2, 0
    )
    assert [r["text_content"] for r in passages] == ["one", "two", "one"]
    assert selector.duplicates == 2


def test_requested_fact_survives_aggregate_limit(monkeypatch):
    from src.core.authoring_context import ContextAttribute, EntityAuthoringContext
    from src.services import entity_context_projection as projection

    selector = GenerationEvidenceSelector(GroundingPolicy("D"), "Material", "root")
    context = EntityAuthoringContext(
        entity_id="root",
        attributes=(
            ContextAttribute("Other", "x" * 2000),
            ContextAttribute("Material", "blue"),
        ),
    )
    monkeypatch.setattr(projection, "MAX_PROJECTION_CHARS", 1500)
    assert [
        a.name for a in projection.bound_projection(context, selector).attributes
    ] == ["Material"]


def test_requested_chronology_before_distance():
    from src.core.events import Event
    from src.services.event_chronology import chronology

    root = Event("Root", 100.0)
    events = [root, Event("A", 99.0), Event("B", 98.0), Event("C", 80.0)]
    selected = chronology(
        events, root, 100.0, None, True, None, set(), prefer=lambda name: name == "C"
    )
    assert [e.name for e in selected.groups["previous_events"]] == ["C", "A"]


def test_qualified_retrieval_cannot_reintroduce_authoritative_fact(db_service):
    from scripts.temporal_cases import identity
    from scripts.temporal_cases import seed as seed_temporal
    from src.core.entity_context_mode import EntityContextMode
    from src.services.retrieved_relations import qualified_relations

    seed_temporal(db_service)
    selector = GenerationEvidenceSelector(
        GroundingPolicy("E"), "rules", identity("Ilyra")
    )
    key = identity("Northwatch")
    facts = qualified_relations(
        db_service, [key], 135, EntityContextMode.AT_PLAYHEAD, 5, selector
    )[key]
    assert len(facts) == 1 and facts[0].source.classification == "person"
    assert facts[0].target.id == key
    selector.seen.add(facts[0].id)
    assert not qualified_relations(
        db_service, [key], 135, EntityContextMode.AT_PLAYHEAD, 5, selector
    )[key]


def test_temporal_pilot_matrix(db_service):
    from scripts.temporal_cases import CASES, extra_cases, identity
    from scripts.temporal_cases import seed as seed_temporal
    from src.core.entity_context_mode import EntityContextMode
    from src.services.authoring_context_builder import (
        AuthoringContextBuilder,
        format_entity_authoring_context,
        format_event_authoring_context,
    )

    seed_temporal(db_service)
    for name, day, task, answer in CASES:
        if name == "Vale":
            extra_cases(db_service)
        for arm in "ABCDE":
            policy = GroundingPolicy(arm)
            root = identity(name)
            selector = GenerationEvidenceSelector(policy, task, root)
            builder = AuthoringContextBuilder(db_service, selector=selector)
            if day is None:
                event = builder.build_event_context(root)
                text = format_event_authoring_context(event)
                if policy.typed and name == "Response":
                    assert "Revolt ended before Response began" in text
                if policy.typed and name in ("Death", "Revolt"):
                    assert "exact sequence is unknown" in text
                continue
            entity = builder.build_entity_context(
                root,
                mode=EntityContextMode.AT_PLAYHEAD,
                context_date=day,
                generation_include_undated=False,
            )
            text = format_entity_authoring_context(entity)
            if name == "Northwatch":
                rulers = {
                    r.source.name
                    for r in entity.temporal_history
                    if r.rel_type == "rules"
                }
                assert rulers == {answer}
            if name == "Port":
                assert ("capital" in text) == (answer == "capital")
            if name == "Vale":
                assert "timing uncertain" in text
