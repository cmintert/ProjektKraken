"""Temporary status bar presentation while Capture Mode is active."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QSizeGrip, QStatusBar, QWidget

_FONT_SCALE = 0.8


class CaptureStatusPresentation(QObject):
    """Show only the chosen status items, in a smaller font.

    Other items are collapsed to zero width instead of hidden, so their owners
    keep full control of visibility and need no restore bookkeeping.
    """

    def __init__(
        self,
        status_bar: QStatusBar,
        keep: Sequence[QWidget],
        flexible: Sequence[QWidget],
    ) -> None:
        """``flexible`` items lose their fixed minimum width during capture."""
        super().__init__(status_bar)
        self._bar = status_bar
        self._keep = tuple(keep)
        self._flexible = tuple(flexible)
        self._saved: list[tuple[QWidget, int, int, Qt.FocusPolicy]] = []
        self._style = ""
        self._active = False

    def enter(self) -> None:
        """Apply the capture presentation once."""
        if self._active:
            return
        self._active = True
        children = self._bar.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        )
        for widget in children:
            if isinstance(widget, QSizeGrip):
                continue
            if widget in self._keep and widget not in self._flexible:
                continue
            self._saved.append(
                (
                    widget,
                    widget.minimumWidth(),
                    widget.maximumWidth(),
                    widget.focusPolicy(),
                )
            )
            if widget in self._flexible:
                # An explicit minimum stops long dates from widening the window.
                widget.setMinimumWidth(1)
            else:
                widget.setFixedWidth(0)
                widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._style = self._bar.styleSheet()
        pixels = max(1, round(self._bar.fontInfo().pixelSize() * _FONT_SCALE))
        self._bar.setStyleSheet(
            f"QStatusBar QLabel, QStatusBar QAbstractButton {{ font-size: {pixels}px; }}"
        )
        self._bar.messageChanged.connect(self._suppress_message)
        self._bar.clearMessage()

    def exit(self) -> None:
        """Restore every changed item."""
        if not self._active:
            return
        self._active = False
        self._bar.messageChanged.disconnect(self._suppress_message)
        self._bar.setStyleSheet(self._style)
        for widget, minimum, maximum, focus in self._saved:
            widget.setMaximumWidth(maximum)
            widget.setMinimumWidth(minimum)
            widget.setFocusPolicy(focus)
        self._saved.clear()

    def _suppress_message(self, message: str) -> None:
        if message:
            self._bar.clearMessage()
