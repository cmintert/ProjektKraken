import time

import pytest

from src.commands.mcp_changes import McpChangesCommand
from src.commands.mcp_planning import prepare
from src.core.events import Event
from src.services.command_execution import execute_with_history
from src.services.history_service import HistoryService
from src.services.repositories.event_repository import _authored_attributes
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


def _check_effects(result, db, ids):
    assert result.success, result.message
    assert result.data["select_after_apply"] is False
    assert result.data["refresh_editor_relations"]
    expected = {
        ("entity", ids["a"]): db.get_entity(ids["a"]),
        ("event", ids["b"]): db.get_event(ids["b"]),
    }
    effects = result.data["lore_effects"]
    assert len(effects) == len(expected)
    for effect in effects:
        item = expected.pop((effect["object_type"], effect["object_id"]))
        assert effect["operation"] == ("upsert" if item else "delete")
        snapshot = effect["snapshot"]
        if isinstance(item, Event):
            # The timeline also receives a rendering projection excluded from storage.
            event = Event.from_dict(snapshot)
            snapshot = {**snapshot, "attributes": _authored_attributes(event)}
        assert snapshot == (item.to_dict() if item else None)


def test_receipt_history_roundtrip(db_service):
    db = db_service
    history = HistoryService(db, "w")
    from src.commands.registry import get_command_types

    for name, cls in get_command_types().items():
        history.register_command_type(name, cls)
    command, ids = issue(db, lambda: None)
    result = execute_with_history(db, history, command, "execute")
    _check_effects(result, db, ids)
    event = next(e for e in result.data["lore_effects"] if e["object_type"] == "event")
    assert event["snapshot"]["attributes"]["_temporal_v2"]["projection"]
    store = Changes(db.require_connection(), "w")
    receipt = store.latest("client", "k")
    assert receipt["transaction_id"] == command.command_id and db.get_relation(ids["c"])
    assert len(history.load_stacks()["undo"]) == 1
    restored = McpChangesCommand.from_dict(command.to_dict())
    restored.restore_base_state(command.base_state_dict())
    _check_effects(execute_with_history(db, history, restored, "undo"), db, ids)
    assert not db.get_entity(ids["a"]) and not db.get_event(ids["b"])
    _check_effects(execute_with_history(db, history, restored, "redo"), db, ids)
    assert db.get_relation(ids["c"]) and store.latest("client", "k") == receipt


def test_package_copy_keeps_lore_but_excludes_authoring_history(db_service, tmp_path):
    import sqlite3
    from contextlib import closing

    from src.services.world_transfer import strip_authoring_records

    db = db_service
    command, ids = issue(db, lambda: None)
    assert execute_with_history(db, HistoryService(db, "w"), command, "execute").success
    with closing(sqlite3.connect(tmp_path / "out.kraken")) as target:
        db.require_connection().backup(target)
        strip_authoring_records(target)
        assert not Changes(target, "w").latest("client", "k")
        assert not target.execute("SELECT id FROM command_history").fetchall()
        assert target.execute("SELECT id FROM entities").fetchone()[0] == ids["a"]
    assert Changes(db.require_connection(), "w").latest("client", "k")


def test_matrix_updates_preserve_omitted_values(db_service):
    from src.services.mcp_baselines import baseline

    db = db_service
    history = HistoryService(db, "w")
    command, ids = issue(db, lambda: None)
    assert execute_with_history(db, history, command, "execute").success
    operations = []
    for temp, kind, fields in [
        ("a", "entity", dict(tags=["North"], description="Writer")),
        ("b", "event", dict(lore_date=3, lore_duration=2)),
        ("c", "relation", dict(notes="Confirmed", rel_type="led")),
    ]:
        ref = baseline(db, "w", kind, ids[temp])
        operations.append(
            dict(
                operation="update_" + kind,
                id=ids[temp],
                expected_revision=ref["expected_revision"],
                **fields,
            )
        )
    data = dict(
        world_id="w",
        title="Edits",
        version=1,
        idempotency_key="second",
        operations=operations,
    )
    edit = McpChangesCommand("Edits")
    edit.issue(
        db,
        dict(client="client", key="second", changeset=data, ids={}, revision=0),
        lambda: None,
        time.monotonic() + 10,
    )
    result = execute_with_history(db, history, edit, "execute")
    _check_effects(result, db, ids)
    assert db.get_entity(ids["a"]).tags == ["North"]
    assert db.get_event(ids["b"]).lore_date == 3
    assert db.get_relation(ids["c"])["attributes"]["notes"] == "Confirmed"
    assert db.get_relation(ids["c"])["source_id"] == ids["a"]
    _check_effects(execute_with_history(db, history, edit, "undo"), db, ids)
    assert db.get_relation(ids["c"])["rel_type"] == "joined"
    assert db.get_event(ids["b"]).lore_date == 1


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
