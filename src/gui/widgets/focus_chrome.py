"""Transient window and toolbar presentation for a live writing session."""

from typing import Any

from PySide6.QtCore import QEvent, QObject, QPropertyAnimation, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QMainWindow,
    QStatusBar,
    QWidget,
)

from src.gui.utils.style_helper import StyleHelper

_EDGE_HEIGHT = 24
_IDLE_OPACITY = 0.3


class WritingWindow:
    """Keep the original workspace layout and normal window state intact."""

    def __init__(self, window: QWidget, fullscreen: bool) -> None:
        """Capture visible window chrome before switching to writing."""
        self.window = window
        self.state = window.windowState()
        self.geometry = (
            window.saveGeometry() if fullscreen and not window.isFullScreen() else None
        )
        self.chrome: list[QWidget] = []
        frame = getattr(getattr(window, "workspace", None), "_outer_frame", None)
        if isinstance(frame, QWidget) and not frame.isHidden():
            self.chrome.append(frame)
            frame.hide()
        if isinstance(window, QMainWindow):
            for bar in (window.menuWidget(), window.findChild(QStatusBar)):
                if bar is not None and not bar.isHidden():
                    self.chrome.append(bar)
                    bar.hide()
        if self.geometry is not None:
            window.showFullScreen()

    def restore(self) -> None:
        """Return to the original screen and window mode."""
        for bar in self.chrome:
            bar.show()
        if self.geometry is not None:
            self.window.restoreGeometry(self.geometry)
            self.window.setWindowState(self.state)


class WritingControls(QObject):
    """Float the real editor actions above the document without reflow."""

    def __init__(self, surface: Any, focus_button: QWidget) -> None:
        """Borrow toolbar rows until the session ends."""
        super().__init__(surface)
        self.surface = surface
        self.panel = surface.panel
        self.view = surface.writing_view
        self.focus_button = focus_button
        self.rows = (
            self.view.toolbar_presentation.menu_row,
            self.view.toolbar,
            self.view.link_toolbar,
        )
        self.original = [
            (self.view.layout().indexOf(row), not row.isHidden()) for row in self.rows
        ]
        self.view.link_toolbar.set_button_available(focus_button, False)
        for row in self.rows:
            self.panel.layout().addWidget(row)
            row.setVisible(row is not self.view.toolbar)
        self.effect = QGraphicsOpacityEffect(self.panel)
        self.panel.setGraphicsEffect(self.effect)
        self.effect.setOpacity(1)
        self.animation = QPropertyAnimation(self.effect, b"opacity", self)
        self.animation.setDuration(120)
        self.animation.finished.connect(self._finished)
        self.dismiss = QTimer(self, singleShot=True)
        self.dismiss.timeout.connect(self._dismiss)
        self.edge = QTimer(self, singleShot=True, interval=150)
        self.edge.timeout.connect(self.reveal)
        self.panel.installEventFilter(self)
        self.scrollbar = self.view.editor.verticalScrollBar()
        self._bar_style = self.scrollbar.styleSheet()
        self.scrollbar.setStyleSheet(StyleHelper.get_focus_scrollbar_style())
        self.handle = QGraphicsOpacityEffect(self.scrollbar)
        self.scrollbar.setGraphicsEffect(self.handle)
        self.handle.setOpacity(_IDLE_OPACITY)
        self.scrollbar.installEventFilter(self)
        self.quiet = QTimer(self, singleShot=True, interval=900)
        self.quiet.timeout.connect(self._quiet_handle)
        # Caret centering also changes the value. Only brighten for user input.
        self.scrollbar.actionTriggered.connect(self._scrolling)
        surface.exit_button.installEventFilter(self)
        surface.setMouseTracking(True)
        self.panel.setMouseTracking(True)
        self.dismiss.start(2500)

    def position(self) -> None:
        """Keep Exit fixed independently of the floating rows."""
        button = self.surface.exit_button
        button.adjustSize()
        button.move(max(0, self.surface.width() - button.width() - 12), 8)
        self.surface.title_label.setMinimumHeight(button.height())
        width = min(860, max(1, self.surface.width() - 24))
        self.panel.layout().setContentsMargins(0, 0, 0, 0)
        self.surface.title_row.setContentsMargins(
            0, 0, max(0, (self.surface.width() + width) // 2 - button.x() + 8), 0
        )
        layout = self.panel.layout()
        height = (
            layout.totalHeightForWidth(width)
            if layout.hasHeightForWidth()
            else layout.sizeHint().height()
        )
        self.panel.setGeometry((self.surface.width() - width) // 2, 8, width, height)
        self.panel.raise_()
        button.raise_()
        failure = self.surface.failure
        failure.setFixedWidth(width)
        failure.adjustSize()
        failure.move(12, self.surface.height() - failure.height() - 8)
        failure.raise_()

    def _quiet_handle(self) -> None:
        if not self.scrollbar.underMouse():
            self.handle.setOpacity(_IDLE_OPACITY)

    def _scrolling(self) -> None:
        self.handle.setOpacity(0.8 if self.scrollbar.underMouse() else 0.55)
        self.quiet.start()

    def reveal(self) -> None:
        """Show tools without changing keyboard focus."""
        self.edge.stop()
        self.dismiss.start(1200)
        self.panel.show()
        self.position()
        self._fade(1)

    def _fade(self, opacity: int) -> None:
        self.animation.stop()
        self.animation.setStartValue(self.effect.opacity())
        self.animation.setEndValue(opacity)
        self.animation.start()

    def _finished(self) -> None:
        if self.effect.opacity() == 0:
            self.panel.hide()

    def _dismiss(self) -> None:
        focus = QApplication.focusWidget()
        if (
            self.panel.underMouse()
            or self.surface.exit_button.underMouse()
            or (focus is not None and self.panel.isAncestorOf(focus))
            or QApplication.activePopupWidget()
            or QApplication.activeModalWidget()
        ):
            self.dismiss.start(1200)
        else:
            self._fade(0)

    def typing(self) -> None:
        """Dismiss transient tools as soon as editing resumes."""
        if self.panel.isHidden() and self.view.toc_widget.isHidden():
            self.edge.stop()
            return
        self.dismiss.stop()
        self.edge.stop()
        self.animation.stop()
        self.effect.setOpacity(0)
        self.panel.hide()
        self.surface.toolbar_button.setChecked(False)
        self.surface.toc_button.setChecked(False)

    def pointer(self, y: int) -> None:
        """Require a short dwell at the top edge."""
        if y >= _EDGE_HEIGHT or y < 0:
            self.edge.stop()
        elif not self.edge.isActive() and not self.panel.isVisible():
            self.edge.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Keep controls available while the pointer is over them."""
        if watched is self.scrollbar:
            if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave):
                self._scrolling()
            return False
        if event.type() == QEvent.Type.Enter:
            self.reveal()
        elif event.type() == QEvent.Type.Leave:
            self.dismiss.start(1200)
        elif event.type() == QEvent.Type.LayoutRequest and watched is self.panel:
            self.position()
        return False

    def restore(self) -> None:
        """Return every borrowed row before deleting the surface."""
        self.dismiss.stop()
        self.edge.stop()
        self.animation.stop()
        self.panel.removeEventFilter(self)
        self.quiet.stop()
        self.scrollbar.actionTriggered.disconnect(self._scrolling)
        self.scrollbar.removeEventFilter(self)
        self.scrollbar.setGraphicsEffect(None)
        self.scrollbar.setStyleSheet(self._bar_style)
        self.surface.exit_button.removeEventFilter(self)
        for row, (index, visible) in zip(self.rows, self.original, strict=True):
            self.view.layout().insertWidget(index, row)
            row.setVisible(visible)
        self.view.link_toolbar.set_button_available(self.focus_button, True)
