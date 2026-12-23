"""Native-only local parent approval, independent of world and session grants."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QSettings, Qt, QThreadPool, Signal, Slot

from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.services.mcp_inbox import ApprovedParent
from src.services.mcp_session import McpSession


class InboxSetup(QObject):
    """Persist only native selections keyed by the full authenticated profile."""

    changed = Signal()
    checked = Signal(dict)

    def __init__(
        self, current: Callable[[], McpSession | None], parent: QObject
    ) -> None:
        """Keep filesystem checks off the UI thread."""
        super().__init__(parent)
        self.current = current
        self.settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        self.pending: dict[str, int] = {}
        self.errors: set[str] = set()
        self.checked.connect(self._finish, Qt.ConnectionType.QueuedConnection)

    @staticmethod
    def _key(client: str) -> str:
        return "mcp/inbox/" + client

    def load(self, session: McpSession, client: str) -> None:
        """Restore a folder identity without verifying or granting access."""
        media = session.authority.media
        if client in media.inbox.parents:
            return
        raw = self.settings.value(self._key(client), "")
        if raw:
            try:
                path, device, inode = json.loads(str(raw))
                media.set_parent(
                    client, ApprovedParent(Path(path), (int(device), int(inode)))
                )
            except (TypeError, ValueError, OverflowError):
                self.errors.add(client)

    def snapshot(self, session: McpSession) -> dict[str, dict[str, str]]:
        """Supply paths only to the local settings view."""
        auth = session.authority
        inbox = auth.media.inbox
        with auth.lock, inbox.lock:
            rows = {}
            for sid, grant in auth.sessions.items():
                client = grant.client
                parent = inbox.parents.get(client)
                status = inbox.status(client, sid)
                if client in self.errors:
                    status = "unavailable"
                rows[sid] = dict(
                    state=status, folder=str(parent.path) if parent else ""
                )
            return rows

    @Slot(dict)
    def choose(self, choice: dict[str, Any]) -> None:
        """Bind a native directory choice to its original authenticated session."""
        session = self.current()
        if not session or choice["activation"] != session.generation:
            return
        auth = session.authority
        sid = choice["sid"]
        with auth.lock:
            grant = auth.sessions.get(sid)
            if not grant:
                return
            client = grant.client
        if choice.get("retry"):
            auth.media.reset_transfer(sid)
            self.errors.discard(client)
            self.changed.emit()
            return
        serial = self.pending.get(client, 0) + 1
        self.pending[client] = serial
        result = dict(choice, client=client, serial=serial)
        if not choice["folder"]:
            self._finish(result)
            return

        def check() -> None:
            try:
                selected = ApprovedParent.select(choice["folder"])
                result.update(path=str(selected.path), identity=list(selected.identity))
            except (OSError, ValueError, RuntimeError):
                result["failed"] = True
            try:
                self.checked.emit(result)
            except RuntimeError:
                return

        QThreadPool.globalInstance().start(check)

    @Slot(dict)
    def _finish(self, result: dict[str, Any]) -> None:
        session = self.current()
        client = result["client"]
        if (
            not session
            or session.generation != result["activation"]
            or self.pending.get(client) != result["serial"]
        ):
            return
        auth = session.authority
        with auth.lock:
            grant = auth.sessions.get(result["sid"])
            if not grant or grant.client != client:
                return
            self.errors.discard(client)
            key = self._key(client)
            if result.get("failed"):
                self.errors.add(client)
            elif result["folder"]:
                path, identity = result["path"], result["identity"]
                self.settings.setValue(key, json.dumps([path, *identity]))
                auth.media.set_parent(
                    client, ApprovedParent(Path(path), (identity[0], identity[1]))
                )
            else:
                self.settings.remove(key)
                auth.media.set_parent(client, None)
        self.changed.emit()
