"""Offer the sample world without changing the world that is open."""

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Slot
from PySide6.QtWidgets import QMessageBox, QWidget

from src.core.paths import ensure_worlds_directory
from src.gui.constants import SETTINGS_ACTIVE_DB_KEY
from src.services.sample_world import (
    SAMPLE_WORLD_NAME,
    SampleWorldError,
    find_sample_archive,
    install_sample_world,
)
from src.services.world_storage_settings import WorldStorageSettings

logger = logging.getLogger(__name__)

Transition = Callable[[str, Callable[[], None]], None]


class SampleWorldCoordinator(QObject):
    """Install the sample and select it for the next start."""

    def __init__(
        self,
        window: QWidget,
        current_world_path: Callable[[], Path | None],
        request_transition: Transition,
    ) -> None:
        """Keep the window and the two decisions this feature needs.

        Args:
            window: Main window, used as dialog parent and closed on acceptance.
            current_world_path: Returns the folder of the open world.
            request_transition: Protects unfinished work before a world change.
        """
        super().__init__(window)
        self._window = window
        self._current_world_path = current_world_path
        self._request_transition = request_transition

    def is_available(self) -> bool:
        """Return whether this copy of Kraken carries the sample."""
        return find_sample_archive() is not None

    def is_open(self) -> bool:
        """Return whether the sample is the world on screen."""
        path = self._current_world_path()
        return path is not None and path.name == SAMPLE_WORLD_NAME

    @Slot()
    def open_sample(self) -> None:
        """Ask once, then protect unfinished work before switching worlds."""
        if self.is_open():
            QMessageBox.information(
                self._window,
                "Sample World",
                "The Northwatch sample is already open.\n\n"
                "For a fresh copy, open another world, delete the sample in "
                "File > Manage Databases, and choose Help > Open sample world again.",
            )
            return
        if self._confirm():
            self._request_transition("open the sample world", self._switch)

    def _confirm(self) -> bool:
        """Explain the restart and that the open world is left alone."""
        box = QMessageBox(self._window)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Open Sample World")
        box.setText("Open the Northwatch sample world?")
        box.setInformativeText(
            "Kraken closes now and shows the sample when you start it again. "
            "Your current world stays as it is. To return to it, use "
            "File > Manage Databases."
        )
        accept = box.addButton("Close Kraken", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(accept)
        box.exec()
        return box.clickedButton() is accept

    def _switch(self) -> None:
        """Install the sample, record it as the active world and close."""
        archive = find_sample_archive()
        try:
            if archive is None:
                raise SampleWorldError("This copy of Kraken has no sample world.")
            world = install_sample_world(archive, ensure_worlds_directory())
        except (OSError, SampleWorldError) as exc:
            logger.error("Sample world unavailable: %s", exc)
            QMessageBox.warning(self._window, "Sample World Unavailable", str(exc))
            return
        storage = WorldStorageSettings()
        storage.register_world_path(world.path)
        storage.set_active_world_path(world.path)
        QSettings().setValue(SETTINGS_ACTIVE_DB_KEY, world.name)
        self._window.close()
