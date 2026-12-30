"""Compose Capture Mode and its View menu against narrow window endpoints."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QSettings
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QInputDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStatusBar,
    QWidget,
)

from src.app.coordinators.capture_coordinator import CaptureCoordinator
from src.app.coordinators.workspace_coordinator import WorkspaceCoordinator
from src.core.capture import STANDARD_PRESETS, CapturePreset, parse_size
from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.native_window import NativeClientSizer
from src.gui.utils.shortcut_manager import ShortcutManager
from src.gui.workspace.capture_presentation import CaptureStatusPresentation
from src.gui.workspace.workspace_shell import WorkspaceShell
from src.services.capture_store import CaptureStore

_TITLE = "Capture Mode"
_HELP = "capture.mode|workspace.navigation|help-inspect-capture-mode"


class CaptureMenu:
    """Present presets and explicit preset management under View."""

    def __init__(
        self,
        window: QMainWindow,
        view_menu: QMenu,
        coordinator: CaptureCoordinator,
        normal_only: list[QAction],
        exit_focus: Callable[[], None],
    ) -> None:
        """``normal_only`` actions are unavailable during capture."""
        self._window = window
        self._coordinator = coordinator
        self._normal_only = normal_only
        self._exit_focus = exit_focus
        self.menu = declare_inspection(view_menu.addMenu(_TITLE), _HELP)
        self.exit_action = declare_inspection(
            QAction("Exit Capture Mode", window), _HELP
        )
        self.exit_action.setShortcut(ShortcutManager.EXIT_CAPTURE.key_sequence)
        self.exit_action.triggered.connect(lambda _checked=False: self.stop())
        window.addAction(self.exit_action)
        coordinator.changed.connect(self._sync)
        self.menu.aboutToShow.connect(self.rebuild)
        self.rebuild()
        self._sync()

    def _action(self, label: str, handler: Callable[[], object]) -> QAction:
        action = declare_inspection(self.menu.addAction(label), _HELP)
        action.triggered.connect(lambda _checked=False: handler())
        return action

    def rebuild(self) -> None:
        """List current presets and the operations valid right now."""
        self.menu.clear()
        current = self._coordinator.preset
        for preset in (*STANDARD_PRESETS, *self._coordinator.store.custom_presets()):
            action = self._action(
                f"{preset.name} ({preset.width}×{preset.height})",
                partial(self.start, preset),
            )
            action.setCheckable(True)
            action.setChecked(current is not None and current.id == preset.id)
        self._action("Custom size…", self.create_custom)
        self.menu.addSeparator()
        save = self._action("Save layout to preset", self._coordinator.save_layout)
        reset = self._action("Reset preset layout", self.reset_layout)
        delete = self._action("Delete custom preset…", self.delete_custom)
        save.setEnabled(current is not None)
        reset.setEnabled(current is not None)
        delete.setEnabled(current is not None and current.id.startswith("custom:"))
        self.menu.addSeparator()
        self.menu.addAction(self.exit_action)

    def _sync(self) -> None:
        active = self._coordinator.active
        self.exit_action.setEnabled(active)
        for action in self._normal_only:
            action.setEnabled(not active)

    def _report(self, problem: str | None) -> None:
        if problem is not None:
            QMessageBox.warning(self._window, _TITLE, problem)

    def start(self, preset: CapturePreset) -> None:
        """Leave temporary writing presentation, then apply the preset."""
        self._exit_focus()
        self._report(self._coordinator.enter(preset))

    def stop(self) -> None:
        """Leave temporary writing presentation, then restore the normal window."""
        self._exit_focus()
        self._coordinator.exit()

    def reset_layout(self) -> None:
        """Return the active preset to its default arrangement."""
        self._report(self._coordinator.reset_layout())

    def create_custom(self) -> None:
        """Ask for a size and a name, save the preset and apply it."""
        size_text, accepted = QInputDialog.getText(
            self._window, _TITLE, "Size in pixels (width x height):", text="1280x720"
        )
        if not accepted:
            return
        try:
            width, height = parse_size(size_text)
            name, accepted = QInputDialog.getText(
                self._window, _TITLE, "Preset name:", text=f"{width}×{height}"
            )
            if not accepted:
                return
            preset = self._coordinator.store.add_custom(name, width, height)
        except ValueError as exc:
            QMessageBox.information(self._window, _TITLE, str(exc))
            return
        self.start(preset)

    def delete_custom(self) -> None:
        """Delete the active custom preset after confirmation."""
        preset = self._coordinator.preset
        if preset is None or not preset.id.startswith("custom:"):
            return
        answer = QMessageBox.question(
            self._window,
            _TITLE,
            f"Delete capture preset ‘{preset.name}’?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._coordinator.exit()
            self._coordinator.store.delete_custom(preset.id)


def compose_capture(
    window: QMainWindow,
    view_menu: QMenu,
    shell: WorkspaceShell,
    workspaces: WorkspaceCoordinator,
    status_bar: QStatusBar,
    dates: tuple[QWidget, QWidget],
    scope_button: QWidget,
    normal_only: list[QAction],
    exit_focus: Callable[[], None],
) -> CaptureCoordinator:
    """Avoid retaining the application facade in the capture feature."""
    coordinator = CaptureCoordinator(
        window,
        shell,
        workspaces,
        CaptureStore(QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)),
        NativeClientSizer(),
        CaptureStatusPresentation(status_bar, [*dates, scope_button], dates),
    )
    # The coordinator owns the menu presenter for its whole lifetime.
    coordinator.menu = CaptureMenu(
        window, view_menu, coordinator, normal_only, exit_focus
    )
    return coordinator
