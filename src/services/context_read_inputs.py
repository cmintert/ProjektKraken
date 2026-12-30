"""Relevant worker-owned inputs for the shared authoring-context projection."""

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from src.core.entities import Entity
from src.core.events import Event
from src.core.mcp_access import McpFailure
from src.services.db_service import DatabaseService
from src.services.repositories.readable_attributes import parse_attributes

MAX_RELEVANT = 5000


@dataclass
class ContextReadInputs:
    """Detached relevant records; projection semantics remain in the shared builder."""

    entities: list[Entity]
    events: list[Event]
    relations: list[dict[str, Any]]
    memberships: dict[str, list[dict[str, Any]]]
    timing_events: list[Event] | None = None


def checkpoint(expired: Callable[[], bool]) -> None:
    """Release the worker promptly when an investigation is no longer authorized."""
    if expired():
        raise McpFailure("TIMEOUT")


def timing_component_ids(
    db: DatabaseService,
    seeds: set[str],
    expired: Callable[[], bool],
    graph: dict[str, set[str]] | None = None,
) -> set[str]:
    """Include both directions and constraint owners before solving any subset."""
    graph = timing_graph(db, expired) if graph is None else graph
    found, pending = set(seeds), list(seeds)
    while pending:
        checkpoint(expired)
        found_now = graph.get(pending.pop(), set()) - found
        found.update(found_now)
        pending.extend(found_now)
        if len(found) > MAX_RELEVANT:
            raise McpFailure("CONTEXT_LIMIT")
    return found


def timing_graph(
    db: DatabaseService, expired: Callable[[], bool]
) -> dict[str, set[str]]:
    """Discover thin timing references once, without loading unrelated prose.

    SQLite fails the whole query on one malformed text, so only strict JSON is
    read there. Python reads the rest exactly as the Event repository does.
    """
    graph: dict[str, set[str]] = {}
    for row in db.require_connection().execute(
        "SELECT id, CASE WHEN json_valid(attributes) "
        "AND json_type(attributes, '$._temporal_v2')='object' "
        "THEN json_extract(attributes, '$._temporal_v2') END timing, "
        "CASE WHEN NOT json_valid(attributes) THEN attributes END irregular "
        "FROM events"
    ):
        checkpoint(expired)
        timing = json.loads(row["timing"]) if row["timing"] else {}
        if row["irregular"]:
            timing = parse_attributes(row["irregular"]).get("_temporal_v2")
        refs = timing_references(timing)
        for reference in refs:
            graph.setdefault(row["id"], set()).add(reference)
            graph.setdefault(reference, set()).add(row["id"])
    return graph


def timing_references(value: Any) -> set[str]:
    """Read authored references without treating projection caches as evidence."""
    refs: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"anchor_id", "anchor_a", "anchor_b"} and isinstance(item, str):
                if item.startswith("event:"):
                    refs.add(item.removeprefix("event:").removesuffix(":end"))
            elif key != "projection":
                refs.update(timing_references(item))
    elif isinstance(value, list):
        for item in value:
            refs.update(timing_references(item))
    return refs


def relevant_inputs(
    db: DatabaseService,
    kind: str,
    identifier: str,
    expired: Callable[[], bool],
    *,
    day: float | None = None,
    bounded: bool = True,
) -> ContextReadInputs:
    """Discover associations without materializing unrelated descriptions/models."""
    found, frontier, relations = {identifier}, {identifier}, {}
    for _ in range(3):
        following: set[str] = set()
        for item_id in sorted(frontier):
            checkpoint(expired)
            for relation in db.get_relations_for_item(item_id):
                relations[relation["id"]] = relation
                following.update((relation["source_id"], relation["target_id"]))
        frontier = following - found
        found.update(frontier)
        _check_size(found, relations)
    memberships = (
        _shared_memberships(db, identifier, expired) if kind == "entity" else {}
    )
    if kind == "entity":
        found.update(_association_ids(db, identifier, memberships, expired))
    timing = (
        _timing_records(db, expired, bounded)
        if kind == "event" and day is not None
        else None
    )
    _check_size(found, relations)
    entities, events = [], []
    for item_id in sorted(found):
        checkpoint(expired)
        entity = db.get_entity(item_id)
        if entity is not None:
            entities.append(entity)
        event = db.get_event(item_id)
        if event is not None:
            events.append(event)
    loaded_ids = {event.id for event in events}
    event_ids = set(loaded_ids)
    for relation in relations.values():
        event_ids.update(
            timing_references(relation.get("attributes", {}).get("temporal", {}))
        )
    component = timing_component_ids(db, event_ids, expired)
    events.extend(
        event
        for item_id in sorted(component - loaded_ids)
        if (event := db.get_event(item_id)) is not None
    )
    return ContextReadInputs(
        entities, events, list(relations.values()), memberships, timing
    )


def _check_size(found: set[str], relations: dict[str, Any]) -> None:
    if len(found) > MAX_RELEVANT or len(relations) > MAX_RELEVANT:
        raise McpFailure("CONTEXT_LIMIT")


def _association_ids(
    db: DatabaseService,
    identifier: str,
    memberships: dict[str, list[dict[str, Any]]],
    expired: Callable[[], bool],
) -> set[str]:
    root = db.get_entity(identifier)
    if root is None:
        return set()
    names = {str(tag).strip().casefold() for tag in root.tags}
    names.update(
        tag["name"].strip().casefold() for tag in memberships.get(identifier, [])
    )
    found: set[str] = set()
    for row in db.require_connection().execute(
        "SELECT id, CASE WHEN json_valid(attributes) "
        "AND json_type(attributes,'$._tags')='array' "
        "THEN json_extract(attributes,'$._tags') END tags, "
        "CASE WHEN NOT json_valid(attributes) THEN attributes END irregular "
        "FROM entities"
    ):
        checkpoint(expired)
        legacy = json.loads(row["tags"]) if row["tags"] else []
        if row["irregular"]:
            legacy = parse_attributes(row["irregular"]).get("_tags")
            legacy = legacy if isinstance(legacy, list) else []
        tags = {str(tag).strip().casefold() for tag in legacy}
        tags.update(
            tag["name"].strip().casefold() for tag in memberships.get(row["id"], [])
        )
        if names & tags:
            found.add(row["id"])
    for marker in db.get_markers_for_object(identifier, "entity"):
        found.update(
            item.object_id
            for item in db.get_markers_for_map(marker.map_id)
            if item.object_type == "entity"
        )
    return found


def _shared_memberships(
    db: DatabaseService, identifier: str, expired: Callable[[], bool]
) -> dict[str, list[dict[str, Any]]]:
    """Stream classification discovery; retain only the root's shared tag names."""
    root = db.get_entity(identifier)
    root_tags = db.get_tags_for_entity(identifier)
    names = {str(tag).strip().casefold() for tag in root.tags} if root else set()
    names.update(tag["name"].strip().casefold() for tag in root_tags)
    memberships: dict[str, list[dict[str, Any]]] = {identifier: root_tags}
    if not names:
        return memberships
    for row in db.require_connection().execute(
        "SELECT j.entity_id,t.id,t.name FROM entity_tags j JOIN tags t ON t.id=j.tag_id"
    ):
        checkpoint(expired)
        if row["entity_id"] != identifier and row["name"].strip().casefold() in names:
            memberships.setdefault(row["entity_id"], []).append(
                {"id": row["id"], "name": row["name"]}
            )
    return memberships


def _timing_records(
    db: DatabaseService, expired: Callable[[], bool], bounded: bool
) -> list[Event]:
    """Keep only joint solver inputs. Independent legacy rows stream separately."""
    records: list[Event] = []
    anchors: set[str] = set()
    for row in db.require_connection().execute(
        "SELECT id,name,type,lore_date,lore_duration,"
        "CASE WHEN json_valid(attributes) "
        "THEN json_extract(attributes,'$._temporal_v2') END timing, "
        "CASE WHEN NOT json_valid(attributes) THEN attributes END irregular "
        "FROM events WHERE CASE WHEN json_valid(attributes) "
        "THEN json_type(attributes,'$._temporal_v2')='object' "
        "ELSE attributes IS NOT NULL END"
    ):
        checkpoint(expired)
        timing = (
            json.loads(row["timing"])
            if row["irregular"] is None
            else parse_attributes(row["irregular"]).get("_temporal_v2")
        )
        if not isinstance(timing, dict):
            continue
        anchors.update(timing_references(timing))
        records.append(
            Event(
                row["name"],
                row["lore_date"],
                id=row["id"],
                type=row["type"],
                lore_duration=row["lore_duration"],
                attributes={"_temporal_v2": timing},
            )
        )
        if len(records) > MAX_RELEVANT:
            raise McpFailure("CONTEXT_LIMIT")
    for key in sorted(anchors - {event.id for event in records}):
        checkpoint(expired)
        if (event := db.get_event(key)) is not None:
            records.append(event)
    if len(records) > MAX_RELEVANT or (
        not bounded
        and db.require_connection().execute("SELECT count(*) FROM events").fetchone()[0]
        > MAX_RELEVANT
    ):
        raise McpFailure("CONTEXT_LIMIT")
    return records


def independent_events(
    db: DatabaseService, joint: list[Event], cancel: Callable[[], bool] | None
) -> Iterator[Event]:
    """Stream numeric neighbors without loading unrelated descriptions or assets."""
    known = {e.id for e in joint}
    for row in db.require_connection().execute(
        "SELECT id,name,type,lore_date,lore_duration FROM events"
    ):
        if cancel is not None:
            checkpoint(cancel)
        if row["id"] not in known:
            yield Event(
                row["name"],
                row["lore_date"],
                id=row["id"],
                type=row["type"],
                lore_duration=row["lore_duration"],
            )
