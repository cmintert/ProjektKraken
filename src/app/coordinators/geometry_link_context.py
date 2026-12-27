"""Fetch Event dates for the border timing editor without blocking the screen."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from src.services.geometry_link_context import (
    DatabaseProvider,
    LinkContextDatabaseAdapter,
)

ContextCallback = Callable[[dict[str, Any] | None, str], None]


class GeometryLinkContextLoader(QObject):
    """Own the latest request; a newer one replaces an unanswered older one."""

    requested = Signal(str)

    def __init__(
        self,
        parent: QObject,
        db_thread: QThread,
        database: DatabaseProvider,
        world: Callable[[], str],
    ) -> None:
        """Compose the database-thread adapter from narrow dependencies."""
        super().__init__(parent)
        self._world = world
        self._job = ""
        self._world_id = ""
        self._callback: ContextCallback | None = None
        self._adapter = LinkContextDatabaseAdapter(database)
        self._adapter.moveToThread(db_thread)
        db_thread.finished.connect(self._adapter.deleteLater)
        self.requested.connect(self._adapter.run, Qt.ConnectionType.QueuedConnection)
        self._adapter.completed.connect(
            self._completed, Qt.ConnectionType.QueuedConnection
        )

    def load(self, callback: ContextCallback) -> None:
        """Deliver the context, or the reason it is unavailable, to the callback."""
        self._job = str(uuid4())
        self._world_id = self._world()
        self._callback = callback
        self.requested.emit(json.dumps({"job": self._job, "world_id": self._world_id}))

    @Slot(str)
    def _completed(self, payload: str) -> None:
        result = json.loads(payload)
        callback = self._callback
        if (
            callback is None
            or result["job"] != self._job
            or self._world() != self._world_id
        ):
            return
        self._callback = None
        callback(result.get("context"), result.get("error", ""))
