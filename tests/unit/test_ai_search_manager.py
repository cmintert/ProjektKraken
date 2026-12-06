from unittest.mock import MagicMock, call, patch

import pytest

from src.app.ai_search_manager import AISearchManager
from src.core.ai_generation import AI_GENERATION_PREFERENCES_VERSION


@pytest.fixture
def mock_window():
    window = MagicMock()
    # Ensure window has necessary attributes
    window.db_path = "dummy.db"
    return window


@pytest.fixture
def manager(mock_window):
    search_manager = AISearchManager(mock_window)
    yield search_manager
    search_manager.shutdown()


@patch("src.services.semantic_search_worker.RAGService")
def test_perform_semantic_search_uses_rag(mock_rag_cls, manager, mock_window, qtbot):
    """Test that perform_semantic_search uses RAGService when db_path is available."""
    # Setup
    mock_service = MagicMock()
    mock_rag_cls.return_value = mock_service
    # RAGService mock needs to allow instantiation

    expected_results = [{"id": 1, "name": "Test Entity", "score": 0.9}]
    mock_service.search.return_value = expected_results

    # Execute
    query = "Find test"
    manager.perform_semantic_search(query, "entity", 5)

    qtbot.waitUntil(
        lambda: mock_window.ai_search_panel.set_results.called,
        timeout=2000,
    )

    # Verify RAGService creation
    # Since we import RAGService inside the method, patching src.app.ai_search_manager.RAGService
    # might fail if it's not a module-level import.
    # However, 'from ... import RAGService' inside function creates a local name.
    # Patching 'src.services.rag_service.RAGService' (source) is safer.

    mock_rag_cls.assert_called_with("dummy.db")
    mock_service.search.assert_called_with(query=query, top_k=5, object_type="entity")

    # Verify results passed to panel
    mock_window.ai_search_panel.set_searching.assert_any_call(True)
    mock_window.ai_search_panel.set_results.assert_called_with(expected_results)
    mock_window.ai_search_panel.set_searching.assert_any_call(False)


def test_missing_db_path_reports_unavailable_world(manager, mock_window):
    """A search without an active world fails without touching a database."""
    # Simulate missing db_path on window
    if hasattr(mock_window, "db_path"):
        del mock_window.db_path

    manager.perform_semantic_search("Query", "event", 3)

    mock_window.ai_search_panel.set_status.assert_called_once_with(
        "Search failed: no active world database is available"
    )
    mock_window.ai_search_panel.set_searching.assert_not_called()


def test_rebuild_search_index_dispatches_to_worker(manager, mock_window):
    """Index rebuilds use the queued worker path instead of the GUI thread."""
    manager.rebuild_search_index("all")

    mock_window.ai_search_panel.set_status.assert_called_with("Rebuilding all index...")
    mock_window.status_bar.showMessage.assert_not_called()
    mock_window.worker_manager.rebuild_index_requested.emit.assert_called_once_with(
        "all", []
    )


def test_loading_v1_preferences_persists_current_template_migration(
    manager, mock_window
):
    """The app manager upgrades legacy selections through the worker path."""
    manager.on_ai_preferences_loaded(
        {
            "version": 1,
            "selected_template_id": "description_default",
            "entity_prompt_draft": "Keep this draft",
        }
    )

    saved = mock_window.worker_manager.save_ai_preferences_requested.emit.call_args[0][
        0
    ]
    assert saved["version"] == AI_GENERATION_PREFERENCES_VERSION
    assert saved["selected_entity_template_id"] == "create_complete_description"
    assert saved["entity_prompt_draft"] == "Keep this draft"


def test_old_cancellation_preserves_new_rebuild_controls(manager):
    form = MagicMock()
    with patch.object(manager, "_settings_form", return_value=form):
        manager.on_index_job_state({"session": "old", "job_id": "a", "state": "queued"})
        manager.on_index_job_state(
            {"session": "new", "job_id": "b", "state": "running"}
        )
        manager.on_index_job_state(
            {"session": "old", "job_id": "a", "state": "cancelled"}
        )
        form.set_rebuild_in_progress.assert_called_with(True)
        manager.on_index_job_state(
            {"session": "new", "job_id": "b", "state": "completed"}
        )
        form.set_rebuild_in_progress.assert_called_with(False)


def test_local_ai_refresh_queues_worker_then_updates_editors(manager, mock_window):
    mock_window.worker = object()
    mock_window.reset_mock()
    with patch("src.app.ai_search_manager.invoke_queued", mock_window.queue):
        manager.refresh_local_ai_settings()

    assert mock_window.mock_calls == [
        call.queue(mock_window.worker, "refresh_ai_settings"),
        call.entity_editor.llm_generator.set_task_templates(manager._task_templates),
        call.entity_editor.llm_generator.refresh_settings(),
        call.event_editor.llm_generator.set_task_templates(manager._task_templates),
        call.event_editor.llm_generator.refresh_settings(),
    ]
