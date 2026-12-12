"""Experimental qualified enrichment for a frozen set of retrieval hits."""

from typing import Any

from src.core.authoring_context import ContextItem, ContextRelation
from src.core.entity_context_mode import EntityContextMode
from src.services.db_service import DatabaseService
from src.services.entity_context_projection import EntityContextProjectionService
from src.services.generation_evidence import GenerationEvidenceSelector, qualify_ended
from src.services.relation_vocabulary_reader import read_vocabulary, with_display_text


def qualified_relations(
    db: DatabaseService,
    ids: list[str],
    day: float,
    mode: EntityContextMode,
    limit: int,
    selector: GenerationEvidenceSelector | None = None,
) -> dict[str, tuple[ContextRelation, ...]]:
    """Evaluate before limiting. Use the same evidence and wording as World Context."""
    if mode == EntityContextMode.ALL_HISTORY:
        raise ValueError("Qualified retrieval requires a dated mode")
    events = {e.id: e for e in db.get_all_events()}
    projection = EntityContextProjectionService(db, mode, day, events)
    vocabulary = read_vocabulary(db.require_connection())
    typed = bool(selector and selector.policy.typed)
    ranker = selector if selector and selector.policy.select else None
    if ranker:
        ranker.labels = vocabulary
    seen: set[str] = set(ranker.seen) if ranker else set()
    result = {}

    def endpoint(key: str) -> ContextItem | None:
        if key in events:
            return ContextItem(
                key, "event", events[key].name, events[key].type if typed else ""
            )
        entity = db.get_entity(key)
        return (
            ContextItem(key, "entity", entity.name, entity.type if typed else "")
            if entity
            else None
        )

    def project(row: dict[str, Any]) -> ContextRelation | None:
        source = endpoint(row["source_id"])
        target = endpoint(row["target_id"])
        if source is None or target is None:
            return None
        fact = projection.relation(row, source, target, 1)
        if typed and fact and mode == EntityContextMode.HISTORY_TO_PLAYHEAD:
            return qualify_ended(fact, day)
        return fact

    for key in dict.fromkeys(ids):
        candidates = [
            fact
            for row in db.get_relations_for_item(key)
            if row["id"] not in seen and (fact := project(row)) is not None
        ]
        candidates.sort(
            key=lambda f: (
                f.temporal_status != "definite",
                f.rel_type,
                f.source.id,
                f.target.id,
                f.id,
            )
        )
        if ranker and len(candidates) > limit:
            candidates.sort(key=ranker.rank)
        selected = tuple(
            with_display_text(f, key, vocabulary) if vocabulary else f
            for f in candidates[:limit]
        )
        seen.update(f.id for f in selected)
        result[key] = selected
    return result
