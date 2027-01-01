"""World Manager tests for portable folders and external database approval."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QMessageBox

from src.app.ai_search_manager import AISearchManager
from src.app.worker_manager import WorkerManager
from src.core.ai_generation import (
    AIGenerationPreferences,
    TaskIntent,
    TaskTemplate,
    TaskTemplateSource,
)
from src.core.world import EXTERNAL_DATABASE_STORAGE, World, WorldManager
from src.gui.dialogs.database_manager_dialog import DatabaseManagerDialog
from src.gui.widgets.llm_generation_widget import LLMGenerationWidget
from src.services.db_service import DatabaseService
from src.services.settings_snapshot import SettingsSnapshotWorker
from src.services.world_storage_settings import WorldStorageSettings


def _select_world(dialog, world_path: Path) -> None:
    for row in range(dialog.db_list.count()):
        item = dialog.db_list.item(row)
        if Path(item.data(Qt.ItemDataRole.UserRole)) == world_path.resolve():
            dialog.db_list.setCurrentItem(item)
            return
    raise AssertionError(f"World row not found for {world_path}")


def test_select_and_restart_restores_each_worlds_ai_preferences(qtbot, tmp_path):
    root = tmp_path / "worlds"
    first = World.create(root, "A")
    second = World.create(root, "B")
    template = TaskTemplate(
        template_id="world-task",
        name="World task",
        description="Preserve established facts",
        content="Keep {name}",
        intent=TaskIntent.UPDATE,
        source=TaskTemplateSource.WORLD,
    )
    a = AIGenerationPreferences(
        budget_mode="manual",
        operation="revise",
        include_undated=True,
        selected_entity_template_id=template.template_id,
        entity_prompt_draft=template.content,
        event_prompt_draft="First event draft",
        custom_task_templates=(template,),
    )
    b = AIGenerationPreferences(operation="condense", event_prompt_draft="Second draft")
    for world, preferences in [(first, a), (second, b)]:
        db = DatabaseService(str(world.db_path))
        db.connect()
        try:
            db.set_ai_generation_preferences(preferences.to_dict())
        finally:
            db.close()

    storage = WorldStorageSettings(QSettings())
    with (
        patch(
            "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
            return_value=root,
        ),
        patch.object(QMessageBox, "information"),
    ):
        for world, preferences in [(first, a), (second, b), (first, a)]:
            dialog = DatabaseManagerDialog()
            qtbot.addWidget(dialog)
            _select_world(dialog, world.path)
            dialog.btn_select.click()
            assert dialog.requested_world.path == world.path
            storage.set_active_world_path(world.path)
            _assert_ai_preferences_after_restart(qtbot, root, storage, preferences)


def _assert_ai_preferences_after_restart(qtbot, root, storage, preferences):
    """Recreate the panels and load the selected database as startup would."""
    window = SimpleNamespace()
    startup = WorkerManager(window)
    world = startup._load_active_world(WorldManager(root), storage, None)
    assert world is not None
    edits = []
    for object_type in ("entity", "event"):
        context = SimpleNamespace(
            get_generation_context=lambda kind=object_type: {"object_type": kind}
        )
        panel = LLMGenerationWidget(context_provider=context)
        qtbot.addWidget(panel)
        panel.preferences_changed.connect(edits.append)
        setattr(window, f"{object_type}_editor", SimpleNamespace(llm_generator=panel))
    manager = AISearchManager(window)

    db = DatabaseService(str(world.db_path))
    db.connect()
    try:
        worker = SettingsSnapshotWorker(lambda: db)
        worker.loaded.connect(
            lambda record: manager.on_ai_preferences_loaded(
                record["values"]["world.ai"], record["writable"]
            )
        )
        worker.load({"database": db.db_path, "token": "restart"})
        for panel, draft in (
            (window.entity_editor.llm_generator, preferences.entity_prompt_draft),
            (window.event_editor.llm_generator, preferences.event_prompt_draft),
        ):
            assert panel.auto_budget_cb.isChecked() == (
                preferences.budget_mode == "auto"
            )
            assert panel.operation_combo.currentData() == preferences.operation
            assert panel.undated_cb.isChecked() == preferences.include_undated
            assert panel.custom_prompt_edit.toPlainText() == draft
        assert window.entity_editor.llm_generator.template_combo.currentData() == (
            preferences.selected_entity_template_id or None
        )
        assert edits == []
        assert db.get_ai_generation_preferences() == preferences.to_dict()
    finally:
        db.close()
        manager.shutdown()


def test_world_manager_actions_have_explanatory_tooltips(qtbot, tmp_path):
    """Every crowded World Manager action explains its effect on hover."""
    with patch(
        "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
        return_value=tmp_path,
    ):
        dialog = DatabaseManagerDialog()
        qtbot.addWidget(dialog)

    assert (
        dialog.btn_create.toolTip()
        == "Create a new world in the default worlds folder."
    )
    assert dialog.btn_add_folder.toolTip() == (
        "Register an existing complete world folder without moving it."
    )
    assert dialog.btn_open_folder.toolTip() == (
        "Open the selected world's folder, or the default worlds folder."
    )
    assert dialog.btn_link_external.toolTip() == (
        "Use a selected external .kraken database for the selected world."
    )
    assert dialog.btn_revoke_external.toolTip() == (
        "Remove approval for the selected world's external database."
    )
    assert dialog.btn_delete.toolTip() == (
        "Permanently delete the selected inactive world and its assets."
    )
    assert dialog.btn_select.toolTip() == (
        "Make the selected world active, then restart to open it."
    )
    assert dialog.btn_close.toolTip() == "Close World Manager without changing worlds."


def test_add_complete_world_folder_from_registered_location(qtbot, tmp_path):
    """A registered world displays its location even when another shares its name."""
    default_root = tmp_path / "default"
    default_world = World.create(default_root, "Shared World")
    shared_world = World.create(tmp_path / "shared", "Shared World")

    with (
        patch(
            "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
            return_value=default_root,
        ),
        patch(
            "src.gui.dialogs.database_manager_dialog.QFileDialog.getExistingDirectory",
            return_value=str(shared_world.path),
        ),
    ):
        dialog = DatabaseManagerDialog()
        qtbot.addWidget(dialog)
        dialog._add_world_folder()

    assert (
        shared_world.path.resolve() in dialog.storage_settings.registered_world_paths()
    )
    assert dialog.db_list.count() == 2
    for world in (default_world, shared_world):
        _select_world(dialog, world.path)
        item = dialog.db_list.currentItem()
        assert item.text() == "Shared World"
        assert item.data(Qt.ItemDataRole.AccessibleDescriptionRole) == str(
            world.path.resolve()
        )
        assert str(world.db_path.resolve()) in item.toolTip()


def test_select_external_world_requires_and_remembers_approval(qtbot, tmp_path):
    """Selecting an external world shows approval before persisting trust."""
    default_root = tmp_path / "default"
    external_database = tmp_path / "database" / "linked.kraken"
    external_database.parent.mkdir()
    external_database.touch()
    world = World.create(default_root, "External World")
    world.manifest.storage_mode = EXTERNAL_DATABASE_STORAGE
    world.manifest.db_filename = str(external_database.resolve())
    world.save_manifest()

    with patch(
        "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
        return_value=default_root,
    ):
        dialog = DatabaseManagerDialog()
        qtbot.addWidget(dialog)
        _select_world(dialog, world.path)
        with (
            patch.object(
                QMessageBox,
                "question",
                return_value=QMessageBox.StandardButton.Yes,
            ) as question,
            patch.object(QMessageBox, "information"),
        ):
            dialog._select_world()

    question.assert_called_once()
    inspected = World.inspect(world.path)
    assert inspected is not None
    assert dialog.storage_settings.is_external_path_approved(inspected)
    assert dialog.requested_world.path == world.path
    assert dialog.storage_settings.active_world_path() is None


def test_link_and_revoke_external_database(qtbot, tmp_path):
    """Advanced linking writes explicit mode and revocation removes local trust."""
    default_root = tmp_path / "default"
    world = World.create(default_root, "Link World")
    external_database = tmp_path / "external.kraken"
    external_database.touch()

    with patch(
        "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
        return_value=default_root,
    ):
        dialog = DatabaseManagerDialog()
        qtbot.addWidget(dialog)
        _select_world(dialog, world.path)
        with (
            patch(
                "src.gui.dialogs.database_manager_dialog.QFileDialog.getOpenFileName",
                return_value=(str(external_database), ""),
            ),
            patch.object(
                QMessageBox,
                "question",
                return_value=QMessageBox.StandardButton.Yes,
            ),
            patch.object(QMessageBox, "information"),
        ):
            dialog._link_external_database()

        linked = World.inspect(world.path)
        assert linked is not None
        assert linked.is_external_database
        assert linked.db_path == external_database.resolve()
        assert dialog.storage_settings.is_external_path_approved(linked)

        _select_world(dialog, world.path)
        item = dialog.db_list.currentItem()
        assert item.data(Qt.ItemDataRole.AccessibleDescriptionRole).splitlines() == [
            str(world.path.resolve()),
            f"Database: {external_database.resolve()}",
        ]
        with patch.object(QMessageBox, "information"):
            dialog._revoke_external_database()

    assert not dialog.storage_settings.is_external_path_approved(linked)


def test_select_world_does_not_change_settings_until_transition_accepts(
    qtbot, tmp_path, monkeypatch
):
    from src.services.world_storage_settings import WorldStorageSettings

    world = World.create(tmp_path, "Protected destination")
    with patch(
        "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
        return_value=tmp_path,
    ):
        dialog = DatabaseManagerDialog()
        qtbot.addWidget(dialog)
    _select_world(dialog, world.path)
    requests = []
    dialog.edit_transition_handler = lambda reason, action: requests.append(action)
    monkeypatch.setattr(WorldStorageSettings, "active_world_path", lambda _: None)
    activated = []
    monkeypatch.setattr(
        WorldStorageSettings,
        "set_active_world_path",
        lambda _self, path: activated.append(path),
    )
    monkeypatch.setattr(
        "src.gui.dialogs.database_manager_dialog.QMessageBox.information",
        lambda *_: QMessageBox.StandardButton.Ok,
    )
    dialog._select_world()
    assert len(requests) == 1 and activated == []
    assert dialog.requested_world is None
    requests[0]()
    assert dialog.requested_world.path == world.path
    assert dialog.result() == DatabaseManagerDialog.DialogCode.Accepted
    # The coordinator saves the selection once the open world has closed.
    assert activated == []


@pytest.mark.parametrize("saved", ["open", "other", "none"])
def test_open_world_cannot_be_deleted(qtbot, tmp_path, monkeypatch, saved):
    """The saved selection may already name another world."""
    opened = World.create(tmp_path, "Open world")
    other = World.create(tmp_path, "Other world")
    with patch(
        "src.gui.dialogs.database_manager_dialog.ensure_worlds_directory",
        return_value=tmp_path,
    ):
        dialog = DatabaseManagerDialog(open_world_path=opened.path)
        qtbot.addWidget(dialog)
    target = {"open": opened.path, "other": other.path, "none": None}[saved]
    monkeypatch.setattr(dialog.storage_settings, "active_world_path", lambda: target)
    _select_world(dialog, opened.path)
    with (
        patch.object(QMessageBox, "warning") as warning,
        patch.object(QMessageBox, "question") as question,
    ):
        dialog._delete_world()
    warning.assert_called_once()
    question.assert_not_called()
    assert opened.path.is_dir()
