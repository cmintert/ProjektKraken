import time

import pytest

from src.commands.mcp_authoring import AuthoringTask
from src.commands.mcp_changes import McpChangesCommand
from src.core.mcp_access import McpFailure
from src.services.command_execution import execute_with_history
from src.services.history_service import HistoryService
from src.services.mcp_authority import Authority


@pytest.mark.parametrize("reason", ["draft", "revoke", "world"])
def test_queued_admission_cancels_before_commit(db_service, qapp, reason):
    from src.core.entities import Entity
    from src.services.mcp_baselines import baseline

    db = db_service
    entity = Entity(name="Original", type="Person")
    db.insert_entity(entity)
    auth = Authority()
    auth.request("client", "sid", "direct", ["modify"])
    auth.decide("sid", "allow", 0)
    task = AuthoringTask(lambda: db, lambda generation: auth)
    ready = []
    task.ready.connect(ready.append)
    data = dict(
        world_id="w",
        title="Rename",
        version=1,
        idempotency_key="k",
        operations=[
            dict(
                operation="update_entity",
                id=entity.id,
                expected_revision=baseline(db, "w", "entity", entity.id)[
                    "expected_revision"
                ],
                name="New",
            )
        ],
    )
    request = dict(
        generation="g",
        world_id="w",
        database=str(db.db_path),
        client="client",
        sid="sid",
        epoch=1,
        deadline=time.monotonic() + 10,
        tool="submit_changeset",
        arguments=dict(mode="commit", changeset=data),
    )
    task.dispatch(request)
    payload = ready.pop()
    command = McpChangesCommand(payload["title"])
    command.restore_base_state(payload["base"])
    if reason == "draft":
        task.drafts.changed(entity.id)
    elif reason == "revoke":
        auth.decide("sid", "revoke", 1)
    else:
        auth.close()
    with pytest.raises(McpFailure):
        execute_with_history(db, HistoryService(db, "w"), command, "execute")
    assert db.get_entity(entity.id).name == "Original"


@pytest.mark.parametrize("mode", ["commit", "propose"])
def test_mode_recovery_and_native_authority(db_service, qapp, mode):
    db = db_service
    auth = Authority()
    auth.request("client", "sid", "direct", ["create"])
    auth.decide("sid", "allow", 0)
    task = AuthoringTask(lambda: db, lambda generation: auth)
    ready = []
    task.ready.connect(ready.append)
    data = dict(
        world_id="w",
        title="Trip",
        version=1,
        idempotency_key="k",
        operations=[
            dict(operation="create_entity", temp_id="a", name="A", type="Person")
        ],
    )
    request = dict(
        generation="g",
        world_id="w",
        database=str(db.db_path),
        client="client",
        sid="sid",
        epoch=1,
        deadline=time.monotonic() + 10,
        tool="submit_changeset",
        arguments=dict(mode=mode, changeset=data),
    )
    response = task.dispatch(request)
    assert not db.get_all_entities()
    if mode == "propose":
        assert response["outcome"] == "proposed" and not ready
        auth.close()
        task.dispatch(dict(request, native="apply", revision=1, key="k"))
    payload = ready.pop()
    command = McpChangesCommand(payload["title"])
    command.restore_base_state(payload["base"])
    result = execute_with_history(db, HistoryService(db, "w"), command, "execute")
    assert result.success and len(db.get_all_entities()) == 1
    auth = Authority()
    auth.request("client", "sid", "direct", ["create"])
    auth.decide("sid", "allow", 0)
    assert task.dispatch(request) == result.data["receipt"]
    auth.sessions["sid"].last_call = 0
    data["title"] = "changed"
    with pytest.raises(McpFailure, match="CONFLICT"):
        task.dispatch(request)
