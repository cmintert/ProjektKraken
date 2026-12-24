"""Verify startup ordering independently of worker scheduling."""

from unittest.mock import Mock

import pytest
import shiboken6
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QMainWindow, QWidget

from src.app.coordinators.startup_presentation import StartupPresentationCoordinator
from src.gui.splash_screen import SplashScreen

pytestmark = pytest.mark.ci_fast


def test_dismissal_after_target_destroyed(qtbot):
    splash = SplashScreen()
    qtbot.addWidget(splash)
    window = QWidget()
    splash.dismiss(window)
    shiboken6.delete(window)
    splash._finish_dismissal()
    assert splash._dismiss_target is None


class Window(QMainWindow):
    startup_completed = Signal(bool)
    startup_layout_ready = Signal()
    startup_cancelled = Signal()
    shutdown_finished = Signal(dict)
    initialized = Signal(bool)
    editor_hydrated = Signal(str, str)
    editor_hydration_failed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.worker = self.data_coordinator = self
        self.navigation_coordinator = Mock(selected_id=None, selected_type=None)
        self.workspace = QWidget(self)
        self.setCentralWidget(self.workspace)


@pytest.fixture
def startup(qapp, qtbot):
    window = Window()
    splash = SplashScreen()
    qtbot.addWidget(window)
    qtbot.addWidget(splash)
    splash.dismiss = Mock(wraps=splash.dismiss)
    presentation = StartupPresentationCoordinator(qapp, splash)
    presentation.attach(window)
    yield window, splash, presentation
    presentation.cancel()
    presentation.deleteLater()


@pytest.mark.parametrize("data_first", [False, True])
@pytest.mark.parametrize("success", [False, True])
def test_reveal_once_after_layout_and_data(startup, qtbot, data_first, success):
    window, splash, _ = startup
    actions = [
        window.startup_layout_ready.emit,
        lambda: window.startup_completed.emit(success),
    ]
    if data_first:
        actions.reverse()
    actions[0]()
    assert not window.isVisible() or window.windowOpacity() == 0
    actions[1]()
    window.startup_completed.emit(success)
    qtbot.waitUntil(lambda: not splash.isVisible(), timeout=1200)
    splash.dismiss.assert_called_once_with(window)
    assert window.workspace.isVisible() and window.windowOpacity() == 1


@pytest.mark.parametrize("failure", [False, True])
def test_wait_for_matching_selection(startup, qtbot, failure):
    window, splash, _ = startup
    window.navigation_coordinator = Mock(selected_type="event", selected_id="saved")
    window.startup_layout_ready.emit()
    window.startup_completed.emit(True)
    window.editor_hydrated.emit("event", "other")
    assert not window.isVisible() or window.windowOpacity() == 0
    signal = window.editor_hydration_failed if failure else window.editor_hydrated
    signal.emit("event", "saved")
    qtbot.waitUntil(lambda: not splash.isVisible(), timeout=1200)
    assert window.workspace.isVisible()


def test_cancel_during_paint(startup, qapp):
    window, splash, _ = startup
    window.startup_layout_ready.emit()
    window.startup_completed.emit(True)
    window.startup_cancelled.emit()
    qapp.processEvents()
    splash.dismiss.assert_not_called()
    assert not splash.isVisible()


def test_missing_workspace_paint_does_not_strand_startup(startup, qtbot):
    window, splash, _ = startup
    window.workspace.hide()
    window.startup_layout_ready.emit()
    window.startup_completed.emit(True)
    qtbot.waitUntil(lambda: not splash.isVisible(), timeout=3000)
    assert window.isVisible() and window.windowOpacity() == 1
    splash.dismiss.assert_called_once_with(window)


def test_modal_prompt_takes_precedence(startup, qtbot):
    window, splash, presentation = startup
    prompt = QDialog(window)
    prompt.setModal(True)
    presentation.yield_to_prompt(prompt)
    prompt.show()
    assert not splash.isVisible()
    prompt.reject()
    qtbot.waitUntil(splash.isVisible)
