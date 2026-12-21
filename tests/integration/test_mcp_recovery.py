"""Check both sides of the actual SQLite commit with abrupt process exits."""

import os
import subprocess
import sys
import time

import pytest

from src.commands.mcp_changes import McpChangesCommand
from src.commands.mcp_planning import prepare
from src.commands.registry import get_command_types
from src.services.command_execution import execute_with_history
from src.services.db_service import DatabaseService
from src.services.history_service import HistoryService
from src.services.repositories.mcp_changes import Changes


def _process(path, when):
    db = DatabaseService(path)
    db.connect()
    history = HistoryService(db, "world")
    data = dict(
        world_id="world",
        title="Test",
        version=1,
        idempotency_key="k",
        operations=[
            dict(operation="create_entity", name="A", type="Person", temp_id="a")
        ],
    )
    ids = prepare(db, "world", data).ids
    cmd = McpChangesCommand("Crash recovery")
    calls = []

    def check():
        if calls and when == "before":
            os._exit(41)
        calls.append(True)

    cmd.issue(
        db,
        dict(client="client", key="k", changeset=data, ids=ids, revision=0),
        check,
        time.monotonic() + 10,
    )
    assert execute_with_history(db, history, cmd, "execute").success
    os._exit(42)


@pytest.mark.parametrize(("when", "expected"), [("before", 41), ("after", 42)])
def test_abrupt_exit_keeps_receipt_lore_and_history_in_sync(tmp_path, when, expected):
    path = str(tmp_path / "crash.kraken")
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            "import runpy,sys; runpy.run_path(sys.argv[1])['_process'](*sys.argv[2:])",
            __file__,
            path,
            when,
        ],
        timeout=30,
        check=False,
    )
    assert process.returncode == expected
    db = DatabaseService(path)
    db.connect()
    try:
        history = HistoryService(db, "world")
        for name, cls in get_command_types().items():
            history.register_command_type(name, cls)
        receipt = Changes(db.require_connection(), "world").latest("client", "k")
        undo = history.load_stacks()["undo"]
        if when == "before":
            assert not receipt and not undo and not db.get_all_entities()
        else:
            assert (
                len(undo) == 1
                and receipt["transaction_id"] == undo[0]["base"]["command_id"]
            )
            assert db.get_entity(receipt["ids"]["a"]).name == "A"
            cmd = McpChangesCommand.from_dict(undo[0]["data"])
            cmd.restore_base_state(undo[0]["base"])
            assert execute_with_history(db, history, cmd, "undo").success
            assert not db.get_all_entities()
    finally:
        db.close()
