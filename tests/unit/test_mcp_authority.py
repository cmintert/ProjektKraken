import pytest

from src.core.mcp_access import AccessPolicy, McpFailure
from src.services.mcp_authority import _MAX_SESSIONS, Authority, authenticate

CLIENT, SID = authenticate(b"a" * 64 + b"." + b"b" * 64)


def refused(authority, *args):
    with pytest.raises(McpFailure) as error:
        authority.check(*args)
    return error.value.reason_code


def test_one_policy_covers_every_identified_assistant():
    a = Authority("reviewed", ["create"])
    same, other = authenticate(b"a" * 64 + b"." + b"c" * 64)
    assert same == CLIENT and other != SID
    for client, sid in [(CLIENT, SID), (CLIENT, other), ("someone", "else")]:
        a.check(sid, a.admit(client, sid), "propose", {"create"})
    assert refused(a, SID, 1, "commit", {"create"}) == "NOT_ALLOWED_IN_SETTINGS"
    assert refused(a, SID, 1, "propose", {"modify"}) == "NOT_ALLOWED_IN_SETTINGS"
    assert refused(a, "unknown", 1, "propose", {"create"}) == "ACCESS_CHANGED"
    assert refused(Authority(), SID, 1, "propose", set()) == "NOT_ALLOWED_IN_SETTINGS"


def test_unidentified_connector_never_gains_editing():
    a = Authority("direct", ["create", "modify", "media"])
    assert a.admit("", "") == 0 and not a.sessions
    access = a.describe("", "")
    assert access["mode"] == "read" and not access["groups"]
    assert access["restriction"] == "CONFIGURE_CONNECTOR_PROFILE"
    assert refused(a, "", 0, "commit", {"create"}) == "CONFIGURE_CONNECTOR_PROFILE"


def test_only_narrowing_invalidates_admitted_work():
    a = Authority("reviewed", ["create"])
    epoch = a.admit(CLIENT, SID)
    a.set_policy("direct", ["create", "modify"])
    a.check(SID, epoch, "commit", {"create", "modify"})
    a.set_policy("direct", ["create"])
    assert refused(a, SID, epoch, "commit", {"create"}) == "ACCESS_CHANGED"
    # Switching off and on again must not revive work from before.
    epoch = a.admit(CLIENT, SID)
    a.set_policy("read", [])
    a.set_policy("direct", ["create"])
    assert refused(a, SID, epoch, "commit", {"create"}) == "ACCESS_CHANGED"
    assert a.admit(CLIENT, SID) != epoch


def test_reconnect_and_close_end_earlier_work():
    a = Authority("direct", ["create"])
    epoch = a.admit(CLIENT, SID)
    a.disconnect(SID)
    assert a.admit(CLIENT, SID) != epoch
    assert refused(a, SID, epoch, "commit", {"create"}) == "ACCESS_CHANGED"
    a.close()
    assert a.admit(CLIENT, SID) == 0


def test_idle_processes_do_not_block_new_assistants():
    a = Authority("direct", ["create"])
    for number in range(_MAX_SESSIONS):
        a.admit("client", f"sid{number}")
    a.admit("client", "sid0")
    assert a.admit("client", "new")
    assert len(a.sessions) == _MAX_SESSIONS
    assert "sid0" in a.sessions and "sid1" not in a.sessions


@pytest.mark.parametrize(
    "data", [None, [], "yes", {}, {"enabled": 1, "groups": "create", "scopes": 5}]
)
def test_malformed_policy_stays_off(data):
    assert AccessPolicy.from_dict(data) == AccessPolicy()


def test_policy_round_trip_and_effective_mode():
    policy = AccessPolicy(True, ("maps",), ("create", "media"), True)
    assert AccessPolicy.from_dict(policy.to_dict()) == policy
    assert policy.mode == "reviewed"
    assert AccessPolicy(True, groups=("media",)).mode == "direct"
    assert AccessPolicy(True, review=True).mode == "read"
    unknown = AccessPolicy.from_dict({"groups": ["create", "admin"], "scopes": ["x"]})
    assert unknown.groups == ("create",) and not unknown.scopes
