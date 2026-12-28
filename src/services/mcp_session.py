"""Thread-safe request ownership and revocation without Qt or transport coupling."""

import asyncio
import concurrent.futures
import logging
import secrets
import threading
import time
from collections.abc import Callable
from typing import Any

from src.core.mcp_access import (
    DEADLINE_SECONDS,
    MAX_PENDING,
    MEDIA_TOOLS,
    TOOLS,
    failure,
)
from src.services.mcp_authority import Authority, principal
from src.services.mcp_connections import Connections, relay

logger = logging.getLogger(__name__)


def _concerns_media(tool: str, arguments: dict[str, Any]) -> bool:
    if tool in MEDIA_TOOLS:
        return True
    changeset = arguments.get("changeset")
    operations = changeset.get("operations") if isinstance(changeset, dict) else None
    return isinstance(operations, list) and any(
        isinstance(item, dict)
        and item.get("operation") in ("attach_image", "create_map")
        for item in operations
    )


class McpSession:
    """Own one revocable capability and bounded request futures."""

    def __init__(
        self,
        world: dict[str, str],
        dispatch: Callable[[dict[str, Any]], None],
        scopes: tuple[str, ...] = (),
        mode: str = "read",
        groups: tuple[str, ...] = (),
    ) -> None:
        """Capture immutable world context and the access policy in force."""
        self.authority = Authority(mode, groups, scopes)
        self.connections = Connections()
        self.disconnected = threading.Event()
        self.world = dict(world)
        self.scopes = tuple(scopes)
        self.generation = secrets.token_urlsafe(24)
        self.token = secrets.token_urlsafe(32)
        self._dispatch = dispatch
        self._lock = threading.RLock()
        self._active = True
        self._revoked_result = failure("UNAVAILABLE", "SESSION_ENDED")
        self._pending: dict[
            str, tuple[float, concurrent.futures.Future[dict[str, Any]]]
        ] = {}

    @property
    def active(self) -> bool:
        """Return current authorization independently of network connection state."""
        with self._lock:
            return self._active

    def expired(self, identifier: str) -> bool:
        """Let SQL and worker boundaries check cancellation without GUI access."""
        with self._lock:
            entry = self._pending.get(identifier)
            return not self._active or entry is None or time.monotonic() >= entry[0]

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Await a queued read without blocking either the GUI or network loop."""
        result = await self._call(tool, arguments)
        if _concerns_media(tool, arguments):
            # Fixed codes only: arguments and results may hold paths or tokens.
            logger.info(
                "MCP media call tool=%s status=%s code=%s reason=%s",
                tool,
                result.get("status"),
                result.get("code", "-"),
                result.get("reason_code", "-"),
            )
        return result

    async def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if not self._active:
                return dict(self._revoked_result)
            if tool not in TOOLS:
                return failure("INVALID_TOOL")
            if len(self._pending) >= MAX_PENDING:
                return failure("BUSY")
            identifier = secrets.token_urlsafe(18)
            future: concurrent.futures.Future[dict[str, Any]] = (
                concurrent.futures.Future()
            )
            self._pending[identifier] = (time.monotonic() + DEADLINE_SECONDS, future)
            client, sid = principal.get()
            info = relay.get()
            self.connections.observe(client, sid, info)
            request = {
                "deadline": self._pending[identifier][0],
                "client": client,
                "sid": sid,
                "epoch": self.authority.admit(client, sid),
                **self.world,
                "generation": self.generation,
                "request_id": identifier,
                "tool": tool,
                "arguments": arguments,
                "scopes": list(self.scopes),
            }
        try:
            self._dispatch(request)
            result = await asyncio.wait_for(
                asyncio.wrap_future(future), DEADLINE_SECONDS
            )
            profile_error = {
                "conflict": "PROFILE_CONFLICT",
                "invalid": "PROFILE_INVALID",
                "keyring_unavailable": "KEYRING_UNAVAILABLE",
                "rejected": "IDENTITY_REJECTED",
            }.get(info.state, "CONFIGURE_CONNECTOR_PROFILE")
            if result.get("reason_code") == "CONFIGURE_CONNECTOR_PROFILE":
                return failure("AUTH_REQUIRED", profile_error)
            data = result.get("data")
            if isinstance(data, dict) and tool in {
                "get_active_world",
                "get_world_overview",
                "get_capabilities",
            }:
                access = self.authority.describe(client, sid)
                if not client:
                    access["restriction"] = profile_error
                data.update(
                    authoring=access,
                    saved_world_writes=access["can_commit"],
                    read_only=not access["can_propose"],
                )
                if tool == "get_capabilities":
                    from src.services.mcp_media import LIMITS

                    data["media_import"] = dict(
                        LIMITS,
                        transfer_state=self.authority.media.inbox.status(client, sid)
                        if "media" in access["groups"]
                        else "media_permission_required",
                    )
                    data["connection"] = info.public()
            return result
        except TimeoutError:
            return failure("TIMEOUT")
        finally:
            with self._lock:
                self._pending.pop(identifier, None)

    def complete(self, response: dict[str, Any]) -> None:
        """Deliver only a still-authorized result; late completions are discarded."""
        identifier = response["request_id"]
        with self._lock:
            entry = self._pending.get(identifier)
            if entry is None or entry[1].done():
                return
            result = response["result"]
            if not self._active:
                result = dict(self._revoked_result)
            elif self.expired(identifier):
                result = failure("TIMEOUT")
            entry[1].set_result(result)

    def revoke(self, reason: str = "SESSION_ENDED") -> None:
        """Close admission first and release all awaiting callers without data."""
        with self._lock:
            if not self._active:
                return
            self.authority.close()
            self.connections.clear()
            self._active = False
            self._revoked_result = failure(
                "WORLD_CHANGED" if reason == "WORLD_CHANGED" else "UNAVAILABLE", reason
            )
            for _, future in self._pending.values():
                if not future.done():
                    future.set_result(dict(self._revoked_result))
            self._pending.clear()
