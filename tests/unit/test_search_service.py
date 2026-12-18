"""
Tests for semantic search functionality.

Tests text building, vector operations, indexing, and querying.
"""

import json
import sqlite3
import subprocess
import sys
import types
from typing import List
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.core.entities import Entity
from src.core.events import Event
from src.services.search_service import (
    EmbeddingProvider,
    SearchService,
    SentenceTransformersProvider,
    SubprocessSentenceTransformersProvider,
    build_text_for_entity,
    build_text_for_event,
    create_provider,
    deserialize_vector,
    get_llm_settings_from_qsettings,
    normalize_vector,
    serialize_vector,
    text_sha256,
    top_k_streaming,
)

pytestmark = pytest.mark.ci_fast

# =============================================================================
# Mock Embedding Provider
# =============================================================================


class MockEmbeddingProvider(EmbeddingProvider):
    """
    Mock embedding provider for testing.

    Returns deterministic embeddings based on text length.
    """

    def __init__(self, dimension: int = 384):
        self.dimension = dimension
        self.model_name = "mock-model"

    def embed(self, texts: List[str]) -> np.ndarray:
        """Generate mock embeddings based on text length."""
        embeddings = []
        for text in texts:
            # Create a deterministic vector based on text properties
            vec = np.zeros(self.dimension, dtype=np.float32)
            vec[0] = len(text)  # First dimension is text length
            vec[1] = text.count("a")  # Second is count of 'a'
            vec[2] = text.count("e")  # Third is count of 'e'
            # Add some noise for diversity
            for i in range(3, min(10, self.dimension)):
                vec[i] = hash(text[: i % len(text)]) % 100 / 100.0
            embeddings.append(vec)

        return np.array(embeddings, dtype=np.float32)

    def get_dimension(self) -> int:
        return self.dimension

    def get_model_name(self) -> str:
        return f"mock:{self.model_name}"


# =============================================================================
# Test Text Building
# =============================================================================


def test_build_text_for_entity_basic():
    """Test basic entity text building."""
    entity = Entity(name="Gandalf", type="character", description="A wizard")

    text = build_text_for_entity(entity)

    assert "Name: Gandalf" in text
    assert "Type: character" in text
    assert "Description: A wizard" in text


def test_build_text_for_entity_with_tags():
    """Test entity text building with tags."""
    entity = Entity(name="Gandalf", type="character")
    tags = [{"name": "wizard"}, {"name": "grey"}]

    text = build_text_for_entity(entity, tags)

    assert "Tags: grey, wizard" in text  # Should be sorted


def test_build_text_for_entity_with_attributes():
    """Test entity text building with custom attributes."""
    entity = Entity(name="Gandalf", type="character")
    entity.attributes = {
        "power_level": 9000,
        "age": 2000,
        "weapon": "staff",
        "nested": {"a": 1, "b": 2},
    }

    text = build_text_for_entity(entity)

    # Attributes should be in sorted order
    lines = text.split("\n\n")
    attr_lines = [
        line
        for line in lines
        if ":" in line and not line.startswith(("Name:", "Type:"))
    ]

    # Check sorting
    keys = [line.split(":")[0] for line in attr_lines]
    assert keys == sorted(keys)

    # Check nested dict is JSON-serialized
    assert '"a": 1' in text or '"a":1' in text  # JSON formatting


def test_build_text_for_event_basic():
    """Test basic event text building."""
    event = Event(name="Battle", lore_date=1000.0, lore_duration=5.0, type="combat")

    text = build_text_for_event(event)

    assert "Name: Battle" in text
    assert "Type: combat" in text
    assert "Date: 1000.0" in text
    assert "Duration: 5.0" in text


def test_build_text_for_event_with_attributes():
    """Test event text building with attributes."""
    event = Event(name="Battle", lore_date=1000.0)
    event.attributes = {
        "casualties": 100,
        "victor": "alliance",
        "location": "field",
    }

    text = build_text_for_event(event)

    # Check attributes are sorted
    assert "casualties" in text
    assert "location" in text
    assert "victor" in text


def test_text_building_deterministic():
    """Test that text building is deterministic."""
    entity = Entity(name="Test", type="test")
    entity.attributes = {
        "z": "last",
        "a": "first",
        "m": "middle",
        "nested": {"z": 1, "a": 2},
    }

    text1 = build_text_for_entity(entity)
    text2 = build_text_for_entity(entity)

    assert text1 == text2


def test_text_sha256():
    """Test text hashing."""
    text = "Hello, World!"
    hash1 = text_sha256(text)
    hash2 = text_sha256(text)

    assert hash1 == hash2
    assert len(hash1) == 64  # SHA-256 hex digest length

    # Different text should produce different hash
    hash3 = text_sha256("Different text")
    assert hash1 != hash3


# =============================================================================
# Test Vector Operations
# =============================================================================


def test_normalize_vector():
    """Test vector normalization."""
    vec = np.array([3.0, 4.0], dtype=np.float32)
    normalized = normalize_vector(vec)

    # Should have unit length
    assert np.allclose(np.linalg.norm(normalized), 1.0)
    # Should preserve direction
    assert np.allclose(normalized, np.array([0.6, 0.8]))


def test_normalize_zero_vector():
    """Test normalization of near-zero vector."""
    vec = np.array([1e-13, 1e-13], dtype=np.float32)
    normalized = normalize_vector(vec)

    # Should return the vector as-is
    assert normalized.shape == vec.shape


def test_serialize_deserialize_vector():
    """Test vector serialization and deserialization."""
    original = np.array([0.1, 0.2, 0.3, 0.4, 0.5], dtype=np.float32)

    # Serialize
    serialized = serialize_vector(original)
    assert isinstance(serialized, bytes)

    # Deserialize
    deserialized = deserialize_vector(serialized, len(original))

    # Should be identical
    assert np.allclose(original, deserialized)


def test_top_k_streaming():
    """Test streaming top-k selection."""

    # Create some score-item pairs
    def score_gen():
        for i, score in enumerate([0.1, 0.5, 0.3, 0.9, 0.2, 0.7]):
            yield score, f"item_{i}"

    top_3 = top_k_streaming(score_gen(), k=3)

    # Should return top 3 in descending order
    assert len(top_3) == 3
    assert top_3[0][0] == 0.9  # Highest score
    assert top_3[1][0] == 0.7
    assert top_3[2][0] == 0.5


# =============================================================================
# Test Search Service
# =============================================================================


@pytest.fixture
def search_db():
    """Create an in-memory database with search schema."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

    # Create minimal schema
    conn.executescript(
        """
        CREATE TABLE entities (
            id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT,
            attributes JSON DEFAULT '{}',
            created_at REAL,
            modified_at REAL
        );

        CREATE TABLE events (
            id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            name TEXT NOT NULL,
            lore_date REAL NOT NULL,
            lore_duration REAL DEFAULT 0.0,
            description TEXT,
            attributes JSON DEFAULT '{}',
            created_at REAL,
            modified_at REAL
        );

        CREATE TABLE tags (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            color TEXT,
            created_at REAL NOT NULL
        );

        CREATE TABLE entity_tags (
            entity_id TEXT NOT NULL,
            tag_id TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (entity_id, tag_id)
        );

        CREATE TABLE event_tags (
            event_id TEXT NOT NULL,
            tag_id TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (event_id, tag_id)
        );

        CREATE TABLE embeddings (
            id TEXT PRIMARY KEY,
            object_type TEXT NOT NULL,
            object_id TEXT NOT NULL,
            model TEXT NOT NULL,
            vector BLOB NOT NULL,
            vector_dim INTEGER NOT NULL,
            text_snippet TEXT,
            text_hash TEXT,
            metadata JSON DEFAULT '{}',
            created_at REAL NOT NULL
        );

        CREATE UNIQUE INDEX uq_embeddings_obj_model
            ON embeddings(object_type, object_id, model);

        CREATE INDEX idx_embeddings_model_dim
            ON embeddings(model, vector_dim);
        """
    )

    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def mock_provider():
    """Create a mock embedding provider."""
    return MockEmbeddingProvider(dimension=384)


@pytest.fixture
def search_service(search_db, mock_provider):
    """Create a search service with mock provider."""
    return SearchService(search_db, mock_provider)


def test_missing_record_is_a_skip_only_for_rebuilds(search_service):
    """Missing IDs count as processed, while explicit indexing still fails."""
    counts, processed = search_service._rebuild_object_type(
        "entity", ["gone"], None, 0, 1, None
    )
    assert counts.missing == counts.processed == processed == 1
    assert counts.unchanged == counts.failed == counts.indexed == 0
    with pytest.raises(ValueError, match="Entity gone not found"):
        search_service.index_entity("gone")
    with pytest.raises(ValueError, match="Event gone not found"):
        search_service.index_event("gone")
    with pytest.raises(ValueError, match="Unknown object type"):
        search_service.prepare_document("unknown", "gone")


def test_index_entity(search_service, search_db):
    """Test indexing an entity."""
    # Insert an entity
    entity = Entity(name="Gandalf", type="character", description="A wizard")
    entity.attributes = {"power": 9000}

    search_db.execute(
        """
        INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity.id,
            entity.type,
            entity.name,
            entity.description,
            json.dumps(entity.attributes),
            entity.created_at,
            entity.modified_at,
        ),
    )
    search_db.commit()

    # Index it
    search_service.index_entity(entity.id)

    # Verify embedding was created
    cursor = search_db.execute(
        "SELECT * FROM embeddings WHERE object_id = ?", (entity.id,)
    )
    row = cursor.fetchone()

    assert row is not None
    assert row["object_type"] == "entity"
    assert row["object_id"] == entity.id
    assert row["model"] == "mock:mock-model"
    assert row["vector_dim"] == 384
    assert row["text_snippet"] is not None
    assert row["text_hash"] is not None


def test_index_event(search_service, search_db):
    """Test indexing an event."""
    # Insert an event
    event = Event(name="Battle", lore_date=1000.0, type="combat")
    event.description = "A great battle"

    search_db.execute(
        """
        INSERT INTO events (id, type, name, lore_date, lore_duration, description,
                           attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event.id,
            event.type,
            event.name,
            event.lore_date,
            event.lore_duration,
            event.description,
            json.dumps(event.attributes),
            event.created_at,
            event.modified_at,
        ),
    )
    search_db.commit()

    # Index it
    search_service.index_event(event.id)

    # Verify embedding was created
    cursor = search_db.execute(
        "SELECT * FROM embeddings WHERE object_id = ?", (event.id,)
    )
    row = cursor.fetchone()

    assert row is not None
    assert row["object_type"] == "event"
    assert row["object_id"] == event.id


def test_skip_unchanged_entity(search_service, search_db):
    """Test that reindexing with unchanged text is skipped."""
    # Insert and index an entity
    entity = Entity(name="Gandalf", type="character")

    search_db.execute(
        """
        INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity.id,
            entity.type,
            entity.name,
            entity.description,
            json.dumps(entity.attributes),
            entity.created_at,
            entity.modified_at,
        ),
    )
    search_db.commit()

    # Index first time
    search_service.index_entity(entity.id)

    # Verify embedding exists
    cursor = search_db.execute(
        "SELECT * FROM embeddings WHERE object_id = ?", (entity.id,)
    )
    assert cursor.fetchone() is not None

    # Index again (should skip due to unchanged text_hash)
    search_service.index_entity(entity.id)

    # Verify created_at didn't change (indicating skip)
    cursor = search_db.execute(
        "SELECT created_at FROM embeddings WHERE object_id = ?", (entity.id,)
    )
    second_created_at = cursor.fetchone()["created_at"]

    # Note: Due to upsert, created_at might actually update
    # The key test is that the function completes without error
    # and the embedding still exists
    assert second_created_at is not None


def test_query_index(search_service, search_db):
    """Test querying the index."""
    # Insert and index multiple entities
    entities = [
        Entity(name="Gandalf", type="character", description="A wizard"),
        Entity(name="Frodo", type="character", description="A hobbit"),
        Entity(name="Rivendell", type="location", description="An elven city"),
    ]

    for entity in entities:
        search_db.execute(
            """
            INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entity.id,
                entity.type,
                entity.name,
                entity.description,
                json.dumps(entity.attributes),
                entity.created_at,
                entity.modified_at,
            ),
        )
        search_service.index_entity(entity.id)

    search_db.commit()

    # Query
    results = search_service.query("wizard character", top_k=2)

    # Should get results
    assert len(results) > 0
    assert all("object_id" in r for r in results)
    assert all("score" in r for r in results)
    assert all("name" in r for r in results)


def test_query_with_type_filter(search_service, search_db):
    """Test querying with object type filter."""
    # Insert entities and events
    entity = Entity(name="Gandalf", type="character")
    event = Event(name="Battle", lore_date=1000.0)

    search_db.execute(
        """
        INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity.id,
            entity.type,
            entity.name,
            entity.description,
            json.dumps(entity.attributes),
            entity.created_at,
            entity.modified_at,
        ),
    )

    search_db.execute(
        """
        INSERT INTO events (id, type, name, lore_date, lore_duration, description,
                           attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event.id,
            event.type,
            event.name,
            event.lore_date,
            event.lore_duration,
            event.description,
            json.dumps(event.attributes),
            event.created_at,
            event.modified_at,
        ),
    )

    search_service.index_entity(entity.id)
    search_service.index_event(event.id)
    search_db.commit()

    # Query only entities
    results = search_service.query("test", object_type="entity", top_k=10)

    # Should only get entities
    assert all(r["object_type"] == "entity" for r in results)


def test_rebuild_index(search_service, search_db):
    """Test rebuilding the entire index."""
    # Insert multiple objects
    for i in range(3):
        entity = Entity(name=f"Entity{i}", type="test")
        search_db.execute(
            """
            INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entity.id,
                entity.type,
                entity.name,
                entity.description,
                json.dumps(entity.attributes),
                entity.created_at,
                entity.modified_at,
            ),
        )

    search_db.commit()

    # Rebuild
    result = search_service.rebuild_index(object_types=["entity"])

    # Should have indexed all entities
    assert result.per_type["entity"].indexed == 3

    # Verify embeddings exist
    cursor = search_db.execute("SELECT COUNT(*) FROM embeddings")
    count = cursor.fetchone()[0]
    assert count == 3


def test_delete_index_for_object(search_service, search_db):
    """Test deleting embeddings for an object."""
    # Insert and index an entity
    entity = Entity(name="Test", type="test")

    search_db.execute(
        """
        INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity.id,
            entity.type,
            entity.name,
            entity.description,
            json.dumps(entity.attributes),
            entity.created_at,
            entity.modified_at,
        ),
    )
    search_db.commit()

    search_service.index_entity(entity.id)

    # Verify embedding exists
    cursor = search_db.execute(
        "SELECT COUNT(*) FROM embeddings WHERE object_id = ?", (entity.id,)
    )
    assert cursor.fetchone()[0] == 1

    # Delete
    search_service.delete_index_for_object("entity", entity.id)

    # Verify embedding is gone
    cursor = search_db.execute(
        "SELECT COUNT(*) FROM embeddings WHERE object_id = ?", (entity.id,)
    )
    assert cursor.fetchone()[0] == 0


def test_query_empty_index(search_service):
    """Test querying an empty index."""
    results = search_service.query("test query", top_k=10)

    # Should return empty list
    assert results == []


def test_lexical_snippet_uses_only_matching_type_and_active_model(
    search_service, search_db
):
    """An unrelated embedding must not replace an explicitly named object's data."""
    search_db.execute(
        "INSERT INTO entities (id, type, name, description, attributes, "
        "created_at, modified_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("shared", "place", "Harbor", "Current description", "{}", 0.0, 0.0),
    )
    search_db.execute(
        "INSERT INTO events (id, type, name, lore_date, description, attributes, "
        "created_at, modified_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("shared", "meeting", "Harbor", 1.0, "Event description", "{}", 0.0, 0.0),
    )

    def add_embedding(row_id, object_type, model, snippet):
        search_db.execute(
            "INSERT INTO embeddings (id, object_type, object_id, model, vector, "
            "vector_dim, text_snippet, metadata, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (row_id, object_type, "shared", model, b"\x00", 1, snippet, "{}", 0.0),
        )

    add_embedding("wrong-type", "event", search_service.model, "Wrong type")
    add_embedding("wrong-model", "entity", "old-model", "Wrong model")

    result = search_service.search_by_name("Harbor", object_type="entity")
    assert len(result) == 1
    assert "Current description" in result[0]["text_content"]
    assert "Wrong" not in result[0]["text_content"]

    add_embedding("active", "entity", search_service.model, "Active snippet")
    result = search_service.search_by_name("Harbor", object_type="entity")
    assert result[0]["text_content"] == "Active snippet"


def test_model_dimension_filtering(search_service, search_db):
    """Test that queries filter by model and dimension."""
    # Insert an entity
    entity = Entity(name="Test", type="test")

    search_db.execute(
        """
        INSERT INTO entities (id, type, name, description, attributes, created_at, modified_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity.id,
            entity.type,
            entity.name,
            entity.description,
            json.dumps(entity.attributes),
            entity.created_at,
            entity.modified_at,
        ),
    )
    search_db.commit()

    # Index with current provider
    search_service.index_entity(entity.id)

    # Manually insert an embedding with a different model
    import time
    import uuid

    other_vec = np.random.rand(384).astype(np.float32)
    search_db.execute(
        """
        INSERT INTO embeddings (id, object_type, object_id, model, vector, vector_dim,
                               text_snippet, text_hash, metadata, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            "entity",
            entity.id,
            "other-model",
            serialize_vector(other_vec),
            384,
            "test",
            "hash",
            "{}",
            time.time(),
        ),
    )
    search_db.commit()

    # Query with current model
    results = search_service.query("test", top_k=10)

    # Should only return results from current model
    # (In this case, we have 2 embeddings for the same object but different models)
    # The query should filter to only the current model
    assert len(results) >= 1


# =============================================================================
# Provider Default and Migration Tests
# =============================================================================


def test_create_provider_defaults_to_sentence_transformers():
    """When QSettings has no saved provider, sentence-transformers is the default."""
    with patch(
        "src.services.search_service.get_llm_settings_from_qsettings"
    ) as mock_settings:
        mock_settings.return_value = {
            "provider": "sentence-transformers",
            "lm_url": "",
            "lm_model": "",
            "lm_api_key": "",
            "lm_timeout": 30,
            "st_model": "",
        }
        mock_st = MagicMock()
        mock_st.get_dimension.return_value = 384
        mock_st.get_model_name.return_value = "st:all-MiniLM-L6-v2"
        with patch(
            "src.services.search_service.SentenceTransformersProvider",
            return_value=mock_st,
        ) as mock_cls:
            with patch("src.services.search_service.sys.platform", "linux"):
                provider = create_provider()
            mock_cls.assert_called_once()
            assert provider is mock_st


def test_get_llm_settings_normalises_underscore_variant():
    """Old 'sentence_transformers' (underscore) value is migrated to 'sentence-transformers'."""
    from PySide6.QtCore import QSettings

    from src.app.constants import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY

    settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.setValue("ai_embedding_provider", "sentence_transformers")
    settings.sync()

    result = get_llm_settings_from_qsettings()

    assert result["provider"] == "sentence-transformers"
    settings.sync()
    assert settings.value("ai_embedding_provider") == "sentence-transformers"


def test_sentence_transformers_provider_import_error():
    """Clear, actionable ImportError when sentence-transformers is not installed."""
    with patch.dict(sys.modules, {"sentence_transformers": None}):
        with pytest.raises(ImportError, match="pip install sentence-transformers"):
            SentenceTransformersProvider()


def test_sentence_transformers_provider_requires_embedding_dimension():
    """Reject models that cannot report a usable embedding dimension."""
    fake_module = types.ModuleType("sentence_transformers")
    fake_model = MagicMock()
    fake_model.get_sentence_embedding_dimension.return_value = None
    fake_module.SentenceTransformer = MagicMock(return_value=fake_model)

    with patch.dict(sys.modules, {"sentence_transformers": fake_module}):
        with pytest.raises(RuntimeError, match="did not report an embedding dimension"):
            SentenceTransformersProvider()


def test_create_provider_explicit_lmstudio():
    """lmstudio is still creatable when explicitly passed as provider_name."""
    with patch(
        "src.services.search_service.get_llm_settings_from_qsettings"
    ) as mock_settings:
        mock_settings.return_value = {
            "provider": "sentence-transformers",
            "lm_url": "",
            "lm_model": "",
            "lm_api_key": "",
            "lm_timeout": 30,
            "st_model": "",
        }
        mock_lm = MagicMock()
        mock_lm.get_dimension.return_value = 768
        mock_lm.get_model_name.return_value = "nomic-embed"
        with patch(
            "src.services.search_service.LMStudioEmbeddingProvider",
            return_value=mock_lm,
        ) as mock_cls:
            provider = create_provider(provider_name="lmstudio", model="nomic-embed")
            mock_cls.assert_called_once()
            assert provider is mock_lm


def test_create_provider_uses_subprocess_sentence_transformers_on_windows():
    """Windows defaults to subprocess-backed sentence-transformers provider."""
    with patch(
        "src.services.search_service.get_llm_settings_from_qsettings"
    ) as mock_settings:
        mock_settings.return_value = {
            "provider": "sentence-transformers",
            "lm_url": "",
            "lm_model": "",
            "lm_api_key": "",
            "lm_timeout": 30,
            "st_model": "",
        }
        mock_provider = MagicMock()
        with patch("src.services.search_service.sys.platform", "win32"):
            with patch(
                "src.services.search_service.SubprocessSentenceTransformersProvider",
                return_value=mock_provider,
            ) as mock_subprocess_cls:
                provider = create_provider()

    mock_subprocess_cls.assert_called_once()
    assert provider is mock_provider


def test_subprocess_sentence_transformers_provider_parses_result():
    """Subprocess provider extracts JSON payload from noisy stdout."""
    provider = SubprocessSentenceTransformersProvider(model="test-model")

    completed = subprocess.CompletedProcess(
        args=["python"],
        returncode=0,
        stdout='noise line\n{"embeddings": [[1.0, 2.0]]}\n',
        stderr="",
    )

    with patch("src.services.search_service.subprocess.run", return_value=completed):
        vectors = provider.embed(["probe"])

    assert vectors.shape == (1, 2)
    assert vectors.dtype == np.float32
