"""
Tests for GraphDataService.

Tests the data layer that fetches and filters graph visualization data.
"""

import pytest

from src.core.entities import Entity
from src.core.events import Event
from src.core.graph_temporal import GraphTemporalMode
from src.services.graph_data_service import GraphDataService


@pytest.fixture
def populated_db(db_service):
    """Populates db with test entities, events, and relations."""
    # Create entities with tags
    entity1 = Entity(name="Character A", type="character")
    entity1.tags = ["protagonist", "hero"]
    db_service.insert_entity(entity1)

    entity2 = Entity(name="Location B", type="location")
    entity2.tags = ["city", "capital"]
    db_service.insert_entity(entity2)

    entity3 = Entity(name="Character C", type="character")
    entity3.tags = ["antagonist"]
    db_service.insert_entity(entity3)

    # Create events with tags
    event1 = Event(name="Battle of X", lore_date=1000.0)
    event1.tags = ["war", "major"]
    db_service.insert_event(event1)

    event2 = Event(name="Treaty of Y", lore_date=2000.0)
    event2.tags = ["peace", "major"]
    db_service.insert_event(event2)

    # Create relations
    db_service.insert_relation(entity1.id, entity2.id, "located_at")
    db_service.insert_relation(entity1.id, event1.id, "involved")
    db_service.insert_relation(entity3.id, event1.id, "caused")

    return {
        "db": db_service,
        "entities": [entity1, entity2, entity3],
        "events": [event1, event2],
    }


class TestGraphDataServiceInit:
    """Tests for GraphDataService initialization."""

    def test_init_creates_service(self):
        """GraphDataService can be instantiated."""
        service = GraphDataService()
        assert service is not None


class TestGetGraphData:
    """Tests for GraphDataService.get_graph_data method."""

    def test_get_graph_data_returns_all_nodes_without_filters(self, populated_db):
        """Returns all entities and events when no filters applied."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(populated_db["db"])

        # Should have 3 entities + 2 events = 5 nodes
        assert len(nodes) == 5
        assert populated_db["events"][1].id in {node["id"] for node in nodes}
        # Should have 3 relations = 3 edges
        assert len(edges) == 3

    def test_get_graph_data_filters_by_single_tag(self, populated_db):
        """Filters nodes by a single tag (include semantics)."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(
            populated_db["db"], include_tags=["protagonist"]
        )

        # Only entity1 has "protagonist" tag
        assert len(nodes) == 1
        assert nodes[0]["name"] == "Character A"

    def test_get_graph_data_filters_by_multiple_tags_or(self, populated_db):
        """Multiple tags filter with OR semantics (any tag matches)."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(
            populated_db["db"], include_tags=["protagonist", "city"]
        )

        # entity1 has "protagonist", entity2 has "city"
        assert len(nodes) == 2
        names = {n["name"] for n in nodes}
        assert names == {"Character A", "Location B"}

    def test_get_graph_data_filters_by_rel_type(self, populated_db):
        """Filters edges by relation type."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(
            populated_db["db"], include_rel_types=["involved"]
        )

        # Only edges with rel_type="involved" should be returned
        assert len(edges) == 1
        assert edges[0]["rel_type"] == "involved"

    def test_get_graph_data_filters_edges_include_connected_nodes(self, populated_db):
        """When filtering by rel_type, only connected nodes are included."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(
            populated_db["db"], include_rel_types=["located_at"]
        )

        # located_at connects entity1 -> entity2
        assert len(edges) == 1
        # Nodes should only include the two connected entities
        assert len(nodes) == 2
        names = {n["name"] for n in nodes}
        assert names == {"Character A", "Location B"}

    def test_get_graph_data_combined_filters(self, populated_db):
        """Combined tag and rel_type filters."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(
            populated_db["db"],
            include_tags=["protagonist"],
            include_rel_types=["involved"],
        )

        # When combining filters:
        # 1. rel_type filter: only "involved" edge (entity1→event1)
        # 2. Candidate nodes: entity1, event1 (connected by that edge)
        # 3. tag filter: only entity1 has "protagonist" tag
        # 4. Edges filtered: both source and target must be in filtered nodes
        # Since event1 doesn't have "protagonist", the edge is filtered out
        assert len(nodes) == 1
        assert nodes[0]["name"] == "Character A"
        assert len(edges) == 0  # Edge removed because target not in filtered nodes

    def test_get_graph_data_empty_result_for_nonexistent_tag(self, populated_db):
        """Returns empty result for non-existent tag."""
        service = GraphDataService()
        nodes, edges = service.get_graph_data(
            populated_db["db"], include_tags=["nonexistent"]
        )

        assert len(nodes) == 0
        assert len(edges) == 0

    @pytest.mark.ci_fast
    @pytest.mark.parametrize("lore_time", [None, 0.0])
    @pytest.mark.parametrize("relation_types", [None, ["located_at"], ["absent"]])
    def test_graph_request_reads_each_collection_once(
        self, populated_db, lore_time, relation_types
    ):
        db = populated_db["db"]
        connection = db.get_connection()
        statements = []
        connection.set_trace_callback(statements.append)
        try:
            nodes, edges = GraphDataService().get_graph_data(
                db, include_rel_types=relation_types, lore_time=lore_time
            )
        finally:
            connection.set_trace_callback(None)

        for table in ("entities", "events", "relations"):
            reads = [
                sql for sql in statements if sql.startswith(f"SELECT * FROM {table}")
            ]
            assert len(reads) == 1, reads
        if relation_types == ["absent"]:
            assert nodes == edges == []

    @pytest.mark.ci_fast
    def test_filtered_out_event_still_resolves_relation_anchor(self, populated_db):
        db = populated_db["db"]
        source, target = populated_db["entities"][:2]
        anchor = populated_db["events"][1]
        relation_id = db.insert_relation(
            source.id,
            target.id,
            "event_bound",
            {
                "temporal": {
                    "schema": 1,
                    "behavior": "stateful",
                    "start": {"anchor": {"anchor_id": f"event:{anchor.id}"}},
                    "end": {"status": "open"},
                },
            },
        )

        service = GraphDataService()
        options = {
            "include_tags": ["protagonist", "city"],
            "include_rel_types": ["event_bound"],
            "temporal_mode": GraphTemporalMode.AT_PLAYHEAD,
        }
        assert service.get_graph_data(db, lore_time=1999.0, **options) == ([], [])
        nodes, edges = service.get_graph_data(db, lore_time=2000.0, **options)
        assert [node["id"] for node in nodes] == [source.id, target.id]
        assert [edge["id"] for edge in edges] == [relation_id]
        assert edges[0]["validity_status"] == "definite"

    @pytest.mark.ci_fast
    def test_relation_attributes_are_preserved_on_graph_edges(self, db_service):
        source = Entity(name="A", type="person")
        target = Entity(name="Z", type="place")
        event = Event(name="Arrival", lore_date=10)
        db_service.insert_entity(target)
        db_service.insert_entity(source)
        db_service.insert_event(event)

        event_relation = db_service.insert_relation(event.id, source.id, "involves")
        metadata = {"notes": {"detail": "Arrived yesterday"}}
        authored = db_service.insert_relation(source.id, target.id, "visits", metadata)
        target_relation = db_service.insert_relation(target.id, event.id, "hosts")
        result = db_service.reconcile_mentions(
            source.id,
            "description",
            {
                target.id: [
                    {
                        "field": "description",
                        "start_offset": 0,
                        "end_offset": len(target.name) + 4,
                        "raw_target": target.name,
                    }
                ]
            },
        )
        mention = result["after"][0]

        service = GraphDataService()
        connection = db_service.get_connection()
        statements = []
        connection.set_trace_callback(statements.append)
        try:
            _, edges = service.get_graph_data(db_service)
            graph_statements = statements.copy()
            statements.clear()
            relation_types = service.get_all_relation_types(db_service)
        finally:
            connection.set_trace_callback(None)

        for calls in (graph_statements, statements):
            relation_reads = [
                sql for sql in calls if sql.startswith("SELECT * FROM relations")
            ]
            assert len(relation_reads) == 1
            assert "WHERE" not in relation_reads[0]
        assert [edge["id"] for edge in edges] == [
            authored,
            mention["id"],
            target_relation,
            event_relation,
        ]
        assert edges[0]["attributes"] == metadata
        assert edges[1]["attributes"] == mention["attributes"]
        assert edges[1]["attributes"]["generator"] == "wikilink"
        assert relation_types == ["hosts", "involves", "mentions", "visits"]

    @pytest.mark.ci_fast
    def test_bulk_relations_preserve_legacy_endpoint_matching(self, db_service):
        source = Entity(name="Source", type="person")
        target = Entity(name="Target", type="place")
        db_service.insert_entity(source)
        db_service.insert_entity(target)

        # Simulate unnormalized rows in this isolated in-memory database.
        connection = db_service.get_connection()
        connection.execute("DROP TRIGGER validate_relation_endpoints_insert")
        connection.executemany(
            "INSERT INTO relations (id, source_id, target_id, rel_type) "
            "VALUES (?, ?, ?, ?)",
            [
                ("1", "missing", target.id, "missing_source"),
                ("2", f"id:{source.id}", target.id, "prefixed_source"),
                ("3", source.id, "missing", "missing_target"),
                ("4", source.id, f"id:{target.id}", "prefixed_target"),
            ],
        )

        service = GraphDataService()
        _, edges = service.get_graph_data(db_service)
        endpoints = [
            (edge["rel_type"], edge["source_id"], edge["target_id"]) for edge in edges
        ]
        assert endpoints == [
            ("missing_target", source.id, "missing"),
            ("prefixed_target", source.id, target.id),
        ]
        assert service.get_all_relation_types(db_service) == [
            "missing_target",
            "prefixed_target",
        ]


class TestGetAllTags:
    """Tests for GraphDataService.get_all_tags method."""

    def test_get_all_tags_returns_unique_tags(self, populated_db):
        """Returns all unique tags across entities and events."""
        service = GraphDataService()
        tags = service.get_all_tags(populated_db["db"])

        expected = {
            "protagonist",
            "hero",
            "city",
            "capital",
            "antagonist",
            "war",
            "major",
            "peace",
        }
        assert set(tags) == expected

    def test_get_all_tags_empty_db(self, db_service):
        """Returns empty list for empty database."""
        service = GraphDataService()
        tags = service.get_all_tags(db_service)

        assert tags == []


class TestGetAllRelationTypes:
    """Tests for GraphDataService.get_all_relation_types method."""

    def test_get_all_relation_types_returns_unique_types(self, populated_db):
        """Returns all unique relation types."""
        service = GraphDataService()
        rel_types = service.get_all_relation_types(populated_db["db"])

        expected = {"located_at", "involved", "caused"}
        assert set(rel_types) == expected

    def test_get_all_relation_types_empty_db(self, db_service):
        """Returns empty list for empty database."""
        service = GraphDataService()
        rel_types = service.get_all_relation_types(db_service)

        assert rel_types == []
