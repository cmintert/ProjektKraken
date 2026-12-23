"""
Unit tests for MainWindow session persistence.
"""

from unittest.mock import MagicMock, patch

import PySide6.QtCore
import pytest

from src.app.constants import (
    SETTINGS_LAST_ITEM_ID_KEY,
    SETTINGS_LAST_ITEM_TYPE_KEY,
    WINDOW_SETTINGS_APP,
    WINDOW_SETTINGS_KEY,
)
from src.app.main import MainWindow
from src.core.entities import Entity
from src.core.events import Event


@pytest.fixture
def mock_settings():
    """Mock QSettings to prevent real persistence usage."""
    with (
        patch("src.app.main_window.QSettings") as MockSettings,
        patch(
            "src.app.coordinators.navigation_coordinator.QSettings",
            new_callable=MagicMock,
        ) as MockNavSettings,
    ):
        storage = {}

        def mock_init(*args):
            mock = MagicMock()

            def setValue(key, value):
                storage[key] = value

            def value(key, default=None, type=None):
                return storage.get(key, default)

            def remove(key):
                if key in storage:
                    del storage[key]

            mock.setValue.side_effect = setValue
            mock.value.side_effect = value
            mock.remove.side_effect = remove
            return mock

        MockSettings.side_effect = mock_init
        MockNavSettings.side_effect = mock_init

        # Also patch QtCore.QSettings for the test functions themselves
        with patch("PySide6.QtCore.QSettings", new=MockSettings):
            yield


@pytest.fixture
def main_window(qapp, qtbot, mock_settings, tmp_path):
    """Fixture to create a MainWindow instance."""
    # Build the real workspace; shutdown must own the same shell as startup.
    with (
        patch("src.app.worker_manager.DatabaseWorker"),
        patch("src.app.worker_manager.QThread.start"),
        patch("src.app.worker_manager.WorldManager") as worlds,
        patch("src.app.main_window.QTimer"),
    ):
        world = worlds.return_value.get_world.return_value
        world.name = "Persistence test"
        world.path = tmp_path
        world.db_path = str(tmp_path / "world.kraken")
        window = MainWindow()
        qtbot.addWidget(window)

        # Mock UI components accessed in tests
        window.workspace.show_panel = MagicMock()
        window.unified_list = MagicMock()
        window.event_editor = MagicMock()
        window.event_editor.has_unsaved_changes.return_value = False
        window.entity_editor = MagicMock()
        window.entity_editor.has_unsaved_changes.return_value = False

        yield window


def test_on_item_selected_saves_settings(main_window):
    """Test that selecting an item saves its ID and type to QSettings."""
    test_id = "test-uuid-123"
    test_type = "event"

    # Mock check_unsaved_changes to return True (proceed)
    main_window.check_unsaved_changes = MagicMock(return_value=True)

    # Clear settings first
    settings = PySide6.QtCore.QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.remove(SETTINGS_LAST_ITEM_ID_KEY)
    settings.remove(SETTINGS_LAST_ITEM_TYPE_KEY)

    # Trigger selection
    main_window.navigation_coordinator.set_global_selection(test_type, test_id)

    # Verify settings updated
    assert settings.value(SETTINGS_LAST_ITEM_ID_KEY) == test_id
    assert settings.value(SETTINGS_LAST_ITEM_TYPE_KEY) == test_type

    # Verify attributes updated
    assert main_window.navigation_coordinator.selected_id == test_id
    assert main_window.navigation_coordinator.selected_type == test_type


@pytest.mark.parametrize("kind", ["event", "entity"])
def test_startup_selection_preserves_workspace(main_window, kind):
    settings = PySide6.QtCore.QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.setValue(SETTINGS_LAST_ITEM_ID_KEY, "saved")
    settings.setValue(SETTINGS_LAST_ITEM_TYPE_KEY, kind)
    data = main_window.data_coordinator
    load = MagicMock()
    setattr(data, f"load_{kind}_details", load)
    main_window.startup_completed.emit(True)
    load.assert_not_called()
    if kind == "event":
        data.cached_events.append(Event(id="saved", name="Arrival", lore_date=1))
    else:
        data.cached_entities.append(Entity(id="saved", name="Harbor", type="Place"))
    main_window.startup_completed.emit(True)
    main_window.startup_completed.emit(True)
    load.assert_called_once_with("saved")
    main_window.workspace.show_panel.assert_not_called()


def test_restore_last_selection_event(main_window):
    """Test restoring an event selection."""
    test_id = "event-uuid-456"
    test_type = "event"

    # Setup settings
    settings = PySide6.QtCore.QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.setValue(SETTINGS_LAST_ITEM_ID_KEY, test_id)
    settings.setValue(SETTINGS_LAST_ITEM_TYPE_KEY, test_type)

    # Mock data_coordinator.load_event_details to track calls
    main_window.data_coordinator = MagicMock()

    # Trigger restore
    main_window.navigation_coordinator.restore_last_selection()

    # Verify actions
    main_window.data_coordinator.load_event_details.assert_called_with(test_id)
    main_window.workspace.show_panel.assert_called_once_with("event")
    main_window.unified_list.set_active_item.assert_called_with(test_type, test_id)
    main_window.data_coordinator.load_entity_details.assert_not_called()


def test_restore_last_selection_entity(main_window):
    """Test restoring an entity selection."""
    test_id = "entity-uuid-789"
    test_type = "entity"

    # Setup settings
    settings = PySide6.QtCore.QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.setValue(SETTINGS_LAST_ITEM_ID_KEY, test_id)
    settings.setValue(SETTINGS_LAST_ITEM_TYPE_KEY, test_type)

    # Mock data_coordinator.load_entity_details to track calls
    main_window.data_coordinator = MagicMock()

    # Trigger restore
    main_window.navigation_coordinator.restore_last_selection()

    # Verify actions
    main_window.data_coordinator.load_entity_details.assert_called_with(test_id)
    main_window.workspace.show_panel.assert_called_once_with("entity")
    main_window.unified_list.set_active_item.assert_called_with(test_type, test_id)
    main_window.data_coordinator.load_event_details.assert_not_called()


def test_restore_last_selection_none(main_window):
    """Test restore does nothing if no settings exist."""
    # Clear settings
    settings = PySide6.QtCore.QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.remove(SETTINGS_LAST_ITEM_ID_KEY)
    settings.remove(SETTINGS_LAST_ITEM_TYPE_KEY)

    # Mock data_coordinator to track calls
    main_window.data_coordinator = MagicMock()

    # Trigger restore
    main_window.navigation_coordinator.restore_last_selection()

    # Verify no actions
    main_window.data_coordinator.load_event_details.assert_not_called()
    main_window.data_coordinator.load_entity_details.assert_not_called()
    main_window.unified_list.select_item.assert_not_called()
    main_window.unified_list.select_item.assert_not_called()
