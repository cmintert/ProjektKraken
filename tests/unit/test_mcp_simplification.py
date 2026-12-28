"""Regression coverage for access reporting and discovery."""

import asyncio

import pytest

from src.core.mcp_access import McpFailure
from src.services.mcp_authority import Authority, principal
from src.services.mcp_session import McpSession


@pytest.mark.parametrize("mode", ["read", "reviewed", "direct"])
def test_discovery_agrees_even_with_generation_enabled(mode):
    session = McpSession(
        {},
        lambda r: session.complete(
            dict(request_id=r["request_id"], result={"status": "OK", "data": {}})
        ),
        ("generation",),
        mode,
        ("modify",),
    )
    token = principal.set(("c", "s"))
    try:
        for tool in ("get_active_world", "get_world_overview", "get_capabilities"):
            data = asyncio.run(session.call(tool, {}))["data"]
            assert data["read_only"] is (mode == "read")
            assert data["saved_world_writes"] is (mode == "direct")
            assert data["authoring"]["can_propose"] is (mode != "read")
            assert data["authoring"]["can_commit"] is (mode == "direct")
    finally:
        principal.reset(token)


def test_staged_images_survive_until_image_access_ends():
    auth = Authority("direct", ["create", "media"])
    owner = ("c", "s", auth.admit("c", "s"))
    job = auth.media.request(owner, "request_image_selection", {})
    auth.set_policy("reviewed", ["media"])
    # Narrowing gives remaining work a new epoch and carries its images over.
    renewed = ("c", "s", auth.admit("c", "s"))
    assert renewed != owner
    assert (
        auth.media.request(renewed, "get_image_import_status", job)["state"]
        == "selecting"
    )
    auth.set_policy("reviewed", ["create"])
    assert not auth.media.jobs
    with pytest.raises(McpFailure):
        auth.check("s", renewed[2], "propose", {"media"})


def test_recovery_requires_same_proof_token_and_deadline(monkeypatch):
    from src.core.mcp_access import failure
    from src.integrations.mcp import connector

    monkeypatch.setattr(connector, "_interrupted", None)
    monkeypatch.setattr(connector, "_instance", "initial")
    monkeypatch.setattr(
        connector, "profile_header", lambda: {"X-Kraken-Author": "proof"}
    )
    connector._interruption(failure("INVALID_INPUT"), "world", "proof")
    connector._interruption(failure("TIMEOUT"), "world", "proof")
    connector._resume("world")
    assert connector._instance == "initial"
    connector._resume("next")
    assert connector._instance != "initial"
    original = connector._instance
    connector._interruption(failure("TRANSIENT_FAILURE"), "next", "other")
    connector._resume("next")
    assert connector._instance != original
    original = connector._instance
    monkeypatch.setattr(connector, "_RECOVERY_SECONDS", 0)
    connector._interruption(failure("TIMEOUT"), "next", "proof")
    connector._resume("next")
    assert connector._instance != original


def test_errors_keep_original_index_and_omit_private_values(db_service):
    from src.commands.mcp_planning import prepare

    data = dict(
        world_id="w",
        version=1,
        title="Example",
        idempotency_key="k",
        operations=[
            dict(operation="create_relation", temp_id="link"),
            dict(
                operation="create_event",
                name="private",
                temp_id="e",
                lore_date="secret",
            ),
        ],
    )
    with pytest.raises(McpFailure) as error:
        prepare(db_service, "w", data)
    result = error.value.as_result()
    assert result["field"] == "operations[1].lore_date"
    assert "secret" not in repr(result)
    assert not db_service.get_all_events()
