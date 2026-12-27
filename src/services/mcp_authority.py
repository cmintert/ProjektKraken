"""One sharing activation owns all grants. No grant is serialised."""

import hashlib
import re
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from src.core.mcp_access import McpFailure, permitted_operations
from src.services.mcp_media import MediaQueue
from src.services.mcp_uploads import Upload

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
    decision: int = 0
    denied_until: float = 0
    epoch: int = 0
    last_call: float = 0
    last_validation: float = 0
    last_status: float = 0

    def approval_groups(self) -> tuple[str, ...]:
        """Offer images with new authoring access, preserving later opt-outs."""
        if not self.pending:
            return self.groups
        _, requested = self.pending
        if self.mode == "read" or "media" in self.groups:
            return tuple(sorted({*requested, "media"}))
        return requested


def restriction(client: str, grant: Grant) -> str | None:
    """Explain the remaining restriction on direct authoring."""
    if not client:
        return "CONFIGURE_CONNECTOR_PROFILE"
    if grant.mode == "read":
        return "REQUEST_PENDING" if grant.pending else "REQUEST_CAPABILITIES"
    return "REVIEW_REQUIRED" if grant.mode == "reviewed" else None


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
            if grant.client != client:
                raise McpFailure("AUTH_REQUIRED")
            requested = set(groups)
            if grant.mode == mode:
                requested.update(grant.groups)
                if requested == set(grant.groups):
                    return
            target = (mode, tuple(sorted(requested)))
            if grant.pending == target:
                return
            if grant.pending or time.monotonic() < grant.denied_until:
                raise McpFailure("BUSY", "REQUEST_ALREADY_SENT")
            grant.pending = target

    def decide(self, sid: str, action: str, epoch: int) -> None:
        """Apply the visible native decision exactly once."""
        with self.lock:
            grant = self.sessions.get(sid)
            if not grant or epoch != grant.decision:
                return
            if action == "revoke":
                self._apply(sid, grant, "read", ())
            elif action == "allow" and grant.pending:
                self._apply(sid, grant, grant.pending[0], grant.approval_groups())
            elif action == "deny" and grant.pending:
                grant.pending = None
                grant.decision += 1
                grant.denied_until = time.monotonic() + _PROMPT_INTERVAL

    def configure(self, sid: str, decision: int, mode: str, groups: list[str]) -> None:
        """Replace access only from an explicit native preset confirmation."""
        with self.lock:
            grant = self.sessions.get(sid)
            if not grant or decision != grant.decision:
                return
            if (
                mode not in ("reviewed", "direct")
                or not groups
                or set(groups) - {"create", "modify", "media"}
            ):
                return
            self._apply(sid, grant, mode, tuple(sorted(set(groups))))

    def _apply(
        self, sid: str, grant: Grant, mode: str, groups: tuple[str, ...]
    ) -> None:
        grant.pending = None
        grant.decision += 1
        if mode == "read":
            grant.denied_until = time.monotonic() + _PROMPT_INTERVAL
        if (mode, groups) == (grant.mode, grant.groups):
            return
        if mode == grant.mode and "media" in grant.groups and "media" in groups:
            self.media.rebind((grant.client, sid, grant.epoch), grant.decision)
        else:
            self.media.purge(sid)
        grant.mode, grant.groups = mode, groups
        grant.epoch = grant.decision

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
                decision=g.decision,
                can_propose=g.mode != "read",
                can_commit=g.mode == "direct",
                operations=permitted_operations(g.groups),
                restriction=restriction(client, g),
            )

    def open_upload(self, key: str, token: str) -> Upload:
        """Require a current media grant as well as the upload's own token."""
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

    def rows(self) -> dict[str, dict[str, Any]]:
        """Snapshot active requests for native controls."""
        with self.lock:
            return {
                sid: {
                    **self.describe(g.client, sid),
                    "approval_groups": list(g.approval_groups()),
                }
                for sid, g in self.sessions.items()
            }

    def check(
        self, sid: str, epoch: int, mode: str, groups: set[str], *, start: str = ""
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
                # Validation, submission and receipt recovery are a common sequence.
                clock = {
                    "validate_changeset": "last_validation",
                    "get_changeset_status": "last_status",
                }.get(start, "last_call")
                if now - getattr(g, clock) < _CALL_INTERVAL:
                    raise McpFailure("BUSY")
                setattr(g, clock, now)
