"""Bounded observations for one sharing activation, independent of grants."""

import re
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

_LIMIT = 32
_IDLE_SECONDS = 120
_STATES = {"anonymous", "invalid", "conflict", "keyring_unavailable", "rejected"}


@dataclass(frozen=True)
class Relay:
    """Whitelisted diagnostic hints never confer an identity or grant."""

    state: str = "anonymous"
    version: int = 0
    instance: str = ""

    def public(self) -> dict[str, Any]:
        """Expose only the calling connector's diagnostic result."""
        return dict(
            identity=self.state,
            relay_version=self.version,
            authoring_protocol=self.version == 1,
        )


relay: ContextVar[Relay] = ContextVar("kraken_relay", default=Relay())


def describe_relay(headers: dict[bytes, list[bytes]], identified: bool) -> Relay:
    """Trust only the separately validated principal for positive identification."""
    state = headers.get(b"x-kraken-identity", [b"anonymous"])[0].decode(
        "ascii", "replace"
    )
    if identified:
        state = "identified"
    elif b"x-kraken-author" in headers or state not in _STATES:
        state = "rejected"
    instance = headers.get(b"x-kraken-instance", [b""])[0]
    version = int(headers.get(b"x-kraken-relay") == [b"1"])
    return Relay(
        state,
        version,
        instance.decode() if re.fullmatch(b"[a-f0-9]{24}", instance) else "",
    )


class Connections:
    """Track recent tool calls without allocating permission slots."""

    def __init__(self) -> None:
        """Create a registry scoped to a single world and sharing activation."""
        self._lock = threading.Lock()
        self._seen: dict[str, tuple[float, str, str, Relay]] = {}

    @staticmethod
    def _key(sid: str, info: Relay) -> str:
        return sid or "anonymous:" + info.instance

    def observe(self, client: str, sid: str, info: Relay) -> None:
        """Record one observation per process, coalescing anonymous legacy reads."""
        with self._lock:
            key = self._key(sid, info)
            self._seen.pop(key, None)
            self._seen[key] = (time.monotonic(), client, sid, info)
            if len(self._seen) > _LIMIT:
                del self._seen[next(iter(self._seen))]

    def disconnect(self, sid: str, info: Relay) -> None:
        """Drop a disconnected relay without disturbing another session."""
        with self._lock:
            self._seen.pop(self._key(sid, info), None)

    def clear(self) -> None:
        """Forget all activity on revocation."""
        with self._lock:
            self._seen.clear()

    def snapshot(self, grants: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """Join current decisions by full session ID and return only public codes."""
        with self._lock:
            items = list(reversed(self._seen.values()))
        rows = []
        for seen, client, sid, info in items:
            grant = grants.get(sid, {})
            age = int(time.monotonic() - seen)
            rows.append(
                dict(
                    **info.public(),
                    client=client[:12],
                    session=sid[:12],
                    age=age,
                    stale=age >= _IDLE_SECONDS,
                    mode=grant.get("mode", "read"),
                    pending=bool(grant.get("pending")),
                    groups=list(grant.get("groups", [])),
                )
            )
        return rows
