"""Read what the border timing editor needs, on the database-owning thread.

The editor only previews dates. Saving resolves the link again against the
stored Events, so a stale preview is refused and never written.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from src.core.calendar import CalendarConverter
from src.core.event_timing.solver import resolve_world
from src.core.recurrence import RECURRENCE_ATTRIBUTE
from src.services.db_service import DatabaseService

DatabaseProvider = Callable[[], DatabaseService | None]


def link_context(db: DatabaseService) -> dict[str, Any]:
    """Return JSON-safe Events and their solved dates."""
    events = db.get_all_events()
    config = db.get_active_calendar_config()
    resolution = resolve_world(events, CalendarConverter(config) if config else None)
    return {
        "events": [
            {
                "id": event.id,
                "name": event.name,
                "repeats": bool(event.attributes.get(RECURRENCE_ATTRIBUTE)),
            }
            for event in events
        ],
        "resolution": resolution.to_dict(),
    }


class LinkContextDatabaseAdapter(QObject):
    """Answer context requests on the thread that owns the database."""

    completed = Signal(str)

    def __init__(self, database: DatabaseProvider) -> None:
        """Keep a provider that is invoked only on the owning thread."""
        super().__init__()
        self._database = database

    @Slot(str)
    def run(self, payload: str) -> None:
        """Answer one request, reporting a failure instead of raising."""
        request = json.loads(payload)
        result: dict[str, Any] = {"job": request["job"]}
        try:
            db = self._database()
            if db is None or db.db_path != request["world_id"]:
                raise ValueError("The active world changed.")
            result["context"] = link_context(db)
        except Exception as exc:
            result["error"] = str(exc)
        self.completed.emit(json.dumps(result))
