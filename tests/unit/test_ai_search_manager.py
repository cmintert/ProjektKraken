import time
from unittest.mock import ANY, MagicMock, Mock, call, patch

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox

from src.app.ai_search_manager import AISearchManager
from src.app.constants import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.core.ai_generation import (
    AI_GENERATION_PREFERENCES_VERSION,
    AIGenerationPreferences,
)
from src.core.command import CommandResult
from src.services.local_settings import read_ai_preferences
from src.services.settings_snapshot import SettingsSnapshotWorker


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
def test_back_to_back_searches_release_each_worker_once(mock_rag_cls, manager, qapp):
    """Repeated searches must not abort the interpreter during worker cleanup."""
    mock_rag_cls.return_value.search.return_value = []

    for _ in range(500):
        manager.perform_semantic_search("query", "entity", 1)
        # Poll without sleeping: qtbot.waitUntil is too slow to hit the race.
        deadline = time.monotonic() + 5
        while manager._search_thread is not None:
            assert time.monotonic() < deadline, "search did not finish"
            qapp.processEvents()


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


@pytest.mark.parametrize("failure", ["missing", "stopped", "exception"])
def test_dispatch_failure_releases_rebuild(manager, mock_window, failure):
    from src.app.settings_composition import _operation

    if failure == "missing":
        mock_window.worker = None
    elif failure == "stopped":
        mock_window.worker.thread.return_value.isRunning.return_value = False
    else:
        mock_window.worker_manager.rebuild_index_requested.emit.side_effect = (
            RuntimeError()
        )
    mock_window.ai_search_manager = manager
    coordinator = Mock(rebuild_request={"request_id": "id"})
    coordinator.begin_rebuild.return_value = coordinator.rebuild_request
    _operation(mock_window, coordinator, "all")
    assert coordinator.rebuild_request is None
    mock_window.ai_settings_dialog.set_rebuild_in_progress.assert_called_with(False)


def test_rebuild_search_index_dispatches_to_worker(manager, mock_window):
    """Index rebuilds use the queued worker path instead of the GUI thread."""
    manager.rebuild_search_index("all")

    mock_window.ai_search_panel.set_status.assert_called_with("Rebuilding all index...")
    mock_window.status_bar.showMessage.assert_not_called()
    mock_window.worker_manager.rebuild_index_requested.emit.assert_called_once_with(
        "all", [], {}
    )


def test_loading_v1_preferences_persists_current_template_migration(
    manager, mock_window, db_service
):
    """The snapshot worker upgrades legacy settings before publishing them."""
    db_service.set_ai_generation_preferences(
        {
            "version": 1,
            "selected_template_id": "description_default",
            "entity_prompt_draft": "Keep this draft",
        }
    )
    endpoint = SettingsSnapshotWorker(lambda: db_service)
    endpoint.loaded.connect(
        lambda snapshot: manager.on_ai_preferences_loaded(
            snapshot["values"]["world.ai"], snapshot["writable"]
        )
    )
    endpoint.load({"token": "test", "database": db_service.db_path})
    saved = db_service.get_ai_generation_preferences()
    assert saved["version"] == AI_GENERATION_PREFERENCES_VERSION
    assert saved["selected_entity_template_id"] == "create_complete_description"
    assert saved["entity_prompt_draft"] == "Keep this draft"
    restored = mock_window.entity_editor.llm_generator.apply_world_preferences
    assert restored.call_args.args[0].entity_prompt_draft == "Keep this draft"


def test_ai_preference_flush_preserves_edits_made_while_saving(
    manager, mock_window, qtbot
):
    manager.submit_ai_preferences = Mock(side_effect=["first", "second"])
    committed = AIGenerationPreferences(entity_prompt_draft="original").to_dict()
    manager.on_ai_preferences_loaded(committed, True)
    manager.on_ai_preferences_edited({"entity_prompt_draft": "first edit"})
    after_close = Mock()
    assert not manager.flush_world_preferences(after_close)

    manager.on_ai_preferences_edited({"entity_prompt_draft": "newer edit"})
    manager.on_ai_preferences_loaded(committed, True)
    restored = mock_window.entity_editor.llm_generator.apply_world_preferences
    assert restored.call_args.args[0].entity_prompt_draft == "newer edit"

    manager.on_ai_preference_command_finished(
        CommandResult(success=True, data={"command_id": "first"})
    )
    values, expected = manager.submit_ai_preferences.call_args.args
    assert expected["entity_prompt_draft"] == "first edit"
    assert values["entity_prompt_draft"] == "newer edit"
    after_close.assert_not_called()

    manager.on_ai_preference_command_finished(
        CommandResult(success=True, data={"command_id": "second"})
    )
    qtbot.waitUntil(lambda: after_close.call_count == 1)


def test_read_only_ai_preferences_do_not_submit_edits(manager, qtbot):
    manager.submit_ai_preferences = Mock()
    manager.on_ai_preferences_loaded(AIGenerationPreferences().to_dict(), False)
    manager.on_ai_preferences_edited({"operation": "revise"})
    with patch.object(
        QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel
    ) as decision:
        assert not manager.flush_world_preferences(Mock())
        qtbot.waitUntil(lambda: decision.call_count == 1)
    manager.submit_ai_preferences.assert_not_called()


def test_close_can_wait_for_first_ai_snapshot(manager, qtbot):
    manager.submit_ai_preferences = Mock(return_value="save")
    after_close = Mock()
    manager.reset_world_preferences()
    manager.on_ai_preferences_edited({"include_undated": True})

    assert not manager.flush_world_preferences(after_close)
    manager.submit_ai_preferences.assert_not_called()
    manager.on_ai_preferences_loaded(AIGenerationPreferences().to_dict(), True)
    manager.submit_ai_preferences.assert_called_once()
    manager.on_ai_preference_command_finished(
        CommandResult(success=True, data={"command_id": "save"})
    )
    qtbot.waitUntil(lambda: after_close.call_count == 1)


def test_failed_ai_snapshot_requires_discard_before_close(manager, qtbot):
    manager.submit_ai_preferences = Mock()
    after_close = Mock()
    manager.reset_world_preferences()
    manager.on_ai_preferences_edited({"include_undated": True})

    assert not manager.flush_world_preferences(after_close)
    with patch.object(
        QMessageBox,
        "warning",
        side_effect=[
            QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Discard,
        ],
    ) as decision:
        manager.on_ai_preferences_unavailable()
        qtbot.waitUntil(lambda: decision.call_count == 1)
        after_close.assert_not_called()
        assert manager._ai_edits == {"include_undated": True}
        assert not manager.flush_world_preferences(after_close)
        qtbot.waitUntil(lambda: after_close.call_count == 1)
    manager.submit_ai_preferences.assert_not_called()


def test_ai_preference_save_retries_once_after_fresh_snapshot(manager, qtbot):
    manager.submit_ai_preferences = Mock(side_effect=["first", "retry"])
    committed = AIGenerationPreferences().to_dict()
    manager.on_ai_preferences_loaded(committed, True)
    manager.on_ai_preferences_edited({"temperature_percent": 50})
    manager._save_current_world_preferences()
    manager.on_ai_preferences_edited({"entity_prompt_draft": "Keep this"})
    assert (
        read_ai_preferences(
            QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        ).temperature_percent
        == 70
    )
    manager.on_ai_preference_command_finished(
        CommandResult(success=False, data={"command_id": "first"})
    )
    manager.on_ai_preferences_loaded(committed | {"operation": "revise"}, True)
    proposal, baseline = manager.submit_ai_preferences.call_args.args
    assert proposal["entity_prompt_draft"] == "Keep this"
    assert baseline["operation"] == proposal["operation"] == "revise"
    assert manager.submit_ai_preferences.call_count == 2
    with patch.object(
        QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel
    ) as decision:
        manager.on_ai_preference_command_finished(
            CommandResult(success=False, data={"command_id": "retry"})
        )
        manager.on_ai_preferences_loaded(committed, True)
        qtbot.waitUntil(lambda: decision.call_count == 1)
    assert manager.submit_ai_preferences.call_count == 2
    assert manager._ai_edits["entity_prompt_draft"] == "Keep this"


def test_noop_ai_preference_edit_reconciles_both_panels(manager, mock_window):
    manager.submit_ai_preferences = Mock()
    snapshot = AIGenerationPreferences().to_dict()
    manager.on_ai_preferences_loaded(snapshot, True)
    entity = mock_window.entity_editor.llm_generator
    event = mock_window.event_editor.llm_generator
    entity.reset_mock()
    event.reset_mock()
    manager.on_ai_preferences_edited({"temperature_percent": 80})
    manager.on_ai_preferences_edited({"temperature_percent": 70})
    manager._save_current_world_preferences()
    manager.submit_ai_preferences.assert_not_called()
    for editor in (entity, event):
        assert (
            editor.apply_world_preferences.call_args.args[0].temperature_percent == 70
        )


def test_ai_preference_dispatch_resumes_after_suspended_commands(manager, qtbot):
    manager.submit_ai_preferences = Mock(side_effect=[None, "save"])
    snapshot = AIGenerationPreferences().to_dict()
    manager.on_ai_preferences_loaded(snapshot, True)
    manager.on_ai_preferences_edited({"include_undated": True})
    after_close = Mock()
    assert not manager.flush_world_preferences(after_close)
    assert manager._ai_write is None

    manager.on_ai_preferences_loaded(snapshot, True)
    assert manager.submit_ai_preferences.call_count == 2
    after_close.assert_not_called()
    manager.on_ai_preference_command_finished(
        CommandResult(success=True, data={"command_id": "save"})
    )
    qtbot.waitUntil(lambda: after_close.call_count == 1)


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
        call.queue(mock_window.worker, "refresh_ai_settings", ANY),
        call.entity_editor.llm_generator.refresh_settings(),
        call.event_editor.llm_generator.refresh_settings(),
    ]
