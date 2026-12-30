"""Read a map background for a small preview without blocking the window."""

from __future__ import annotations

import logging

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QObject,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    Signal,
    Slot,
)
from PySide6.QtGui import QImage, QImageReader

logger = logging.getLogger(__name__)
_LONGEST_SIDE = 2048


class _Signals(QObject):
    loaded = Signal(QImage)


class _Task(QRunnable):
    def __init__(self, source: str | bytes) -> None:
        super().__init__()
        self.source = source
        self.signals = _Signals()
        self.setAutoDelete(True)

    def run(self) -> None:
        """Decode at a reduced size and always report, even after a failure."""
        image = QImage()
        try:
            image = self._read()
        except (OSError, ValueError, MemoryError):
            logger.warning("A map preview could not be read")
        try:
            self.signals.loaded.emit(image)
        except RuntimeError:
            logger.debug("The map preview was closed before its image was ready")

    def _read(self) -> QImage:
        buffer = QBuffer()
        if isinstance(self.source, bytes):
            buffer.setData(QByteArray(self.source))
            buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            reader = QImageReader(buffer)
        else:
            reader = QImageReader(self.source)
        size = reader.size()
        if size.isValid() and max(size.width(), size.height()) > _LONGEST_SIDE:
            reader.setScaledSize(
                size.scaled(
                    QSize(_LONGEST_SIDE, _LONGEST_SIDE),
                    Qt.AspectRatioMode.KeepAspectRatio,
                )
            )
        return reader.read()


class MapImage(QObject):
    """One background that several previews share."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        """Start without a picture."""
        super().__init__(parent)
        self.image = QImage()
        self.finished = False

    def load(self, source: str | bytes) -> None:
        """Read the picture on a worker thread. An empty source has none."""
        if not source:
            self._loaded(QImage())
            return
        task = _Task(source)
        task.signals.loaded.connect(self._loaded, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    @Slot(QImage)
    def _loaded(self, image: QImage) -> None:
        self.image, self.finished = image, True
        self.changed.emit()
