"""One sharing activation owns all grants. No grant is serialised."""

import hashlib
import re
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from src.core.mcp_access import McpFailure
from src.services.mcp_media import MediaQueue

_MAX_SESSIONS = 32
_PROMPT_INTERVAL = 30
_CALL_INTERVAL = 0.2

principal: ContextVar[tuple[str, str]] = ContextVar("mcp_principal", default=("", ""))


def authenticate(header: bytes) -> tuple[str, str]:
    """Proof of possession of independent profile and process secrets."""
    if not re.fullmatch(rb"[0-9a-f]{64}\.[0-9a-f]{64}", header):
        return "", ""
    return hashlib.sha256(header[:64]).hexdigest(), hashlib.sha256(header).hexdigest()


@dataclass
class Grant:
    """Hold a native decision and its invalidation epoch."""

    client: str
    mode: str = "read"
    groups: tuple[str, ...] = ()
    pending: tuple[str, tuple[str, ...]] | None = None
    requested: float = 0
    epoch: int = 0
    last_call: float = 0


class Authority:
    """Keep decisions local to one sharing generation."""

    def __init__(self) -> None:
        """Start without authoring permissions."""
        self.lock = threading.RLock()
        self.sessions: dict[str, Grant] = {}
        self.active = True
        self.media = MediaQueue()

    def disconnect(self, sid: str) -> None:
        """Invalidate the process grant before accepting another request."""
        with self.lock:
            self.sessions.pop(sid, None)
            self.media.purge(sid)

    def close(self) -> None:
        """Invalidate all queued work."""
        with self.lock:
            self.active = False
            self.sessions.clear()
            self.media.purge()

    def request(self, client: str, sid: str, mode: str, groups: list[str]) -> None:
        """Queue a bounded request for human review."""
        if not client or not sid:
            raise McpFailure("AUTH_REQUIRED", "CONFIGURE_CONNECTOR_PROFILE")
        if (
            mode not in ("reviewed", "direct")
            or not groups
            or set(groups) - {"create", "modify", "media"}
        ):
            raise McpFailure("INVALID_ARGUMENT")
        with self.lock:
            if not self.active or (
                sid not in self.sessions and len(self.sessions) >= _MAX_SESSIONS
            ):
                raise McpFailure("BUSY")
            grant = self.sessions.setdefault(sid, Grant(client))
            now = time.monotonic()
            if grant.pending or (
                grant.requested and now - grant.requested < _PROMPT_INTERVAL
            ):
                raise McpFailure("BUSY", "REQUEST_ALREADY_SENT")
            grant.requested = now
            grant.pending = (mode, tuple(sorted(set(groups))))

    def decide(self, sid: str, action: str, epoch: int) -> None:
        """Apply the visible native decision exactly once."""
        with self.lock:
            grant = self.sessions.get(sid)
            if not grant or epoch != grant.epoch:
                return
            if action == "allow" and grant.pending:
                grant.mode, grant.groups = grant.pending
            elif action == "revoke":
                grant.mode, grant.groups = "read", ()
            grant.pending = None
            grant.epoch += 1
            self.media.purge(sid)

    def describe(self, client: str, sid: str) -> dict[str, Any]:
        """Return public fingerprints and effective permissions."""
        with self.lock:
            g = self.sessions.get(sid, Grant(client))
            return dict(
                client=client[:12],
                session=sid[:12],
                mode=g.mode,
                groups=list(g.groups),
                pending=g.pending,
                epoch=g.epoch,
            )

    def rows(self) -> dict[str, dict[str, Any]]:
        """Snapshot active requests for native controls."""
        with self.lock:
            return {
                sid: self.describe(g.client, sid) for sid, g in self.sessions.items()
            }

    def check(
        self, sid: str, epoch: int, mode: str, groups: set[str], *, start: bool = False
    ) -> None:
        """Reject stale or insufficient authority."""
        with self.lock:
            g = self.sessions.get(sid)
            if (
                not self.active
                or not g
                or g.epoch != epoch
                or g.mode == "read"
                or (mode == "commit" and g.mode != "direct")
                or groups.difference(g.groups)
            ):
                raise McpFailure("PERMISSION_DENIED", "REQUEST_CAPABILITIES")
            if start:
                now = time.monotonic()
                if now - g.last_call < _CALL_INTERVAL:
                    raise McpFailure("BUSY")
                g.last_call = now
