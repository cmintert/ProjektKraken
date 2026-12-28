"""Exercise authenticated SDK calls through Qt, real history and SQLite."""

import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, Qt, QThread
from PySide6.QtWidgets import QWidget

from src.app.command_coordinator import CommandCoordinator
from src.app.coordinators.data_coordinator import DataCoordinator
from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.app.data_handler import DataHandler
from src.commands.registry import get_command_types
from src.gui.widgets.unified_list import UnifiedListWidget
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
    window = QWidget()
    qtbot.addWidget(window)
    handler = DataHandler()
    handler.setParent(window)
    explorer = UnifiedListWidget(window)
    explorer.set_data([], [])
    window.unified_list = explorer
    window.workspace = MagicMock()
    window.event_editor = MagicMock()
    window.timeline = MagicMock()
    window.map_widget = MagicMock()
    window.longform_manager = MagicMock()
    coordinator = DataCoordinator(window)
    handler.lore_mutation_ready.connect(coordinator.on_lore_mutation_ready)
    selections = []
    handler.selection_requested.connect(lambda *args: selections.append(args))
    thread = QThread()
    worker = DatabaseWorker(path, get_command_types())
    window.worker = worker
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    host = McpCoordinator(lambda: context, lambda: worker.db_service, thread)
    commands = CommandCoordinator(
        SimpleNamespace(current_world=SimpleNamespace(id="test"))
    )
    queued = Qt.ConnectionType.QueuedConnection
    commands.command_requested.connect(worker.run_command, queued)
    worker.command_finished.connect(handler.on_command_finished, queued)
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
        host.set_access(["attachments", "images"])
        host.enable()
        qtbot.waitUntil(lambda: host.snapshot()["state"] == "Active", timeout=8000)
        if reviewed:
            commands.undo_requested.connect(worker.run_undo, queued)
            worker.command_finished.connect(commands.on_command_result, queued)
            monkeypatch.delenv("KRAKEN_MCP_PROFILE")
            monkeypatch.setattr(connector, "_arguments", ["--profile", "fixture"])
            commands.redo_requested.connect(worker.run_redo, queued)
            _reviewed_case(call, host, commands, qtbot, explorer)
            assert len(coordinator.cached_entities) == 6
            assert len(coordinator.cached_events) == 4
            assert not selections
            return
        data = dict(
            world_id="test",
            title="Trip",
            version=1,
            idempotency_key="k",
            operations=[
                dict(operation="create_entity", temp_id="a", name="A", type="Person"),
                dict(operation="create_entity", temp_id="b", name="B", type="Person"),
            ],
        )
        denied = call("submit_changeset", mode="commit", changeset=data)
        assert denied["status"] == "PERMISSION_DENIED"
        assert denied["missing_groups"] == ["create"]
        assert denied["required_mode"] == "direct"
        assert call("prepare_image_import")["status"] == "PERMISSION_DENIED"
        assert explorer.list_widget.model().rowCount() == 0
        capabilities = call("get_capabilities")["data"]
        assert capabilities["connection"]["identity"] == "identified"
        observed = host.snapshot()["connections"][0]
        assert observed["session"] == capabilities["authoring"]["session"]
        assert observed["client"] and observed["mode"] == "read"
        assert denied["reason_code"] == "NOT_ALLOWED_IN_SETTINGS"
        access = _allow_in_settings(qtbot, host, tmp_path)
        assert (
            call("get_capabilities")["data"]["media_import"]["transfer_state"]
            == "unverified"
        )
        granted = call("get_capabilities")["data"]
        assert granted["saved_world_writes"]
        assert granted["authoring"]["groups"] == ["create", "media"]
        validated = call("validate_changeset", changeset=data)
        assert validated["data"]["required_groups"] == ["create"]
        original = connector.Client.call_tool
        delivered = []

        async def lose_receipt(client, *args, **kwargs):
            receipt = await original(client, *args, **kwargs)
            delivered.append(receipt.structured_content)
            raise TimeoutError

        with monkeypatch.context() as transient:
            transient.setattr(connector.Client, "call_tool", lose_receipt)
            lost = call("submit_changeset", mode="commit", changeset=data)
        assert not lost["retryable"]
        assert "get_changeset_status" in lost["suggested_action"]
        result = call("get_changeset_status", world_id="test", idempotency_key="k")
        assert result["status"] == "OK", result
        assert result["data"]["outcome"] == "committed"
        assert delivered[0]["data"] == result["data"]
        assert explorer.list_widget.model().rowCount() == 2
        assert {e.id for e in coordinator.cached_entities} == set(
            result["data"]["ids"].values()
        )
        assert not selections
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
        selections_requested = []
        host.select_images.connect(selections_requested.append)
        _media_roundtrip(call, qtbot, key, tmp_path)
        _map_roundtrip(call, qtbot, key, tmp_path)
        assert not selections_requested
        # A new assistant process needs no further approval.
        monkeypatch.setattr(connector, "_instance", "c" * 64)
        assert call("get_capabilities")["data"]["saved_world_writes"]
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
        access.update(dict(access.policy.to_dict(), groups=[]))
        assert (
            call("submit_changeset", mode="commit", changeset=data)["status"]
            == "PERMISSION_DENIED"
        )
        with qtbot.waitSignal(
            host.changed,
            timeout=3000,
            check_params_cb=lambda state: len(state["connections"]) == 1,
        ):
            asyncio.run(connector._disconnect())
        assert not call("get_capabilities")["data"]["saved_world_writes"]
        access.turn_off()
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


def _allow_in_settings(qtbot, host, tmp_path):
    """Use the ordinary Integrations page once, as the user would."""
    from PySide6.QtCore import QSettings

    from src.app.coordinators.mcp_access_controller import KEY, AccessController
    from src.core.mcp_access import AccessPolicy
    from src.gui.widgets.mcp_access_widget import McpAccessWidget

    settings = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    policy = AccessPolicy(enabled=True, scopes=("attachments", "images"))
    settings.setValue(KEY, json.dumps(policy.to_dict()))
    form = McpAccessWidget()
    qtbot.addWidget(form)
    access = AccessController(host, form, settings)
    access.changed.connect(form.render_state)
    form.policy_changed.connect(access.update)
    form.folder_chosen.connect(access.folder.choose)
    form.render_state(access.snapshot())
    with qtbot.waitSignal(access.folder.changed):
        form.folder_chosen.emit(str(tmp_path))
    form.group_boxes["create"].click()
    form.group_boxes["media"].click()
    assert host.snapshot()["state"] == "Active"
    return access


def _reviewed_case(call, host, commands, qtbot, explorer):
    """Synthetic HOLD MUSIC mix with prose above the previous 16 KiB limit."""
    people = ["Dispatcher", "Caller", "Technician", "Operator", "Hospital", "Roster"]
    events = ["Closure", "Call", "Disappearance", "Deadline"]
    ops = [
        dict(
            operation="create_entity",
            name=name,
            type="Subject",
            temp_id=f"p{i}",
            tags=["case"],
            description="**Lead**\n" + "The telephone rang. " * 160,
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
    assert "request_capabilities" not in caps["tools"]
    host.set_access(["attachments", "images"], "reviewed", ["create"])
    for tool in ("get_capabilities", "get_active_world", "get_world_overview"):
        info = call(tool)["data"]
        assert info["authoring"]["mode"] == "reviewed"
        assert not info["read_only"] and not info["saved_world_writes"]
    validated = call("validate_changeset", changeset=data)
    assert validated["status"] == "OK", validated
    assert (
        call("submit_changeset", mode="propose", changeset=data)["data"]["outcome"]
        == "proposed"
    )
    row = review("list")["rows"][0]
    assert len(row["changeset"]["operations"]) == 20
    assert explorer.list_widget.model().rowCount() == 0
    explorer.search_bar.setText("Dispatcher")
    saved = review("apply", client=row["client"], key=row["key"], revision=1)
    assert len(saved["ids"]) == 20
    qtbot.waitUntil(lambda: len(commands.undo_stack) == 1)
    model = explorer.list_widget.model()
    assert explorer.search_bar.text() == "Dispatcher"
    assert model.rowCount() == 1
    explorer.search_bar.clear()
    assert model.rowCount() == 10
    assert {e.id for e in explorer._entities} == {
        saved["ids"][f"p{i}"] for i in range(6)
    }
    with qtbot.waitSignal(commands.history_changed, timeout=5000):
        commands.undo()
    assert not commands.undo_stack and len(commands.redo_stack) == 1
    assert model.rowCount() == 0
    with qtbot.waitSignal(commands.history_changed, timeout=5000):
        commands.redo()
    assert model.rowCount() == 10
    host.set_access(["attachments", "images"])
    assert (
        call("submit_changeset", mode="propose", changeset=data)["status"]
        == "PERMISSION_DENIED"
    )


def _media_roundtrip(call, qtbot, owner, tmp_path):
    import hashlib
    import os
    import shutil
    from pathlib import Path

    from PIL import Image

    workspace = tmp_path / "assistant"
    workspace.mkdir()
    probe = call("prepare_image_transfer", workspace=str(workspace))
    assert probe["status"] == "OK", probe
    data = probe["data"]
    token = data["transfer_id"]
    Path(data["destination"]).write_bytes(data["challenge"].encode("ascii"))
    verified = call("verify_image_transfer", transfer_id=token)
    assert verified["status"] == "OK", verified
    assert call("get_capabilities")["data"]["media_import"]["transfer_state"] == "ready"
    source = os.getenv("KRAKEN_TEST_MEDIA")
    if not source:
        source = str(workspace / "test.png")
        Image.new("RGB", (80, 60), "navy").save(source, "PNG")
    reserved = call(
        "prepare_image_import",
        transfer_id=token,
        byte_count=Path(source).stat().st_size,
        sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),
    )
    assert reserved["status"] == "OK", reserved
    dest = Path(reserved["data"]["destination"])
    assert dest.is_relative_to(workspace / ".kraken-inbox")
    shutil.copyfile(source, dest)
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


def _map_roundtrip(call, qtbot, owner, tmp_path):
    """Stage a map background unchanged. It never becomes a gallery image."""
    import hashlib
    from io import BytesIO
    from pathlib import Path

    from PIL import Image

    workspace = tmp_path / "assistant"
    proof = call("prepare_image_transfer", workspace=str(workspace))["data"]
    Path(proof["destination"]).write_bytes(proof["challenge"].encode("ascii"))
    token = proof["transfer_id"]
    assert call("verify_image_transfer", transfer_id=token)["status"] == "OK"
    buffer = BytesIO()
    Image.effect_noise((400, 300), 80).save(buffer, "PNG")
    data = buffer.getvalue()
    declared = dict(transfer_id=token, byte_count=len(data), purpose="map_background")
    refused = call("prepare_image_import", **declared)
    assert refused["reason_code"] == "IMAGE_DIGEST_FORMAT", refused
    digest = hashlib.sha256(data).hexdigest()
    job = call("prepare_image_import", **declared, sha256=digest)["data"]
    Path(job["destination"]).write_bytes(data)
    assert call("stage_image", import_id=job["import_id"])["status"] == "OK"
    for _ in range(100):
        status = call("get_image_import_status", import_id=job["import_id"])["data"]
        if status["state"] != "processing":
            break
        qtbot.wait(80)
    assert status["state"] == "ready", status
    (image,) = status["images"]
    assert image["digest"] == digest and image["format"] == "PNG"
    saved = call("get_authoring_baseline", kind="entity", id=owner)["data"]
    qtbot.wait(220)
    result = call(
        "submit_changeset",
        mode="commit",
        changeset=dict(
            world_id="test",
            title="Map",
            version=1,
            idempotency_key="map",
            operations=[
                dict(
                    operation="attach_image",
                    owner=dict(kind="entity", id=owner),
                    expected_revision=saved["gallery_revision"],
                    staged_image_id=image["staged_image_id"],
                )
            ],
        ),
    )
    assert result["reason_code"] == "STAGED_IMAGE", result
