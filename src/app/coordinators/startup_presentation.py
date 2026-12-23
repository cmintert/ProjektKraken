"""Coordinate the first visible workspace frame with the startup splash."""

from __future__ import annotations

import logging
from collections.abc import Callable
from time import perf_counter
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer, Slot
from PySide6.QtWidgets import QApplication, QWidget

from src.app.constants import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.utils.geometry_utils import GeometryUtils

if TYPE_CHECKING:
    from src.app.main_window import MainWindow
    from src.gui.splash_screen import SplashScreen

logger = logging.getLogger(__name__)


def prepare_startup(window: MainWindow) -> None:
    """Prepare geometry and selection before the event loop can dispatch."""
    restore_geometry(window)
    restore = window.navigation_coordinator.restore_startup_selection
    window.startup_completed.connect(restore)
    window.startup_cancelled.connect(
        lambda: window.startup_completed.disconnect(restore),
        Qt.ConnectionType.SingleShotConnection,
    )


def run_initialization(window: MainWindow, initialize: Callable[[], None]) -> None:
    """Report deferred startup exceptions outside the entry-point call stack."""
    try:
        initialize()
    except Exception as exc:
        from src.app.startup_check import report_unhandled_startup_exception

        logger.exception("Could not initialize the workspace")
        try:
            window.startup_cancelled.emit()
            report_unhandled_startup_exception(exc)
        finally:
            window.close()


def restore_geometry(window: QWidget) -> None:
    """Resolve saved outer bounds before the native window is presented."""
    settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    geometry = settings.value("geometry")
    if not geometry:
        return
    if not window.restoreGeometry(geometry):
        logger.warning("Failed to restore saved outer-window geometry")
        return
    safe = GeometryUtils.ensure_on_screen(window.geometry())
    if safe != window.geometry() and not window.isMaximized():
        window.setGeometry(safe)


class StartupPresentationCoordinator(QObject):
    """Keep transient layout changes concealed until the workspace paints."""

    def __init__(self, app: QApplication, splash: SplashScreen) -> None:
        """Show startup feedback before constructing the main window."""
        super().__init__(app)
        self._app = app
        self._splash = splash
        self._started = perf_counter()
        self._layout_ready = False
        self._result: bool | None = None
        self._waiting: tuple[str, str] | None = None
        self._painting = False
        self._workspace: QWidget | None = None
        self._finished = False
        self._native = app.platformName() == "windows"
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._fallback)
        app.aboutToQuit.connect(self.cancel)
        splash.set_status("Starting ProjektKraken…")
        splash.show()

    def attach(self, window: MainWindow) -> None:
        """Bind before deferred database initialization starts."""
        self._window = window
        window.startup_layout_ready.connect(self._layout)
        window.startup_completed.connect(self._completed)
        window.startup_cancelled.connect(self.cancel)
        window.shutdown_finished.connect(self._closed)
        window.worker.initialized.connect(
            self._database, Qt.ConnectionType.QueuedConnection
        )
        data = window.data_coordinator
        data.editor_hydrated.connect(self._detail)
        data.editor_hydration_failed.connect(self._detail)
        if self._native:
            window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            window.setWindowOpacity(0.0)
            window.show()
        elif layout := window.layout():
            layout.activate()

    @Slot(QWidget)
    def yield_to_prompt(self, dialog: QWidget) -> None:
        """Keep the topmost splash clear of decisions during construction."""
        if not self._finished:
            self._splash.hide()
            dialog.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Observe only a startup dialog or the requested workspace paint."""
        if event.type() == QEvent.Type.Paint and self._painting:
            if watched is self._workspace:
                watched.removeEventFilter(self)
                self._painting = False
                QTimer.singleShot(0, self, self._reveal)
        elif event.type() == QEvent.Type.Hide and watched is not self._workspace:
            watched.removeEventFilter(self)
            QTimer.singleShot(0, self, self._resume)
        return False

    @Slot(dict)
    def _closed(self, _result: dict) -> None:
        # A window closed before its first show never emits lastWindowClosed.
        if not self._window.isVisible():
            self._app.quit()

    def _resume(self) -> None:
        if not self._finished and self._app.activeModalWidget() is None:
            self._splash.show()

    @Slot()
    def _layout(self) -> None:
        self._layout_ready = True
        self._splash.set_status("Opening world…")
        self._prepare()

    @Slot(bool)
    def _database(self, success: bool) -> None:
        if success and self._result is None and not self._finished:
            self._splash.set_status("Loading world data…")

    @Slot(bool)
    def _completed(self, success: bool) -> None:
        if self._result is not None or self._finished:
            return
        self._result = success
        logger.info(
            "Startup primary data success=%s after %.3fs",
            success,
            perf_counter() - self._started,
        )
        nav = self._window.navigation_coordinator
        if success and nav.selected_type and nav.selected_id:
            self._waiting = (nav.selected_type, nav.selected_id)
            self._timeout.start(3000)
        self._prepare()

    @Slot(str, str)
    def _detail(self, kind: str, item_id: str) -> None:
        if self._waiting == (kind, item_id):
            self._waiting = None
            self._prepare()

    def _prepare(self) -> None:
        if self._finished or self._result is None or self._waiting:
            return
        if not self._layout_ready or self._painting:
            return
        self._splash.set_status("Restoring workspace…")
        self._painting = True
        self._workspace = self._window.workspace
        self._workspace.installEventFilter(self)
        self._timeout.start(1500)
        if not self._native:
            self._window.show()
        self._window.workspace.update()

    def _fallback(self) -> None:
        if self._waiting:
            logger.warning("Startup editor still pending, continuing presentation")
            self._waiting = None
            self._prepare()
        else:
            logger.warning("Startup workspace paint timed out")
            self._reveal()

    def _finish(self) -> None:
        self._finished = True
        self._timeout.stop()
        if self._painting and self._workspace is not None:
            self._workspace.removeEventFilter(self)
            self._painting = False

    def _reveal(self) -> None:
        if self._finished:
            return
        self._finish()
        if self._native:
            self._window.setWindowOpacity(1.0)
            self._window.setAttribute(
                Qt.WidgetAttribute.WA_ShowWithoutActivating, False
            )
        logger.info(
            "Startup workspace revealed after %.3fs", perf_counter() - self._started
        )
        self._splash.dismiss(self._window)

    @Slot()
    def cancel(self) -> None:
        """Prevent queued callbacks from activating a closing window."""
        self._finish()
        self._splash.cancel()
