import time

import pytest

from src.commands.mcp_changes import McpChangesCommand
from src.commands.mcp_planning import prepare
from src.services.command_execution import execute_with_history
from src.services.history_service import HistoryService
from src.services.repositories.mcp_changes import Changes


def issue(db, check):
    data = dict(
        world_id="w",
        title="Trip",
        version=1,
        idempotency_key="k",
        operations=[
            dict(operation="create_entity", temp_id="a", name="A", type="Person"),
            dict(operation="create_event", temp_id="b", name="B", lore_date=1),
            dict(
                operation="create_relation",
                temp_id="c",
                source=dict(kind="entity", temp_id="a"),
                target=dict(kind="event", temp_id="b"),
                rel_type="joined",
            ),
        ],
    )
    ids = prepare(db, "w", data).ids
    command = McpChangesCommand("MCP Trip")
    command.issue(
        db,
        dict(client="client", key="k", changeset=data, ids=ids, revision=0),
        check,
        time.monotonic() + 10,
    )
    return command, ids


def test_receipt_history_roundtrip(db_service):
    db = db_service
    history = HistoryService(db, "w")
    from src.commands.registry import get_command_types

    for name, cls in get_command_types().items():
        history.register_command_type(name, cls)
    command, ids = issue(db, lambda: None)
    result = execute_with_history(db, history, command, "execute")
    assert result.success, result.message
    store = Changes(db.require_connection(), "w")
    receipt = store.latest("client", "k")
    assert receipt["transaction_id"] == command.command_id and db.get_relation(ids["c"])
    assert len(history.load_stacks()["undo"]) == 1
    restored = McpChangesCommand.from_dict(command.to_dict())
    restored.restore_base_state(command.base_state_dict())
    assert execute_with_history(db, history, restored, "undo").success
    assert not db.get_entity(ids["a"]) and not db.get_event(ids["b"])
    assert execute_with_history(db, history, restored, "redo").success
    assert db.get_relation(ids["c"]) and store.latest("client", "k") == receipt


def test_revocation_after_staging_rolls_back_everything(db_service):
    db = db_service
    history = HistoryService(db, "w")
    calls = []

    def check():
        if calls:
            raise ValueError("revoked")
        calls.append(True)

    command, ids = issue(db, check)
    with pytest.raises(ValueError, match="revoked"):
        execute_with_history(db, history, command, "execute")
    assert not db.get_entity(ids["a"]) and not db.get_relation(ids["c"])
    assert not Changes(db.require_connection(), "w").latest("client", "k")
    assert not history.load_stacks()["undo"]
