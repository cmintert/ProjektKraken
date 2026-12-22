"""Observations are neither session grants nor a source of identity."""

import asyncio

import pytest

from src.core.mcp_access import failure
from src.services import mcp_connections as connections
from src.services.mcp_authority import principal
from src.services.mcp_session import McpSession


def test_observations_and_grants_are_separate(monkeypatch):
    session = McpSession(
        {},
        lambda req: session.complete(
            dict(request_id=req["request_id"], result=dict(status="OK", data={}))
        ),
    )
    client, sid = "a" * 64, "b" * 64
    identity = principal.set((client, sid))
    info = connections.Relay("identified", 1)
    token = connections.relay.set(info)
    try:
        result = asyncio.run(session.call("get_capabilities", {}))
    finally:
        connections.relay.reset(token)
        principal.reset(identity)
    assert result["data"]["connection"]["identity"] == "identified"
    assert not session.authority.sessions
    session.authority.request(client, sid, "reviewed", ["create"])
    registry = session.connections
    assert registry.snapshot(session.authority.rows())[0]["pending"]
    session.authority.decide(sid, "allow", 0)
    registry.observe(client, "c" * 64, info)
    registry.observe("", "", connections.Relay())
    rows = registry.snapshot(session.authority.rows())
    assert [r["mode"] for r in rows] == ["read", "read", "reviewed"]
    assert sid not in repr(rows)
    registry.disconnect("c" * 64, info)
    monkeypatch.setattr(connections, "_IDLE_SECONDS", 0)
    assert all(r["stale"] for r in registry.snapshot({}))
    assert session.authority.describe(client, sid)["mode"] == "reviewed"
    session.revoke()
    assert registry.snapshot({}) == []


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("anonymous", "CONFIGURE_CONNECTOR_PROFILE"),
        ("conflict", "PROFILE_CONFLICT"),
        ("invalid", "PROFILE_INVALID"),
        ("keyring_unavailable", "KEYRING_UNAVAILABLE"),
        ("rejected", "IDENTITY_REJECTED"),
    ],
)
def test_actionable_recovery(state, expected):
    def deny(request):
        session.complete(
            dict(
                request_id=request["request_id"],
                result=failure("AUTH_REQUIRED", "CONFIGURE_CONNECTOR_PROFILE"),
            )
        )

    session = McpSession({}, deny)
    token = connections.relay.set(connections.Relay(state, 1))
    try:
        result = asyncio.run(session.call("request_capabilities", {}))
    finally:
        connections.relay.reset(token)
    assert result["reason_code"] == expected
    assert result["suggested_action"] != "check_request"
    assert not session.authority.sessions


def test_no_spoofing_and_bounded_history():
    registry = connections.Connections()
    for i in range(50):
        info = connections.describe_relay(
            {
                b"x-kraken-identity": [b"identified"],
                b"x-kraken-instance": [f"{i:024x}".encode()],
            },
            False,
        )
        assert info.state == "rejected"
        registry.observe("", "", info)
    assert len(registry.snapshot({})) == 32
