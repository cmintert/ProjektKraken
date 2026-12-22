"""Exercise authenticated SDK calls through Qt, real history and SQLite."""

import asyncio
import threading
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, Qt, QThread

from src.app.command_coordinator import CommandCoordinator
from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.commands.registry import get_command_types
from src.integrations.mcp import connector, discovery
from src.services.worker import DatabaseWorker

pytestmark = pytest.mark.real_qt_invoke


@pytest.mark.parametrize("reviewed", [False, True])
def test_native_grant_and_commit_through_relay(qtbot, tmp_path, monkeypatch, reviewed):
    monkeypatch.setattr(
        discovery, "discovery_directory", lambda: tmp_path / "discovery"
    )
    monkeypatch.setenv("KRAKEN_MCP_PROFILE", "fixture")
    monkeypatch.setattr(connector, "_identity", "a" * 64)
    monkeypatch.setattr(connector, "_instance", "b" * 64)
    path = str(tmp_path / "author.kraken")
    context = dict(world_id="test", database=path, world_name="Test")
    thread = QThread()
    worker = DatabaseWorker(path, get_command_types())
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    host = McpCoordinator(lambda: context, lambda: worker.db_service, thread)
    commands = CommandCoordinator(
        SimpleNamespace(current_world=SimpleNamespace(id="test"))
    )
    queued = Qt.ConnectionType.QueuedConnection
    commands.command_requested.connect(worker.run_command, queued)
    worker.command_finished.connect(host.command_finished, queued)
    host.submit_command = lambda command, keys: commands.try_execute_command(command)

    def call(tool, **kwargs):
        result = {}
        caller = threading.Thread(
            target=lambda: result.update(asyncio.run(connector.forward(tool, kwargs)))
        )
        caller.start()
        qtbot.waitUntil(lambda: not caller.is_alive(), timeout=15000)
        caller.join()
        return result

    try:
        with qtbot.waitSignal(worker.initialized, timeout=5000):
            QMetaObject.invokeMethod(worker, "initialize_db", queued)
        with qtbot.waitSignal(worker.history_loaded, timeout=5000):
            QMetaObject.invokeMethod(
                worker, "initialize_history", queued, Q_ARG(str, "test")
            )
        monkeypatch.setattr(
            "src.services.mcp_media.import_root", lambda: tmp_path / "local"
        )
        host.set_scopes(["attachments", "images"])
        host.enable()
        qtbot.waitUntil(lambda: host.snapshot()["state"] == "Active", timeout=8000)
        if reviewed:
            commands.undo_requested.connect(worker.run_undo, queued)
            worker.command_finished.connect(commands.on_command_result, queued)
            monkeypatch.delenv("KRAKEN_MCP_PROFILE")
            monkeypatch.setattr(connector, "_arguments", ["--profile", "fixture"])
            _reviewed_case(call, host, commands, qtbot)
            return
        data = dict(
            world_id="test",
            title="Trip",
            version=1,
            idempotency_key="k",
            operations=[
                dict(operation="create_entity", temp_id="a", name="A", type="Person")
            ],
        )
        assert (
            call("submit_changeset", mode="commit", changeset=data)["status"]
            == "PERMISSION_DENIED"
        )
        assert call("prepare_image_import")["status"] == "PERMISSION_DENIED"
        capabilities = call("get_capabilities")["data"]
        assert capabilities["connection"]["identity"] == "identified"
        assert not host.snapshot()["authors"]
        observed = host.snapshot()["connections"][0]
        assert observed["session"] == capabilities["authoring"]["session"]
        assert observed["client"] and observed["mode"] == "read"
        request = call(
            "request_capabilities", mode="direct", groups=["create", "media"]
        )
        assert request["status"] == "OK", request
        sid = next(iter(host.snapshot()["authors"]))
        host.decide(sid, "allow", 0)
        assert call("get_capabilities")["data"]["saved_world_writes"]
        result = call("submit_changeset", mode="commit", changeset=data)
        assert result["status"] == "OK", result
        assert result["data"]["outcome"] == "committed"
        key = result["data"]["ids"]["a"]
        entity = call("get_object", kind="entity", id=key)["data"]
        assert (
            entity["name"] == "A"
            and entity["expected_revision"]
            == result["data"]["objects"][0]["expected_revision"]
        )
        qtbot.wait(220)
        retry = call("submit_changeset", mode="commit", changeset=data)
        assert retry["data"] == result["data"]
        _media_roundtrip(call, qtbot, key)
        monkeypatch.setattr(connector, "_instance", "c" * 64)
        assert not call("get_capabilities")["data"]["saved_world_writes"]
        monkeypatch.setattr(connector, "_instance", "b" * 64)
        qtbot.wait(220)
        proposal = dict(
            data,
            idempotency_key="proposal",
            operations=[
                dict(
                    operation="create_entity",
                    name="Draft",
                    temp_id="draft",
                    type="Person",
                )
            ],
        )
        draft = call("submit_changeset", mode="propose", changeset=proposal)
        assert draft["data"]["outcome"] == "proposed"
        host.decide(sid, "revoke", 1)
        assert (
            call("submit_changeset", mode="commit", changeset=data)["status"]
            == "PERMISSION_DENIED"
        )
        host.stop()
        qtbot.waitUntil(lambda: host.snapshot()["state"] == "Off", timeout=5000)

        def review(action, **kwargs):
            with qtbot.waitSignal(host.review_result, timeout=5000) as signal:
                host.review(dict(native=action, **kwargs))
            assert signal.args[0]["status"] == "OK", signal.args[0]
            return signal.args[0]["data"]

        row = review("list")["rows"][0]
        identity = dict(key=row["key"], client=row["client"])
        revision = review(
            "revise",
            **identity,
            revision=1,
            operations=[dict(proposal["operations"][0], name="Edited")],
        )
        assert revision["revision"] == 2
        assert review("apply", **identity, revision=2)["outcome"] == "committed"
        assert not review("list")["rows"]
    finally:
        host.stop()
        qtbot.waitUntil(lambda: host.snapshot()["state"] == "Off", timeout=5000)
        host._poll.stop()
        with qtbot.waitSignal(worker.cleanup_finished, timeout=5000):
            QMetaObject.invokeMethod(worker, "cleanup", queued)
        thread.quit()
        assert thread.wait(5000)


def _reviewed_case(call, host, commands, qtbot):
    """Synthetic case matching the 6/4/10 record mix at the batch limit."""
    people = ["Dispatcher", "Caller", "Technician", "Operator", "Hospital", "Roster"]
    events = ["Closure", "Call", "Disappearance", "Deadline"]
    ops = [
        dict(
            operation="create_entity",
            name=name,
            type="Subject",
            temp_id=f"p{i}",
            tags=["case"],
            description="**Lead**",
        )
        for i, name in enumerate(people)
    ]
    ops.extend(
        dict(
            operation="create_event", name=name, lore_date=float(i + 1), temp_id=f"e{i}"
        )
        for i, name in enumerate(events)
    )
    ops.extend(
        dict(
            operation="create_relation",
            temp_id=f"r{i}",
            source=dict(kind="entity", temp_id=f"p{i % 6}"),
            target=dict(kind="event", temp_id=f"e{i % 4}"),
            rel_type="linked",
        )
        for i in range(10)
    )
    data = dict(
        world_id="test",
        version=1,
        title="Dispatch",
        idempotency_key="case",
        operations=ops,
    )

    def review(action, **kwargs):
        with qtbot.waitSignal(host.review_result, timeout=5000) as signal:
            host.review(dict(native=action, **kwargs))
        assert signal.args[0]["status"] == "OK", signal.args[0]
        return signal.args[0]["data"]

    caps = call("get_capabilities")["data"]
    assert caps["connection"]["identity"] == "identified"
    assert "request_capabilities" in caps["tools"]
    assert (
        call("request_capabilities", mode="reviewed", groups=["create"])["status"]
        == "OK"
    )
    sid = next(iter(host.snapshot()["authors"]))
    host.decide(sid, "allow", 0)
    assert call("get_capabilities")["data"]["authoring"]["mode"] == "reviewed"
    validated = call("validate_changeset", changeset=data)
    assert validated["status"] == "OK", validated
    qtbot.wait(230)
    assert (
        call("submit_changeset", mode="propose", changeset=data)["data"]["outcome"]
        == "proposed"
    )
    row = review("list")["rows"][0]
    assert len(row["changeset"]["operations"]) == 20
    saved = review("apply", client=row["client"], key=row["key"], revision=1)
    assert len(saved["ids"]) == 20
    qtbot.waitUntil(lambda: len(commands.undo_stack) == 1)
    with qtbot.waitSignal(commands.history_changed, timeout=5000):
        commands.undo()
    assert not commands.undo_stack and len(commands.redo_stack) == 1
    host.decide(sid, "revoke", 1)
    assert (
        call("submit_changeset", mode="propose", changeset=data)["status"]
        == "PERMISSION_DENIED"
    )


def _media_roundtrip(call, qtbot, owner):
    import os
    import shutil
    from pathlib import Path

    from PIL import Image

    reserved = call("prepare_image_import")
    assert reserved["status"] == "OK", reserved
    dest = Path(reserved["data"]["destination"])
    if source := os.getenv("KRAKEN_TEST_MEDIA"):
        shutil.copyfile(source, dest)
    else:
        Image.new("RGB", (80, 60), "navy").save(dest, "PNG")
    with Image.open(dest) as original:
        size = list(original.size)
    job = reserved["data"]["import_id"]
    assert call("stage_image", import_id=job)["status"] == "OK"
    for _ in range(100):
        status = call("get_image_import_status", import_id=job)["data"]
        if status["state"] != "processing":
            break
        qtbot.wait(80)
    assert status["state"] == "ready", status
    saved = call("get_authoring_baseline", kind="entity", id=owner)["data"]
    op = dict(
        operation="attach_image",
        owner=dict(kind="entity", id=owner),
        caption="Captain",
        expected_revision=saved["gallery_revision"],
        staged_image_id=status["images"][0]["staged_image_id"],
    )
    data = dict(
        world_id="test",
        title="Portrait",
        version=1,
        idempotency_key="portrait",
        operations=[op],
    )
    qtbot.wait(220)
    result = call("submit_changeset", mode="commit", changeset=data)
    assert result["status"] == "OK", result
    item = result["data"]["attachments"][0]
    assert item["dimensions"] == size and item["owner_id"] == owner
    assert not dest.exists()
    read = call("list_attachments", kind="entity", id=owner)
    assert item["id"] in str(read) and "Captain" in str(read), read
    qtbot.wait(220)
    assert (
        call("submit_changeset", mode="commit", changeset=data)["data"]
        == result["data"]
    )
