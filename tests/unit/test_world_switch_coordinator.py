"""Select & Restart closes the open world before saving the new selection."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QObject, Signal

from src.app import relaunch
from src.app.coordinators.world_switch_coordinator import WorldSwitchCoordinator
from src.core.world import World
from src.services.world_storage_settings import WorldStorageSettings

pytestmark = pytest.mark.ci_fast


class _Editors(QObject):
    prompted_save_requested = Signal(str, str, object)
    editor_save_finished = Signal(str, str, int, bool)


class _Window(QObject):
    """Window state observed by the coordinator, with a scripted close."""

    shutdown_finished = Signal(dict)

    def __init__(self):
        super().__init__()
        self._shutdown_coordinator = SimpleNamespace(pending=False, complete=False)
        self.app_coordinator = SimpleNamespace(
            settings=SimpleNamespace(transition_pending=False),
            map_edits=SimpleNamespace(is_waiting=False),
        )
        self.ai_search_manager = SimpleNamespace(close_pending=False)
        self.event_editor = self._editor()
        self.entity_editor = self._editor()
        self.editor_coordinator = _Editors()
        self.status_bar = MagicMock()
        self.closes = 0
        self.on_close = lambda: None

    @staticmethod
    def _editor():
        editor = MagicMock(save_pending=False)
        editor.has_unsaved_changes.return_value = False
        return editor

    def close(self):
        self.closes += 1
        self.on_close()

    def save_from_prompt(self, item_type):
        editor = getattr(self, f"{item_type}_editor")
        editor.save_pending = True
        editor.has_unsaved_changes.return_value = True
        self.editor_coordinator.prompted_save_requested.emit(item_type, "id", 7)

    def finish_save(self, item_type, *, complete):
        editor = getattr(self, f"{item_type}_editor")
        editor.save_pending = False
        editor.has_unsaved_changes.return_value = not complete
        self.editor_coordinator.editor_save_finished.emit(item_type, "id", 7, complete)

    def start_shutdown(self):
        self._shutdown_coordinator.pending = True

    def finish(self, success=True):
        self._shutdown_coordinator.pending = False
        self._shutdown_coordinator.complete = True
        self.shutdown_finished.emit({"success": success, "error": ""})


@pytest.fixture
def window(qapp):
    qapp.setProperty(relaunch.RELAUNCH_PROPERTY, None)
    yield _Window()
    qapp.setProperty(relaunch.RELAUNCH_PROPERTY, None)


@pytest.fixture
def switch(window):
    coordinator = WorldSwitchCoordinator(window)
    coordinator._review.setInterval(5)
    return coordinator


@pytest.fixture
def world(tmp_path):
    return World.create(tmp_path, "Destination")


def _selected():
    return WorldStorageSettings().active_world_path()


def test_selection_is_saved_only_after_clean_shutdown(window, switch, world, qapp):
    before = _selected()
    window.on_close = window.start_shutdown
    switch.request(world)
    assert _selected() == before
    assert not relaunch.relaunch_requested(qapp)
    window.finish()
    assert _selected() == world.path.resolve()
    assert relaunch.relaunch_requested(qapp)


def test_cleanup_error_keeps_the_selection_and_does_not_restart(
    window, switch, world, qapp
):
    before = _selected()
    window.on_close = window.start_shutdown
    switch.request(world)
    window.finish(success=False)
    assert _selected() == before
    assert not relaunch.relaunch_requested(qapp)


def test_cancelled_prompt_drops_the_switch(window, switch, world, qapp, qtbot):
    before = _selected()
    switch.request(world)
    qtbot.waitUntil(lambda: window.status_bar.showMessage.called)
    assert "did not switch" in window.status_bar.showMessage.call_args.args[0]
    # Closing Kraken later is an ordinary close.
    window.finish()
    assert _selected() == before
    assert not relaunch.relaunch_requested(qapp)


@pytest.mark.parametrize("delay", [0, 1, 40])
@pytest.mark.parametrize("item_type", ["event", "entity"])
def test_saving_the_draft_continues_the_switch(
    window, switch, world, qtbot, delay, item_type
):
    """The save may finish before or after the coordinator first looks."""
    switch._review.setInterval(20)
    window.on_close = lambda: window.save_from_prompt(item_type)
    switch.request(world)
    window.on_close = window.start_shutdown
    if delay:
        qtbot.wait(delay)
    window.finish_save(item_type, complete=True)
    qtbot.waitUntil(lambda: window.closes == 2)
    window.status_bar.showMessage.assert_not_called()
    window.finish()
    assert _selected() == world.path.resolve()


def test_second_draft_is_saved_before_the_switch(window, switch, world, qtbot):
    window.on_close = lambda: window.save_from_prompt("event")
    switch.request(world)
    window.on_close = lambda: window.save_from_prompt("entity")
    window.finish_save("event", complete=True)
    qtbot.waitUntil(lambda: window.closes == 2)
    window.on_close = window.start_shutdown
    window.finish_save("entity", complete=True)
    qtbot.waitUntil(lambda: window.closes == 3)


@pytest.mark.parametrize("delay", [0, 40])
def test_failed_or_outdated_save_ends_the_switch(window, switch, world, qtbot, delay):
    window.on_close = lambda: window.save_from_prompt("entity")
    switch.request(world)
    if delay:
        qtbot.wait(delay)
    window.finish_save("entity", complete=False)
    qtbot.waitUntil(lambda: window.status_bar.showMessage.called)
    assert window.closes == 1


def test_cancel_wins_over_an_autosave_already_under_way(window, switch, world, qtbot):
    window.entity_editor.save_pending = True
    switch.request(world)
    qtbot.waitUntil(lambda: window.status_bar.showMessage.called)
    window.finish_save("entity", complete=True)
    qtbot.wait(30)
    assert window.closes == 1


def test_an_unrelated_save_does_not_continue_the_switch(window, switch, world, qtbot):
    window.on_close = lambda: window.save_from_prompt("entity")
    switch.request(world)
    window.editor_coordinator.editor_save_finished.emit("entity", "id", 1, True)
    window.editor_coordinator.editor_save_finished.emit("event", "id", 7, True)
    qtbot.wait(30)
    assert window.closes == 1
    window.status_bar.showMessage.assert_not_called()


def test_abandoned_save_without_a_result_ends_the_switch(window, switch, world, qtbot):
    window.on_close = lambda: window.save_from_prompt("entity")
    switch.request(world)
    window.entity_editor.save_pending = False
    qtbot.waitUntil(lambda: window.status_bar.showMessage.called)
    assert window.closes == 1


@pytest.mark.parametrize("dirty", [True, False])
def test_save_that_sent_nothing(window, switch, world, qtbot, dirty):
    def prompt():
        window.entity_editor.has_unsaved_changes.return_value = dirty
        window.editor_coordinator.prompted_save_requested.emit("entity", "id", None)
        window.on_close = window.start_shutdown

    window.on_close = prompt
    switch.request(world)
    if dirty:
        qtbot.waitUntil(lambda: window.status_bar.showMessage.called)
        assert window.closes == 1
    else:
        qtbot.waitUntil(lambda: window.closes == 2)


@pytest.mark.parametrize("item_type", ["event", "entity"])
@pytest.mark.parametrize("choice", ["Save", "Discard", "Cancel"])
def test_prompt_announces_only_a_chosen_save(qapp, monkeypatch, item_type, choice):
    from PySide6.QtWidgets import QMessageBox

    from src.app.coordinators.editor_coordinator import EditorCoordinator

    main = QObject()
    main.event_editor = MagicMock(current_event_id="id")
    main.entity_editor = MagicMock(current_entity_id="id")
    editor = getattr(main, f"{item_type}_editor")
    editor._pending_save_revision = None
    editor._on_save.side_effect = lambda: setattr(editor, "_pending_save_revision", 7)
    button = getattr(QMessageBox.StandardButton, choice)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: button)
    coordinator = EditorCoordinator(main)
    announced = []
    coordinator.prompted_save_requested.connect(lambda *args: announced.append(args))

    assert coordinator.check_unsaved_changes(editor) is (choice == "Discard")
    assert announced == ([(item_type, "id", 7)] if choice == "Save" else [])


@pytest.mark.parametrize("owner", ["settings", "ai", "map"])
def test_waits_for_steps_that_close_the_window_later(
    window, switch, world, qtbot, owner
):
    target, name = {
        "settings": (window.app_coordinator.settings, "transition_pending"),
        "ai": (window.ai_search_manager, "close_pending"),
        "map": (window.app_coordinator.map_edits, "is_waiting"),
    }[owner]
    setattr(target, name, True)
    switch.request(world)
    qtbot.wait(40)
    window.status_bar.showMessage.assert_not_called()
    window.start_shutdown()
    window.finish()
    assert _selected() == world.path.resolve()


def test_relaunch_command_for_source_and_package(monkeypatch):
    argv = ["entry", "--reset-settings", "--diagnostics"]
    program, arguments, directory = relaunch.relaunch_command(argv)
    assert program == sys.executable
    assert arguments == ["-m", "src.app.main", "--diagnostics"]
    assert relaunch.Path(directory, "src", "app", "main.py").is_file()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    program, arguments, directory = relaunch.relaunch_command(argv)
    assert (program, arguments) == (sys.executable, ["--diagnostics"])
    assert relaunch.Path(directory) == relaunch.Path(sys.executable).parent


@pytest.mark.parametrize("result", [(True, 42), (False, 0), True, False])
def test_failed_relaunch_tells_the_user(monkeypatch, result):
    monkeypatch.setenv("PYINSTALLER_RESET_ENVIRONMENT", "0")
    started = bool(result[0]) if isinstance(result, tuple) else result
    with (
        patch.object(relaunch.QProcess, "startDetached", return_value=result),
        patch("src.app.startup_check.report_startup_failure") as report,
    ):
        assert relaunch.relaunch() is started
    assert report.called is not started


@pytest.mark.parametrize("started", [True, False])
def test_restart_outcome_reaches_the_log_before_it_closes(monkeypatch, caplog, started):
    from src.app import entry, startup_check

    reports, order = [], []
    monkeypatch.setattr(
        relaunch.QProcess, "startDetached", lambda *_args: (started, 4321)
    )
    monkeypatch.setattr(
        startup_check, "report_startup_failure", lambda *args: reports.append(args)
    )
    monkeypatch.setattr(
        entry, "shutdown_logging", lambda: order.append(len(caplog.records))
    )
    monkeypatch.setattr(entry, "shutdown_runtime_diagnostics", lambda: None)
    monkeypatch.setenv("PYINSTALLER_RESET_ENVIRONMENT", "")
    caplog.set_level("INFO")

    entry.cleanup_app(restart=True)

    written = "\n".join(r.getMessage() for r in caplog.records[: order[0]])
    assert ("process 4321" in written) is started
    assert ("could not restart" in written) is not started
    assert len(reports) == (0 if started else 1)
    if reports:
        assert sys.executable in reports[0][1]
