"""One user-approved local folder for assistants that cannot upload directly."""

import json
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QThreadPool, Signal, Slot

from src.services.mcp_inbox import ApprovedParent

KEY = "mcp/image_folder"


class ImageFolder(QObject):
    """Remember one folder for every assistant and world."""

    changed = Signal()
    _checked = Signal(int, object)

    def __init__(self, settings: QSettings, parent: QObject) -> None:
        """Restore the folder identity without touching the filesystem."""
        super().__init__(parent)
        self.settings = settings
        self.folder: ApprovedParent | None = None
        self.failed = False
        self._serial = 0
        self._checked.connect(self._finish, Qt.ConnectionType.QueuedConnection)
        raw = settings.value(KEY, "")
        if raw:
            try:
                path, device, inode = json.loads(str(raw))
                self.folder = ApprovedParent(Path(path), (int(device), int(inode)))
            except (TypeError, ValueError, OverflowError):
                self.failed = True

    @Slot(str)
    def choose(self, path: str) -> None:
        """Verify a chosen folder off the UI thread. An empty path forgets it."""
        self._serial += 1
        serial = self._serial
        if not path:
            self.settings.remove(KEY)
            self.folder, self.failed = None, False
            self.changed.emit()
            return

        def check() -> None:
            selected = None
            try:
                selected = ApprovedParent.select(path)
            except (OSError, ValueError, RuntimeError):
                pass
            try:
                self._checked.emit(serial, selected)
            except RuntimeError:
                # The application closed while the folder was being checked.
                return

        QThreadPool.globalInstance().start(check)

    @Slot(int, object)
    def _finish(self, serial: int, selected: ApprovedParent | None) -> None:
        if serial != self._serial:
            return
        self.failed = selected is None
        if selected:
            self.folder = selected
            self.settings.setValue(
                KEY, json.dumps([str(selected.path), *selected.identity])
            )
        self.changed.emit()
