"""Graph Data Service Module.

Provides data fetching and filtering for graph visualization. Separates data access
concerns from the widget layer.
"""

import logging
from collections import defaultdict
from itertools import chain
from typing import TYPE_CHECKING, Any, Dict

from src.core.authoring_scope import AuthoringScope
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.graph_temporal import GraphTemporalMode, evaluate_graph_relation
from src.core.temporal_anchors import resolve_event_anchors

if TYPE_CHECKING:
    from src.core.entities import Entity
    from src.core.events import Event
    from src.services.db_service import DatabaseService


def _scoped_graph(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    scope: AuthoringScope | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if scope is None or not scope.tags:
        return nodes, edges
    visible = [node for node in nodes if scope.matches(node.get("tags", []))]
    ids = {node["id"] for node in visible}
    return visible, [
        edge for edge in edges if edge["source_id"] in ids and edge["target_id"] in ids
    ]


logger = logging.getLogger(__name__)


class GraphDataService:
    """Service for fetching graph visualization data.

    Provides methods to retrieve entities, events, and relations for graph
    visualization, with support for positive (include-only) filtering by tags and
    relation types.
    """

    def get_graph_data(
        self,
        db_service: "DatabaseService",
        include_tags: list[str] | None = None,
        include_rel_types: list[str] | None = None,
        lore_time: float | None = None,
        temporal_mode: GraphTemporalMode = GraphTemporalMode.ALL_RELATIONS,
        *,
        authoring_scope: AuthoringScope | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Fetches nodes (entities/events) and edges (relations) for graph display.

        Args:
            db_service: Database service instance.
            include_tags: If provided, only include items with any of these tags.
            include_rel_types: If provided, only include relations of these types.

        Returns:
            Tuple of (nodes, edges) where:
            - nodes: List of dicts with id, name, type, object_type keys
            - edges: List of dicts with source_id, target_id, rel_type, and
              attributes keys

        """
        entities = db_service.get_all_entities()
        events = db_service.get_all_events()
        all_relations = self._order_relations(
            db_service.get_all_relations(), entities, events
        )
        if lore_time is not None:
            config = db_service.get_active_calendar_config()
            converter = (
                CalendarConverter(config)
                if isinstance(config, CalendarConfig)
                else None
            )
            all_relations = self._evaluate_relations(
                all_relations, events, lore_time, temporal_mode, converter
            )

        # Filter relations by type if specified
        if include_rel_types:
            relations = [
                r for r in all_relations if r.get("rel_type") in include_rel_types
            ]
        else:
            relations = all_relations

        # Helper to strip 'id:' prefix if present
        def strip_id_prefix(id_str: str) -> str:
            return id_str[3:] if id_str.startswith("id:") else id_str

        # If filtering by rel_type, only include connected nodes
        connected_ids: set[str] | None = None
        if include_rel_types:
            connected_ids = set()
            for rel in relations:
                connected_ids.add(strip_id_prefix(rel["source_id"]))
                connected_ids.add(strip_id_prefix(rel["target_id"]))

        nodes = self._build_nodes(entities, events, include_tags, connected_ids)

        # Build edges list using strip_id_prefix to match node ID format
        edges = [
            {
                "id": r["id"],
                "source_id": strip_id_prefix(r["source_id"]),
                "target_id": strip_id_prefix(r["target_id"]),
                "rel_type": r["rel_type"],
                "attributes": r.get("attributes", {}),
                **{
                    key: r[key]
                    for key in (
                        "validity_status",
                        "temporal_behavior",
                        "temporal_summary",
                        "temporal_diagnostics",
                    )
                    if key in r
                },
            }
            for r in relations
        ]

        # If filtering by tags, also filter edges to only include those
        # where both source and target are in the filtered nodes
        if include_tags:
            node_ids = {n["id"] for n in nodes}
            edges = [
                e
                for e in edges
                if e["source_id"] in node_ids and e["target_id"] in node_ids
            ]

        return _scoped_graph(nodes, edges, authoring_scope)

    def get_all_tags(self, db_service: "DatabaseService") -> list[str]:
        """Returns all unique tags across entities and events.

        Args:
            db_service: Database service instance.

        Returns:
            List of unique tag strings, sorted alphabetically.

        """
        tags: set[str] = set()

        # Get tags from entities (returns Entity objects)
        for entity in db_service.get_all_entities():
            entity_tags = getattr(entity, "tags", [])
            tags.update(entity_tags)

        # Get tags from events (returns Event objects)
        for event in db_service.get_all_events():
            event_tags = getattr(event, "tags", [])
            tags.update(event_tags)

        return sorted(tags)

    def get_all_relation_types(self, db_service: "DatabaseService") -> list[str]:
        """Returns all unique relation types.

        Args:
            db_service: Database service instance.

        Returns:
            List of unique rel_type strings, sorted alphabetically.

        """
        all_relations = self._order_relations(
            db_service.get_all_relations(),
            db_service.get_all_entities(),
            db_service.get_all_events(),
        )
        return sorted({r.get("rel_type", "") for r in all_relations})

    def get_all_entity_types(self, db_service: "DatabaseService") -> list[str]:
        """Returns all unique entity types.

        Args:
            db_service: Database service instance.

        Returns:
            List of unique entity type strings, sorted alphabetically.

        """
        types = {getattr(e, "type", "entity") for e in db_service.get_all_entities()}
        return sorted(types)

    def get_lexicon_schema(self, db_service: "DatabaseService") -> Dict[str, list[str]]:
        """Returns the schema of types available for visual lexicon mapping.

        Dynamically discovers all distinct entity types and relation types
        from the database, providing the basis for user-defined visual styling.

        Args:
            db_service: Database service instance.

        Returns:
            Dictionary with 'entity_types' and 'relation_types' keys,
            each containing a sorted list of unique type strings.

        """
        return {
            "entity_types": self.get_all_entity_types(db_service),
            "relation_types": self.get_all_relation_types(db_service),
        }

    def get_all_attribute_keys(self, db_service: "DatabaseService") -> list[str]:
        """Returns all unique attribute keys across entities and events.

        Args:
            db_service: Database service instance.

        Returns:
            List of unique attribute key strings, sorted alphabetically.

        """
        keys: set[str] = set()

        # Get attributes from entities
        for entity in db_service.get_all_entities():
            keys.update(entity.attributes.keys())

        # Get attributes from events
        for event in db_service.get_all_events():
            keys.update(event.attributes.keys())

        # Filter out internal keys (starting with _)
        return sorted([k for k in keys if not k.startswith("_")])

    def _order_relations(
        self,
        relations: list[dict[str, Any]],
        entities: list["Entity"],
        events: list["Event"],
    ) -> list[dict[str, Any]]:
        """Group bulk-loaded rows in Entity and Event source order."""
        relations_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for relation in relations:
            relations_by_source[relation["source_id"]].append(relation)

        ordered = []
        # Match stored source IDs before the graph normalizes endpoint prefixes.
        source_ids = chain(
            (entity.id for entity in entities), (event.id for event in events)
        )
        for source_id in source_ids:
            ordered.extend(relations_by_source.pop(source_id, []))
        return ordered

    def _evaluate_relations(
        self,
        relations: list[dict[str, Any]],
        events: list["Event"],
        lore_time: float,
        temporal_mode: GraphTemporalMode,
        converter: CalendarConverter | None,
    ) -> list[dict[str, Any]]:
        """Evaluate relations against the complete request's Event collection."""
        events_by_id = {event.id: event for event in events}
        anchors = resolve_event_anchors(events, converter)
        evaluated = []
        for relation in relations:
            relation = dict(relation)
            source = events_by_id.get(relation["source_id"])
            if source is not None:
                relation.update(
                    source_event_date=source.lore_date,
                    source_event_attributes=source.attributes,
                )
            snapshot = evaluate_graph_relation(
                relation, lore_time, converter, temporal_mode, anchors
            )
            if snapshot is not None:
                evaluated.append(snapshot)
        return evaluated

    def _build_nodes(
        self,
        entities: list["Entity"],
        events: list["Event"],
        include_tags: list[str] | None,
        ids: set[str] | None,
    ) -> list[dict[str, Any]]:
        """Build nodes in source order using optional ID and OR tag filters."""

        def matches(item: "Entity | Event") -> bool:
            return (ids is None or item.id in ids) and (
                not include_tags
                or any(tag in getattr(item, "tags", []) for tag in include_tags)
            )

        nodes = [self._entity_to_node(entity) for entity in entities if matches(entity)]
        nodes.extend(self._event_to_node(event) for event in events if matches(event))
        return nodes

    def _entity_to_node(self, entity: Any) -> dict[str, Any]:
        """Converts an Entity object to a node dictionary.

        Args:
            entity: The Entity object to convert.

        Returns:
            A dictionary with id, name, type, object_type, tags, and
            attributes keys.

        """
        return {
            "id": entity.id,
            "name": getattr(entity, "name", "Unnamed"),
            "type": getattr(entity, "type", "entity"),
            "object_type": "entity",
            "tags": getattr(entity, "tags", []),
            "attributes": getattr(entity, "attributes", {}),
        }

    def _event_to_node(self, event: Any) -> dict[str, Any]:
        """Converts an Event object to a node dictionary.

        Args:
            event: The Event object to convert.

        Returns:
            A dictionary with id, name, type, object_type, tags, and
            attributes keys.

        """
        return {
            "id": event.id,
            "name": getattr(event, "name", "Unnamed"),
            "type": getattr(event, "type", "event"),
            "object_type": "event",
            "tags": getattr(event, "tags", []),
            "attributes": getattr(event, "attributes", {}),
        }
