"""Capture Mode sizes the window temporarily and leaves normal state untouched."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QLabel, QMainWindow, QStatusBar, QTextEdit, QToolButton

from src.app.coordinators.capture_coordinator import CaptureCoordinator
from src.app.coordinators.workspace_coordinator import WorkspaceCoordinator
from src.core.capture import STANDARD_PRESETS, client_fits, parse_size
from src.core.workspaces import WORKSPACE_COLLECTION_KEY
from src.gui.workspace import WorkspaceShell
from src.gui.workspace.capture_presentation import CaptureStatusPresentation
from src.services.capture_store import CaptureStore
from src.services.workspace_store import WorkspaceStore

pytestmark = pytest.mark.ci_fast

LANDSCAPE, PORTRAIT = STANDARD_PRESETS[0], STANDARD_PRESETS[1]


class FakeSizer:
    """Stand in for the Windows window manager, which offscreen Qt lacks."""

    def __init__(self) -> None:
        self.size: tuple[int, int] | None = None
        self.problem: str | None = None
        self.achieved: tuple[int, int] | None = None

    def client_size(self, window):
        return self.size

    def apply(self, window, width, height):
        if self.problem is None:
            self.size = self.achieved or (width, height)
            window.resize(width, height)
        return self.problem


class Session:
    def __init__(self, qtbot, tmp_path):
        self.window = QMainWindow()
        qtbot.addWidget(self.window)
        self.window.setWindowTitle("World")
        self.shell = WorkspaceShell(self.window)
        self.window.setCentralWidget(self.shell)
        for identifier, zone in (
            ("project", "left"),
            ("entity", "center"),
            ("map", "center"),
            ("analysis", "right"),
            ("timeline", "bottom"),
        ):
            widget = QTextEdit() if identifier == "entity" else QLabel(identifier)
            self.shell.register_panel(identifier, identifier, widget, zone)
        bar = QStatusBar()
        self.window.setStatusBar(bar)
        self.date = QLabel("World: 1 January")
        self.date.setMinimumWidth(250)
        self.scope = QToolButton()
        self.other = QLabel("Active item outside scope")
        for widget in (self.date, self.scope, self.other):
            bar.addPermanentWidget(widget)
        # Offscreen Qt clamps restored geometry to its 800x800 screen.
        self.window.resize(780, 700)
        self.window.show()
        self.settings = QSettings(
            str(tmp_path / "capture.ini"), QSettings.Format.IniFormat
        )
        self.workspaces = WorkspaceCoordinator(
            self.shell,
            WorkspaceStore(self.settings),
            lambda: "entity",
            Mock(),
            self.window,
        )
        self.workspaces.restore()
        qtbot.wait(1)
        self.sizer = FakeSizer()
        self.store = CaptureStore(self.settings)
        self.capture = CaptureCoordinator(
            self.window,
            self.shell,
            self.workspaces,
            self.store,
            self.sizer,
            CaptureStatusPresentation(bar, [self.date, self.scope], [self.date]),
        )

    def stored(self) -> str:
        return str(self.settings.value(WORKSPACE_COLLECTION_KEY))


@pytest.fixture
def session(qtbot, tmp_path):
    return Session(qtbot, tmp_path)


def test_portrait_hides_side_panels_and_exit_restores_everything(session):
    editor = session.shell.panel("entity")
    editor.insertPlainText("unsaved draft")
    normal = session.shell.capture_layout()
    session.workspaces.flush()
    stored = session.stored()

    assert session.capture.enter(PORTRAIT) is None

    assert session.shell.panel("entity") is editor
    assert not session.shell.zone_visible("left")
    assert not session.shell.zone_visible("right")
    assert session.window.windowTitle() == "World — Capture 720×1280"
    assert session.other.maximumWidth() == 0
    assert session.date.minimumWidth() == 1
    assert session.scope.maximumWidth() > 0

    session.capture.exit()

    assert editor.toPlainText() == "unsaved draft"
    assert editor.document().isUndoAvailable()
    assert session.shell.capture_layout() == normal
    assert session.window.windowTitle() == "World"
    assert session.window.width() == 780
    assert session.date.minimumWidth() == 250
    assert session.other.maximumWidth() > 0
    assert session.stored() == stored


def test_capture_never_writes_the_normal_workspace(session, qtbot):
    session.workspaces.flush()
    stored = session.stored()
    active = session.workspaces.active_id
    session.capture.enter(LANDSCAPE)

    session.shell.hide_zone("bottom")
    session.shell.activity_bar.set_expanded(True)
    session.workspaces.activate("writing")
    session.workspaces.reset()
    session.workspaces.flush()
    qtbot.wait(300)

    assert session.stored() == stored
    assert session.workspaces.active_id == active
    assert not session.shell.activity_bar.workspace_menu.isEnabled()

    session.capture.exit()

    assert session.shell.zone_visible("bottom")
    assert session.shell.activity_bar.workspace_menu.isEnabled()


@pytest.mark.parametrize(
    ("problem", "achieved"),
    [("does not fit", None), (None, (800, 1280))],
)
def test_failed_activation_restores_normal_state(session, problem, achieved):
    normal = session.shell.capture_layout()
    session.sizer.problem, session.sizer.achieved = problem, achieved

    message = session.capture.enter(PORTRAIT)

    assert message
    assert not session.capture.active
    assert session.shell.capture_layout() == normal
    assert session.window.windowTitle() == "World"
    assert session.other.maximumWidth() > 0
    assert session.shell.activity_bar.workspace_menu.isEnabled()


def test_switching_presets_keeps_the_original_normal_state(session):
    normal = session.shell.capture_layout()
    session.capture.enter(PORTRAIT)
    session.capture.enter(LANDSCAPE)

    session.capture.exit()

    assert session.shell.capture_layout() == normal
    assert session.window.width() == 780


def test_preset_layout_is_stored_only_on_explicit_save(session):
    session.capture.enter(PORTRAIT)
    session.shell.hide_zone("bottom")
    session.capture.exit()
    assert session.store.layout(PORTRAIT.id) is None

    session.capture.enter(PORTRAIT)
    session.shell.hide_zone("bottom")
    session.capture.save_layout()
    session.capture.exit()
    assert session.shell.zone_visible("bottom")

    session.capture.enter(PORTRAIT)
    assert not session.shell.zone_visible("bottom")
    assert session.capture.reset_layout() is None
    assert session.shell.zone_visible("bottom")


def test_status_messages_are_suppressed_during_capture(session):
    session.capture.enter(PORTRAIT)
    session.window.statusBar().showMessage("Saved")
    assert session.window.statusBar().currentMessage() == ""

    session.capture.exit()
    session.window.statusBar().showMessage("Saved")
    assert session.window.statusBar().currentMessage() == "Saved"


def test_maximized_window_returns_to_maximized(session):
    session.window.showMaximized()
    session.capture.enter(PORTRAIT)
    assert not session.window.windowState() & Qt.WindowState.WindowMaximized

    session.capture.exit()

    assert session.window.windowState() & Qt.WindowState.WindowMaximized


def test_custom_presets_are_validated_and_machine_local(tmp_path):
    settings = QSettings(str(tmp_path / "custom.ini"), QSettings.Format.IniFormat)
    store = CaptureStore(settings)
    preset = store.add_custom("Story", *parse_size("1280 x 720"))
    assert CaptureStore(settings).custom_presets() == [preset]
    with pytest.raises(ValueError, match="already exists"):
        store.add_custom("story", 800, 600)
    for text in ("wide", "10x10", "1280x"):
        with pytest.raises(ValueError):
            parse_size(text)
    store.delete_custom(preset.id)
    assert store.custom_presets() == []
    assert settings.value(WORKSPACE_COLLECTION_KEY) is None


def test_title_bar_counts_against_the_available_screen():
    assert client_fits((1080, 1350), 31, (3440, 1392))
    assert not client_fits((1080, 1350), 43, (3440, 1392))
    assert not client_fits((1080, 1920), 31, (3440, 1392))


def test_every_standard_preset_fits_the_recording_screen():
    assert len({preset.id for preset in STANDARD_PRESETS}) == len(STANDARD_PRESETS)
    for preset in STANDARD_PRESETS:
        # 1392 px usable height and a 31 px title bar at 100% scaling.
        assert client_fits((preset.width, preset.height), 31, (3440, 1392))
