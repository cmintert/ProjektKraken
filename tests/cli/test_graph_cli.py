import argparse
import json
from contextlib import closing
from unittest.mock import patch

import pytest

from src.cli.graph import export_graph
from src.core.entities import Entity
from src.core.events import Event
from src.services.db_service import DatabaseService

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def mock_db_service():
    with patch("src.cli.graph.DatabaseService") as mock:
        yield mock


@pytest.fixture
def mock_graph_service():
    with patch("src.cli.graph.GraphDataService") as mock:
        yield mock


def test_export_graph_success(mock_db_service, mock_graph_service, tmp_path):
    """Test successful graph export."""
    out_file = tmp_path / "graph.json"
    args = argparse.Namespace(
        database="world.kraken",
        out_file=str(out_file),
        tags=None,
        rel_types=None,
        verbose=False,
    )

    service_instance = mock_graph_service.return_value
    nodes = [{"id": "1", "label": "Node 1"}]
    service_instance.get_graph_data.return_value = (nodes, [])

    assert export_graph(args) == 0

    assert out_file.exists()
    with open(out_file) as f:
        data = json.load(f)
        assert data == {"nodes": nodes, "edges": []}


def test_export_graph_preserves_edge_order_with_real_database(tmp_path):
    database = tmp_path / "world.kraken"
    out_file = tmp_path / "graph.json"
    with closing(DatabaseService(str(database))) as db:
        db.connect()
        source = Entity(name="A", type="person")
        target = Entity(name="Z", type="place")
        event = Event(name="Arrival", lore_date=10)
        db.insert_entity(target)
        db.insert_entity(source)
        db.insert_event(event)
        event_edge = db.insert_relation(event.id, target.id, "occurs_at")
        target_edge = db.insert_relation(target.id, source.id, "hosts")
        source_edge = db.insert_relation(source.id, target.id, "visits")

    args = argparse.Namespace(
        database=str(database),
        out_file=str(out_file),
        tags=None,
        rel_types=None,
        verbose=True,
    )
    assert export_graph(args) == 0
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert [edge["id"] for edge in data["edges"]] == [
        source_edge,
        target_edge,
        event_edge,
    ]


def test_export_graph_with_tags(mock_db_service, mock_graph_service, tmp_path):
    """Test graph export with tag filtering."""
    out_file = tmp_path / "graph.json"
    args = argparse.Namespace(
        database="world.kraken",
        out_file=str(out_file),
        tags="tag1, tag2",
        rel_types=None,
        verbose=False,
    )

    service_instance = mock_graph_service.return_value
    service_instance.get_graph_data.return_value = ([], [])

    assert export_graph(args) == 0

    service_instance.get_graph_data.assert_called_once()
    call_kwargs = service_instance.get_graph_data.call_args.kwargs
    assert call_kwargs["include_tags"] == ["tag1", "tag2"]


def test_export_graph_failure(mock_db_service, mock_graph_service, tmp_path):
    """Test failed graph export."""
    out_file = tmp_path / "graph.json"
    args = argparse.Namespace(
        database="world.kraken",
        out_file=str(out_file),
        tags=None,
        rel_types=None,
        verbose=False,
    )

    service_instance = mock_graph_service.return_value
    service_instance.get_graph_data.side_effect = Exception("DB Error")

    assert export_graph(args) == 1
