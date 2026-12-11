"""Tests for demand-driven Longform hydration."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from shiboken6 import isValid

from src.app.longform_manager import LongformManager
from src.gui.widgets.longform.editor import LongformEditorWidget


def _window(active_panel: str = "entity") -> QObject:
    window = QObject()
    window.workspace = MagicMock()
    window.worker = QObject(window)
    window.longform_editor = MagicMock()
    window.data_coordinator = MagicMock()
    window.workspace.panel_ids.return_value = ["entity", "longform"]
    window.workspace.panel_zone.return_value = "center"
    window.workspace.zone_visible.return_value = True
    window.workspace.active_panel.return_value = active_panel
    window.longform_filter_config = {}
    return window


def test_hidden_longform_invalidation_does_not_query(qapp) -> None:
    window = _window()
    manager = LongformManager(window)

    with patch("src.app.longform_manager.invoke_queued") as invoke:
        manager.mark_dirty()
        qapp.processEvents()

    invoke.assert_not_called()


def test_repeated_active_longform_invalidations_coalesce(qtbot) -> None:
    window = _window("longform")
    manager = LongformManager(window)

    with patch("src.app.longform_manager.invoke_queued") as invoke:
        manager.mark_dirty()
        manager.mark_dirty()
        qtbot.wait(120)

    invoke.assert_called_once()


def test_hidden_longform_result_renders_from_cache_on_activation(qapp) -> None:
    window = _window("longform")
    manager = LongformManager(window)
    with patch("src.app.longform_manager.invoke_queued"):
        manager.load_longform_sequence()
    window.workspace.active_panel.return_value = "entity"

    sequence = [{"id": "event-1"}]
    manager.on_longform_sequence_loaded(sequence)

    window.longform_editor.load_sequence.assert_not_called()
    assert window.data_coordinator.cached_longform_sequence == sequence

    window.workspace.active_panel.return_value = "longform"
    manager.on_panel_activated("longform")
    window.longform_editor.load_sequence.assert_called_once_with(sequence)


def test_shutdown_cancels_reload_and_ignores_late_results(qtbot) -> None:
    window = _window("longform")
    manager = LongformManager(window)
    manager.mark_dirty()
    manager.shutdown()
    window.workspace.reset_mock()

    with patch("src.app.longform_manager.invoke_queued") as invoke:
        manager.on_panel_activated("longform")
        manager.mark_dirty()
        manager.load_longform_sequence()
        manager.on_longform_sequence_loaded([{"id": "late-result"}])
        qtbot.wait(120)

    invoke.assert_not_called()
    window.workspace.panel_ids.assert_not_called()
    window.longform_editor.load_sequence.assert_not_called()
    assert not manager._reload_timer.isActive()


def test_window_destruction_deletes_pending_reload(qapp) -> None:
    window = _window("longform")
    manager = LongformManager(window)
    timer = manager._reload_timer
    manager.mark_dirty()

    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert not isValid(manager)
    assert not isValid(timer)


def test_filtered_outline_pauses_all_moves_until_current_snapshot(
    qtbot, isolated_theme_manager
) -> None:
    window = _window("longform")
    editor = LongformEditorWidget()
    qtbot.addWidget(editor)
    window.longform_editor = editor
    window.command_requested = MagicMock()
    manager = LongformManager(window)
    editor.move_up_requested.connect(manager.move_up_longform_entry)
    editor.move_down_requested.connect(manager.move_down_longform_entry)
    editor.promote_requested.connect(manager.promote_longform_entry)
    editor.demote_requested.connect(manager.demote_longform_entry)
    editor.item_moved.connect(manager.move_longform_entry)
    editor.resize(440, 300)
    editor.show()
    editor.activateWindow()
    qtbot.waitUntil(editor.isActiveWindow)
    sequence = [
        {
            "id": row_id,
            "table": "entities",
            "name": row_id,
            "content": "text",
            "meta": {"position": position, "parent_id": None},
            "heading_level": 1,
        }
        for position, row_id in enumerate(("A", "B", "C"), 1)
    ]
    manager.on_longform_sequence_loaded(sequence)
    editor.outline.setCurrentItem(editor.outline.topLevelItem(2))
    with patch("src.app.longform_manager.invoke_queued") as invoke:
        manager._apply_filter({"include": ["visible"]})
        manager.on_longform_sequence_loaded([sequence[0], sequence[2]])
        assert editor.outline.currentItem().text(0) == "C"
        editor.outline.setFocus()
        qtbot.waitUntil(editor.outline.hasFocus)
        for theme in ("dark_mode", "light_mode"):
            isolated_theme_manager.set_theme(theme, persist=False)
            editor._prepare_outline_actions()
            actions = {
                action.text(): action
                for action in editor.outline_actions_menu.actions()
            }
            for label in ("Move Up", "Move Down", "Promote", "Demote"):
                assert not actions[label].isEnabled()
                assert "Clear Filters" in actions[label].toolTip()
            assert actions["Remove from document"].isEnabled()
            assert editor.outline.hasFocus()
        qtbot.keyClick(
            editor.outline, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.ControlModifier
        )
        assert not editor.outline.dragEnabled()
        manager.move_up_longform_entry("entities", "C", {})
        manager.move_down_longform_entry("entities", "C", {})
        manager.promote_longform_entry("entities", "C", {})
        manager.demote_longform_entry("entities", "C", {})
        manager.move_longform_entry("entities", "C", {}, {})
        window.command_requested.emit.assert_not_called()

        manager._apply_filter({"exclude": ["another tag"]})
        manager.clear_longform_filter()
        manager.on_longform_sequence_loaded([sequence[0], sequence[2]])
        assert not editor.outline.dragEnabled()
        manager._request_if_needed()
        manager.on_longform_sequence_loaded(sequence)
        assert invoke.call_count == 3
    assert editor.outline.dragEnabled()
    assert editor.outline.currentItem().text(0) == "C"
    editor._prepare_outline_actions()
    assert next(
        a for a in editor.outline_actions_menu.actions() if a.text() == "Move Up"
    ).isEnabled()
