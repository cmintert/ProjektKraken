import pytest

from src.core.mcp_access import McpFailure
from src.services.mcp_authority import Authority, authenticate


def test_native_decision_bound_to_process_world_and_epoch():
    a = Authority()
    client, sid = authenticate(b"a" * 64 + b"." + b"b" * 64)
    same, other = authenticate(b"a" * 64 + b"." + b"c" * 64)
    assert same == client and other != sid
    a.request(client, sid, "reviewed", ["create"])
    with pytest.raises(McpFailure):
        a.check(sid, 0, "propose", {"create"})
    a.decide(sid, "allow", 0)
    a.check(sid, 1, "propose", {"create"})
    for authority, key, mode, group in [
        (a, other, "propose", "create"),
        (a, sid, "commit", "create"),
        (a, sid, "propose", "modify"),
        (Authority(), sid, "propose", "create"),
    ]:
        with pytest.raises(McpFailure):
            authority.check(key, 1, mode, {group})
    a.decide(sid, "revoke", 1)
    with pytest.raises(McpFailure):
        a.check(sid, 1, "propose", {"create"})


def test_request_denial_throttle_and_stop():
    a = Authority()
    with pytest.raises(McpFailure):
        a.request("", "", "direct", ["create"])
    a.request("a", "b", "direct", ["modify"])
    a.decide("b", "deny", 0)
    with pytest.raises(McpFailure):
        a.request("a", "b", "direct", ["modify"])
    a.close()
    assert not a.rows()
