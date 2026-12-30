"""Temporary Capture Mode session over the live window and workspace."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Protocol

import shiboken6
from PySide6.QtCore import QByteArray, QEvent, QObject, Signal
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from src.app.coordinators.workspace_coordinator import WorkspaceCoordinator
from src.core.capture import CapturePreset
from src.gui.workspace.capture_presentation import CaptureStatusPresentation
from src.gui.workspace.workspace_shell import WorkspaceShell
from src.services.capture_store import CaptureStore

_TITLE_MARKER = " — Capture "


class ClientSizer(Protocol):
    """Native client-area sizing endpoint."""

    def client_size(self, window: QWidget) -> tuple[int, int] | None:
        """Return the physical client size."""
        ...

    def apply(self, window: QWidget, width: int, height: int) -> str | None:
        """Resize; return why the size could not be applied."""
        ...


@dataclass
class _NormalState:
    geometry: QByteArray
    layout: dict[str, Any]
    rail_expanded: bool
    focus: QWidget | None


def _default_layout(preset: CapturePreset, normal: dict[str, Any]) -> dict[str, Any]:
    layout = deepcopy(normal)
    if preset.narrow:
        for zone in ("left", "right"):
            layout["zones"][zone]["visible"] = False
    return layout


class CaptureCoordinator(QObject):
    """Snapshot the normal presentation, apply a preset, and put it back.

    Ordinary workspace persistence is suspended for the whole session, so a
    capture arrangement is stored only through an explicit preset save.
    """

    changed = Signal()

    def __init__(
        self,
        window: QMainWindow,
        shell: WorkspaceShell,
        workspaces: WorkspaceCoordinator,
        store: CaptureStore,
        sizer: ClientSizer,
        status: CaptureStatusPresentation,
    ) -> None:
        """Bind only presentation endpoints; no world data is reachable."""
        super().__init__(window)
        self._window = window
        self._shell = shell
        self._workspaces = workspaces
        self.store = store
        self._sizer = sizer
        self._status = status
        self._normal: _NormalState | None = None
        self.preset: CapturePreset | None = None
        self.menu: object | None = None

    @property
    def active(self) -> bool:
        """Return whether a capture session is running."""
        return self._normal is not None

    def enter(self, preset: CapturePreset) -> str | None:
        """Apply a preset; on failure restore normal state and return the reason."""
        if not self._workspaces.ready:
            return "The workspace is still loading."
        if self._normal is None:
            self._begin()
        assert self._normal is not None
        self.preset = preset
        try:
            problem = self._arrange(preset, self._normal.layout)
        except Exception:
            self.exit()
            raise
        if problem is not None:
            self.exit()
            return problem
        self._window.installEventFilter(self)
        self._show_size()
        self.changed.emit()
        return None

    def _begin(self) -> None:
        self._workspaces.suspend()
        rail = self._shell.activity_bar
        self._normal = _NormalState(
            geometry=self._window.saveGeometry(),
            layout=self._shell.capture_layout(),
            rail_expanded=rail.expanded,
            focus=QApplication.focusWidget(),
        )
        self._status.enter()

    def _arrange(self, preset: CapturePreset, normal: dict[str, Any]) -> str | None:
        layout = self.store.layout(preset.id) or _default_layout(preset, normal)
        if self._window.isMaximized() or self._window.isFullScreen():
            self._window.showNormal()
        self._shell.activity_bar.set_expanded(False)
        # Hide panels first so their minimum widths cannot block the resize.
        self._shell.apply_layout(layout)
        self._settle()
        problem = self._sizer.apply(self._window, preset.width, preset.height)
        if problem is not None:
            return problem
        self._settle()
        # Splitter sizes are pixels, so they are applied again at the new size.
        self._shell.apply_layout(layout)
        self._settle()
        actual = self._sizer.client_size(self._window)
        if actual != (preset.width, preset.height):
            shown = "unknown" if actual is None else f"{actual[0]}×{actual[1]}"
            return (
                f"Requested {preset.width}×{preset.height} but the window is "
                f"{shown}. The panels in this layout may need more room."
            )
        return None

    def _settle(self) -> None:
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest.value)
        layout = self._window.layout()
        if layout is not None:
            layout.activate()

    def save_layout(self) -> None:
        """Explicitly store the current arrangement for the active preset."""
        if self.preset is not None:
            self.store.save_layout(self.preset.id, self._shell.capture_layout())

    def reset_layout(self) -> str | None:
        """Forget the active preset's saved layout and apply its default."""
        if self.preset is None:
            return None
        self.store.save_layout(self.preset.id, None)
        return self.enter(self.preset)

    def exit(self) -> None:
        """Restore the normal window and workspace; safe when not active."""
        normal = self._normal
        if normal is None:
            return
        self._window.removeEventFilter(self)
        self._window.setWindowTitle(self._base_title())
        self._status.exit()
        self._window.restoreGeometry(normal.geometry)
        self._shell.activity_bar.set_expanded(normal.rail_expanded)
        self._settle()
        self._shell.apply_layout(normal.layout)
        self._settle()
        self._workspaces.resume()
        self._normal = None
        self.preset = None
        focus = normal.focus
        if focus is not None and shiboken6.isValid(focus) and focus.isVisible():
            focus.setFocus()
        self.changed.emit()

    def _base_title(self) -> str:
        return self._window.windowTitle().split(_TITLE_MARKER)[0]

    def _show_size(self) -> None:
        """Report the real size in the title bar, outside the captured area."""
        if self.preset is None:
            return
        requested = (self.preset.width, self.preset.height)
        actual = self._sizer.client_size(self._window)
        text = f"{requested[0]}×{requested[1]}"
        if actual is not None and actual != requested:
            text = f"{actual[0]}×{actual[1]} (preset {text})"
        self._window.setWindowTitle(self._base_title() + _TITLE_MARKER + text)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Keep the reported size current while the session runs."""
        if watched is self._window and event.type() == QEvent.Type.Resize:
            self._show_size()
        return False
