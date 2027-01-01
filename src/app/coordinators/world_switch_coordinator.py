"""Close the open world, then restart Kraken in the world the user selected."""

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QSettings, QTimer, Slot
from PySide6.QtWidgets import QApplication

from src.app.coordinators.base_coordinator import BaseCoordinator
from src.app.relaunch import request_relaunch
from src.core.world import World
from src.gui.constants import SETTINGS_ACTIVE_DB_KEY
from src.services.world_storage_settings import WorldStorageSettings

if TYPE_CHECKING:
    from src.app.main_window import MainWindow

logger = logging.getLogger(__name__)

REVIEW_INTERVAL_MS = 100
NOTICE_DURATION_MS = 8_000


class WorldSwitchCoordinator(BaseCoordinator):
    """Keep the selection pending until the normal close path has succeeded.

    The window owns every draft prompt and the worker shutdown. Some of those
    steps finish later and close the window again themselves, so this
    coordinator only observes whether the close is still under way.
    """

    def __init__(self, main_window: "MainWindow") -> None:
        """Observe the existing shutdown result without owning the shutdown."""
        super().__init__(main_window)
        self._pending: World | None = None
        self._awaited_save: tuple[str, str, int] | None = None
        self._resume = False
        self._review = QTimer(self)
        self._review.setInterval(REVIEW_INTERVAL_MS)
        self._review.timeout.connect(self._review_close)
        main_window.shutdown_finished.connect(self._on_shutdown_finished)
        editors = main_window.editor_coordinator
        editors.prompted_save_requested.connect(self._on_prompted_save)
        editors.editor_save_finished.connect(self._on_save_finished)

    def request(self, world: World) -> None:
        """Close through the draft prompts, then reopen Kraken in this world."""
        self._pending = world
        self._attempt_close()

    def _attempt_close(self) -> None:
        self._review.stop()
        self._awaited_save = None
        self._resume = False
        self.main_window.close()
        if self._pending is not None:
            self._review.start()

    @Slot(str, str, object)
    def _on_prompted_save(
        self, item_type: str, item_id: str, revision: int | None
    ) -> None:
        """Remember the save the user chose, however soon it completes."""
        if self._pending is None:
            return
        if revision is not None:
            self._awaited_save = (item_type, item_id, revision)
            return
        # Nothing was sent: either the draft matched the saved record already,
        # or the editor needs a correction and the switch ends.
        window = self.main_window
        editor = window.event_editor if item_type == "event" else window.entity_editor
        self._resume = not editor.has_unsaved_changes()

    @Slot(str, str, int, bool)
    def _on_save_finished(
        self, item_type: str, item_id: str, revision: int, complete: bool
    ) -> None:
        """Continue after exactly the awaited save; other saves do not count."""
        if self._awaited_save != (item_type, item_id, revision):
            return
        self._awaited_save = None
        self._resume = complete
        QTimer.singleShot(0, self, self._review_close)

    @Slot()
    def _review_close(self) -> None:
        """Drop the switch as soon as nothing is closing the window any more."""
        window = self.main_window
        shutdown = window._shutdown_coordinator
        if self._pending is None or shutdown.pending or shutdown.complete:
            self._review.stop()
            return
        if QApplication.activeModalWidget() is not None:
            return
        if self._resume:
            self._attempt_close()
            return
        if self._awaited_save is not None:
            item_type = self._awaited_save[0]
            editor = (
                window.event_editor if item_type == "event" else window.entity_editor
            )
            # A result normally arrives as a signal; an abandoned draft has none.
            if editor.save_pending:
                return
        if (
            window.app_coordinator.settings.transition_pending
            or window.ai_search_manager.close_pending
            or window.app_coordinator.map_edits.is_waiting
        ):
            return
        self._cancel()

    def _cancel(self) -> None:
        self._review.stop()
        world, self._pending = self._pending, None
        self._awaited_save = None
        self._resume = False
        if world is not None:
            logger.info("World switch cancelled before shutdown")
            self.main_window.status_bar.showMessage(
                f"Kraken did not switch to '{world.name}'. This world is still open.",
                NOTICE_DURATION_MS,
            )

    @Slot(dict)
    def _on_shutdown_finished(self, result: dict) -> None:
        """Save the selection only after the open world has closed cleanly."""
        self._review.stop()
        world, self._pending = self._pending, None
        if world is None:
            return
        if not result.get("success"):
            logger.error("World switch abandoned because shutdown reported an error")
            return
        storage = WorldStorageSettings()
        storage.register_world_path(world.path)
        storage.set_active_world_path(world.path)
        settings = QSettings()
        settings.setValue(SETTINGS_ACTIVE_DB_KEY, world.name)
        storage.settings.sync()
        settings.sync()
        app = QCoreApplication.instance()
        if app is not None:
            request_relaunch(app)
        logger.info("Active world changed; restarting")
