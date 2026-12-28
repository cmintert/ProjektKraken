"""Apply the user's access policy to assistants in one sharing activation."""

import hashlib
import re
import threading
import time
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from src.core.mcp_access import AUTHORING_GROUPS, McpFailure, permitted_operations
from src.services.mcp_media import MediaQueue
from src.services.mcp_uploads import Upload

_MAX_SESSIONS = 32
_CALL_INTERVAL = 0.2

principal: ContextVar[tuple[str, str]] = ContextVar("mcp_principal", default=("", ""))


def authenticate(header: bytes) -> tuple[str, str]:
    """Proof of possession of independent profile and process secrets."""
    if not re.fullmatch(rb"[0-9a-f]{64}\.[0-9a-f]{64}", header):
        return "", ""
    return hashlib.sha256(header[:64]).hexdigest(), hashlib.sha256(header).hexdigest()


@dataclass
class Caller:
    """Track one connected assistant process and its invalidation epoch."""

    client: str
    epoch: int
    last_call: float = 0
    last_validation: float = 0
    last_status: float = 0


class Authority:
    """Apply one access policy to every identified assistant in an activation."""

    def __init__(self, mode: str = "read", groups: Iterable[str] = ()) -> None:
        """Start with the given policy and no connected assistants."""
        self.lock = threading.RLock()
        self.sessions: dict[str, Caller] = {}
        self.active = True
        self.media = MediaQueue()
        self.mode = "read"
        self.groups: tuple[str, ...] = ()
        self._serial = 0
        self.set_policy(mode, groups)

    def _next(self) -> int:
        self._serial += 1
        return self._serial

    def set_policy(self, mode: str, groups: Iterable[str]) -> None:
        """Replace access for everyone. Only narrowing invalidates admitted work."""
        allowed = tuple(sorted(set(groups)))
        if mode not in ("read", "reviewed", "direct") or set(allowed).difference(
            AUTHORING_GROUPS
        ):
            raise ValueError("Unknown access policy")
        if mode == "read" or not allowed:
            mode, allowed = "read", ()
        with self.lock:
            narrowed = bool(set(self.groups).difference(allowed)) or (
                self.mode == "direct" and mode != "direct"
            )
            self.mode, self.groups = mode, allowed
            if not narrowed:
                return
            if "media" not in allowed:
                self.media.purge()
            if mode == "read":
                self.sessions.clear()
            for sid, caller in self.sessions.items():
                previous, caller.epoch = caller.epoch, self._next()
                self.media.rebind((caller.client, sid, previous), caller.epoch)

    def admit(self, client: str, sid: str) -> int:
        """Bind an identified assistant to current access. Zero means read only."""
        with self.lock:
            if not client or not sid or not self.active or self.mode == "read":
                return 0
            caller = self.sessions.get(sid)
            if caller is None:
                if len(self.sessions) >= _MAX_SESSIONS:
                    # Access has no time limit, so drop the longest idle process.
                    self.disconnect(next(iter(self.sessions)))
                caller = Caller(client, self._next())
            elif caller.client != client:
                return 0
            else:
                del self.sessions[sid]
            self.sessions[sid] = caller
            return caller.epoch

    def disconnect(self, sid: str) -> None:
        """Invalidate work from an assistant process that has ended."""
        with self.lock:
            self.sessions.pop(sid, None)
            self.media.purge(sid)

    def close(self) -> None:
        """Invalidate all queued work."""
        with self.lock:
            self.active = False
            self.sessions.clear()
            self.media.purge()

    def describe(self, client: str, sid: str) -> dict[str, Any]:
        """Return public fingerprints and effective permissions."""
        with self.lock:
            mode = self.mode if client else "read"
            groups = self.groups if client else ()
            caller = self.sessions.get(sid)
            restriction = {
                "read": "NOT_ALLOWED_IN_SETTINGS",
                "reviewed": "REVIEW_REQUIRED",
            }.get(mode)
            return dict(
                client=client[:12],
                session=sid[:12],
                mode=mode,
                groups=list(groups),
                epoch=caller.epoch if caller else 0,
                can_propose=mode != "read",
                can_commit=mode == "direct",
                operations=permitted_operations(groups),
                restriction=restriction if client else "CONFIGURE_CONNECTOR_PROFILE",
            )

    def open_upload(self, key: str, token: str) -> Upload:
        """Require current image access as well as the upload's own token."""
        with self.lock:
            job, upload = self.media.find_upload(key, token)
            self.check(job.owner[1], job.owner[2], "propose", {"media"})
            return upload

    def finish_upload(self, key: str, token: str) -> None:
        """Verify the content first, then recheck access before staging it."""
        self.open_upload(key, token)
        job, upload = self.media.find_upload(key, token)
        if job.state == "uploading":
            upload.read()
        with self.lock:
            self.open_upload(key, token)
            self.media.stage_upload(key)

    def upload_result(self, key: str, token: str) -> str:
        """Return the staged image, an empty string while waiting, or fail."""
        with self.lock:
            self.open_upload(key, token)
            job, _ = self.media.find_upload(key, token)
            if job.state == "failed":
                raise McpFailure("INVALID_ARGUMENT", job.reason)
            return next(iter(job.images), "")

    def check(
        self, sid: str, epoch: int, mode: str, groups: set[str], *, start: str = ""
    ) -> None:
        """Reject unidentified, disallowed or outdated work."""
        if not sid:
            raise McpFailure("AUTH_REQUIRED", "CONFIGURE_CONNECTOR_PROFILE")
        with self.lock:
            if (
                self.mode == "read"
                or (mode == "commit" and self.mode != "direct")
                or groups.difference(self.groups)
            ):
                raise McpFailure("PERMISSION_DENIED", "NOT_ALLOWED_IN_SETTINGS")
            g = self.sessions.get(sid)
            if not self.active or not g or g.epoch != epoch:
                raise McpFailure("PERMISSION_DENIED", "ACCESS_CHANGED")
            if start:
                now = time.monotonic()
                # Validation, submission and receipt recovery are a common sequence.
                clock = {
                    "validate_changeset": "last_validation",
                    "get_changeset_status": "last_status",
                }.get(start, "last_call")
                if now - getattr(g, clock) < _CALL_INTERVAL:
                    raise McpFailure("BUSY")
                setattr(g, clock, now)
