"""Exercise media lifecycle through the actual admission and history paths."""

import os
import sqlite3
import time

import pytest
from PIL import Image
from PySide6.QtWidgets import QPlainTextEdit

from src.commands.mcp_authoring import AuthoringTask
from src.commands.mcp_changes import McpChangesCommand
from src.commands.registry import get_command_types
from src.core.mcp_access import McpFailure
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.services.asset_store import AssetStore
from src.services.attachment_service import AttachmentService
from src.services.command_execution import execute_with_history
from src.services.db_service import DatabaseService
from src.services.history_service import HistoryService
from src.services.mcp_authority import Authority
from src.services.mcp_gallery import recover
from src.services.mcp_media import normalize
from src.services.world_transfer import strip_authoring_records


def _open(root):
    db = DatabaseService(str(root / "gallery.kraken"))
    db.connect()
    store = AssetStore(str(root))
    repo = db.get_attachment_repo()
    recover(store, repo)
    db.attachment_service = AttachmentService(repo, store)
    history = HistoryService(db, "w")
    for name, cls in get_command_types().items():
        history.register_command_type(name, cls)
    return db, history


def _stage(qtbot, tmp_path, auth):
    path = tmp_path / "picked.png"
    if source := os.getenv("KRAKEN_TEST_MEDIA"):
        import shutil

        shutil.copyfile(source, path)
    else:
        Image.new("RGB", (80, 48), "blue").save(path)
    who = ("client", "sid", 1)
    token = auth.media.request(who, "request_image_selection", {})["import_id"]
    auth.media.start(token, [path] * 3)

    def status():
        return auth.media.request(who, "get_image_import_status", dict(import_id=token))

    qtbot.waitUntil(lambda: status()["state"] != "processing", timeout=30000)
    assert status()["state"] == "ready"
    path.unlink()
    return [i["staged_image_id"] for i in status()["images"]]


def _request(db, tokens):
    ops = [dict(operation="create_event", temp_id="a", name="Landing", lore_date=1.0)]
    ops.extend(
        dict(
            operation="attach_image",
            owner=dict(kind="event", temp_id="a"),
            staged_image_id=token,
            caption="Scene",
        )
        for token in tokens
    )
    data = dict(
        world_id="w", title="Landing", version=1, idempotency_key="k", operations=ops
    )
    return dict(
        generation="g",
        world_id="w",
        database=str(db.db_path),
        client="client",
        sid="sid",
        epoch=1,
        deadline=time.monotonic() + 15,
        tool="submit_changeset",
        arguments=dict(mode="propose", changeset=data),
    )


def _check_export(root, conn, files):
    import zipfile

    from src.services.world_transfer import export_world

    archive = root / "accepted.krakenworld"
    world = dict(
        path=str(root), manifest=dict(id="w", name="Demo", db_filename="gallery.kraken")
    )
    export_world(conn, world, archive, lambda: False)
    with zipfile.ZipFile(archive) as package:
        for path, content in files.items():
            assert package.read(path.relative_to(root).as_posix()) == content
        assert not any(".mcp-recovery" in name for name in package.namelist())
        copy = root / "export.kraken"
        copy.write_bytes(package.read("world.kraken"))
    with sqlite3.connect(copy) as db:
        assert not db.execute("SELECT id FROM mcp_media").fetchall()
        assert not db.execute("SELECT payload FROM mcp_changes").fetchall()
        assert (
            db.execute("SELECT count(*) FROM image_attachments").fetchone()[0]
            == len(files) // 2
        )


def _take(ready):
    p = ready.pop()
    command = McpChangesCommand(p["title"])
    command.restore_base_state(p["base"])
    return command


def _restored(history, stack):
    record = history.load_stacks()[stack][-1]
    command = McpChangesCommand.from_dict(record["data"])
    command.restore_base_state(record["base"])
    return command


def test_reviewed_media_after_restart(tmp_path, qtbot, init_theme_manager):
    db, history = _open(tmp_path)
    auth = Authority()
    auth.set_policy("reviewed", ["create", "media"])
    auth.admit("client", "sid")
    tokens = _stage(qtbot, tmp_path, auth)
    r = _request(db, tokens)
    task = AuthoringTask(lambda: db, lambda _: auth)
    assert task.dispatch(r)["outcome"] == "proposed"
    assert not db.get_all_events() and not list(tmp_path.rglob("*.webp"))
    auth.close()
    db.close()
    db, history = _open(tmp_path)
    try:
        native = Authority()
        task = AuthoringTask(lambda: db, lambda _: native)
        ready = []
        task.ready.connect(ready.append)

        def review(action, revision=1, **kwargs):
            return task.dispatch(
                dict(r, native=action, key="k", revision=revision, **kwargs)
            )

        rows = review("list")["rows"]
        assert rows[0]["media"][tokens[0]]["owner_name"] == "Landing"
        widget = McpAccessWidget()
        qtbot.addWidget(widget)
        widget.resize(360, 900)
        widget.show()
        panel = widget.review
        panel.render_result(dict(status="OK", data=dict(rows=rows)))
        assert not panel.apply.isEnabled()
        panel.render_result(
            dict(
                native="preview",
                target=("client", "k", 1),
                status="OK",
                data=review("preview"),
            )
        )
        assert panel.apply.isEnabled()
        panel.fields_area.setFixedSize(350, 800)
        qtbot.waitUntil(lambda: panel.fields_area.horizontalScrollBar().maximum() == 0)
        if folder := os.getenv("KRAKEN_MEDIA_EVIDENCE"):
            qtbot.wait(80)
            assert panel.fields_area.grab().save(folder + "/proposal.png")
        caption = next(
            e
            for e in panel.fields_area.findChildren(QPlainTextEdit)
            if e.accessibleName().startswith("Caption")
        )
        caption.setPlainText("Edited")
        assert not panel.apply.isEnabled()
        panel._remove(panel.ops[-1])
        assert review("revise", operations=panel.ops)["revision"] == 2
        conn = db.require_connection()
        assert conn.execute("SELECT COUNT(*) FROM mcp_media").fetchone()[0] == 2
        with sqlite3.connect(":memory:") as copy:
            conn.backup(copy)
            strip_authoring_records(copy)
            assert not copy.execute("SELECT * FROM mcp_media").fetchall()
        review("apply", 2)
        result = execute_with_history(db, history, _take(ready), "execute")
        assert result.success, result.message
        receipt = result.data["receipt"]
        owner = receipt["ids"]["a"]
        ids = [a["id"] for a in receipt["attachments"]]
        items = db.get_attachment_repo().list_by_owner("event", owner)
        assert [i.caption for i in items] == ["Edited", "Scene"]
        assert all(i.source is None for i in items)
        assert [i.id for i in items] == ids
        from src.gui.widgets.gallery_widget import GalleryWidget

        gallery = GalleryWidget(None)
        qtbot.addWidget(gallery)
        gallery.set_project_root(tmp_path)
        gallery.owner_type = "event"
        gallery.owner_id = owner
        gallery.resize(500, 340)
        gallery.show()
        with qtbot.waitSignal(gallery.content_settled, timeout=5000):
            gallery.on_attachments_loaded("event", owner, items)
        assert not gallery.list_widget.item(0).icon().isNull()
        assert not gallery.list_widget.visualItemRect(
            gallery.list_widget.item(0)
        ).intersects(gallery.list_widget.visualItemRect(gallery.list_widget.item(1)))
        if folder := os.getenv("KRAKEN_MEDIA_EVIDENCE"):
            qtbot.wait(40)
            assert gallery.grab().save(folder + "/gallery.png")
        before = {p: p.read_bytes() for p in tmp_path.rglob("*.webp")}
        assert len(before) == 4
        _check_export(tmp_path, conn, before)
        assert execute_with_history(
            db, history, _restored(history, "undo"), "undo"
        ).success
        assert not db.get_event(owner) and not list(tmp_path.rglob("*.webp"))
        db.close()
        db, history = _open(tmp_path)
        result = execute_with_history(db, history, _restored(history, "redo"), "redo")
        assert result.success, result.message
        assert all(p.read_bytes() == b for p, b in before.items())
        assert [
            i.id for i in db.get_attachment_repo().list_by_owner("event", owner)
        ] == ids
        assert not db.require_connection().execute("SELECT * FROM mcp_media").fetchall()
        assert execute_with_history(
            db, history, _restored(history, "undo"), "undo"
        ).success
        from src.commands.entity_commands import CreateEntityCommand

        next_command = CreateEntityCommand(dict(name="Unrelated", type="Person"))
        assert execute_with_history(db, history, next_command, "execute").success
        assert not db.require_connection().execute("SELECT * FROM mcp_media").fetchall()
    finally:
        db.close()


@pytest.mark.parametrize("reason", ["invalid", "revoked", "late_failure"])
def test_failed_batch_has_no_partial_files(tmp_path, qtbot, monkeypatch, reason):
    db, history = _open(tmp_path)
    try:
        auth = Authority()
        auth.set_policy("direct", ["media", "create"])
        auth.admit("client", "sid")
        tokens = _stage(qtbot, tmp_path, auth)
        r = _request(db, tokens)
        r["arguments"]["mode"] = "commit"
        task = AuthoringTask(lambda: db, lambda _: auth)
        ready = []
        task.ready.connect(ready.append)
        if reason == "invalid":
            r["arguments"]["changeset"]["operations"][-1]["staged_image_id"] = "missing"
            with pytest.raises(McpFailure):
                task.dispatch(r)
        else:
            task.dispatch(r)
            cmd = _take(ready)
            if reason == "revoked":
                auth.set_policy("read", [])
            else:

                def fail(*args):
                    raise RuntimeError("late failure")

                monkeypatch.setattr(history, "record_transition", fail)
            with pytest.raises((McpFailure, RuntimeError)):
                execute_with_history(db, history, cmd, "execute")
        assert not db.get_all_events()
        assert not list(tmp_path.rglob("*.webp"))
        assert not db.require_connection().execute("SELECT * FROM mcp_media").fetchall()
    finally:
        db.close()


def test_import_rejects_non_raster_and_links(tmp_path):
    file = tmp_path / "bad.png"
    file.write_bytes(b"not an image")
    import subprocess

    with pytest.raises(subprocess.CalledProcessError):
        normalize(file)
    alias = tmp_path / "alias.png"
    os.link(file, alias)
    with pytest.raises(ValueError):
        normalize(alias)


def _crash(root, when):
    from pathlib import Path

    from src.services.command_transactions import after_command
    from src.services.mcp_media import Job

    root = Path(root)
    db, history = _open(root)
    auth = Authority()
    auth.set_policy("direct", ["media", "create"])
    auth.admit("client", "sid")
    image = root / "input.png"
    Image.new("RGB", (80, 48), "blue").save(image)
    auth.media.jobs["staged"] = Job(
        ("client", "sid", 1), "ready", images={"token": normalize(image)}
    )
    ready = []
    task = AuthoringTask(lambda: db, lambda _: auth)
    task.ready.connect(ready.append)
    request = _request(db, ["token"])
    request["arguments"]["mode"] = "commit"
    task.dispatch(request)
    original = history.record_transition

    def crash(command, action):
        original(command, action)
        if when == "before":
            os._exit(41)
        after_command(lambda: os._exit(42), lambda: None)

    history.record_transition = crash
    execute_with_history(db, history, _take(ready), "execute")


@pytest.mark.parametrize("when", ["before", "after"])
def test_crash_reconciles_gallery(tmp_path, when):
    import subprocess
    import sys

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import runpy,sys; runpy.run_path(sys.argv[1])['_crash'](*sys.argv[2:])",
            __file__,
            str(tmp_path),
            when,
        ],
        check=False,
        timeout=45,
    )
    assert proc.returncode == (41 if when == "before" else 42)
    db, history = _open(tmp_path)
    try:
        assert bool(history.load_stacks()["undo"]) == (when == "after")
        assert len(list(tmp_path.rglob("*.webp"))) == (0 if when == "before" else 2)
        assert not list((tmp_path / ".mcp-recovery").iterdir())
    finally:
        db.close()


def test_stale_gallery_and_session_isolation(tmp_path, qtbot):
    from src.commands.mcp_planning import prepare
    from src.core.entities import Entity
    from src.services.mcp_baselines import gallery_revision

    db, _ = _open(tmp_path)
    auth = Authority()
    auth.set_policy("direct", ["media"])
    auth.admit("client", "sid")
    try:
        entity = Entity(name="Captain", type="Person")
        db.insert_entity(entity)
        tokens = _stage(qtbot, tmp_path, auth)
        with pytest.raises(McpFailure):
            auth.media.resolve(("client", "other", 1), set(tokens))
        op = dict(
            operation="attach_image",
            owner=dict(kind="entity", id=entity.id),
            staged_image_id=tokens[0],
            expected_revision=gallery_revision(db, "w", "entity", entity.id),
        )
        data = dict(
            world_id="w",
            title="Portrait",
            version=1,
            idempotency_key="k",
            operations=[op],
        )
        assert prepare(db, "w", data).groups == {"media"}
        file = tmp_path / "other.png"
        Image.new("RGB", (30, 40), "red").save(file)
        db.attachment_service.add_images("entity", entity.id, [str(file)])
        with pytest.raises(McpFailure, match="CONFLICT"):
            prepare(db, "w", data)
        auth.close()
        assert not auth.media.jobs
    finally:
        db.close()


def test_native_picker_and_cancel(tmp_path, qtbot, monkeypatch):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QFileDialog, QWidget

    from src.app.mcp_composition import _connect_media
    from src.services.mcp_media import MediaQueue

    class Coordinator(QObject):
        select_images = Signal(dict)

    class Picker(QFileDialog):
        def __init__(self, *args):
            super().__init__(*args)
            self.setOption(QFileDialog.Option.DontUseNativeDialog, True)

    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog", Picker)
    parent = QWidget()
    qtbot.addWidget(parent)
    coordinator = Coordinator()
    _connect_media(parent, coordinator)
    who = ("profile", "session", 1)
    queue = MediaQueue()
    path = tmp_path / "private-name.png"
    Image.new("RGB", (55, 47), "blue").save(path)
    for accept in (False, True):
        token = queue.request(who, "request_image_selection", {})["import_id"]
        coordinator.select_images.emit(
            dict(client="profile", queue=queue, import_id=token)
        )
        dialog = next(d for d in parent.findChildren(QFileDialog) if d.isVisible())
        if accept:
            dialog.setDirectory(str(tmp_path))
            dialog.selectFile(path.name)
            dialog.accept()
        else:
            dialog.reject()

        def status():
            return queue.request(who, "get_image_import_status", dict(import_id=token))

        qtbot.waitUntil(
            lambda: status()["state"] in ("ready", "cancelled", "failed"), timeout=7000
        )
        assert status()["state"] == ("ready" if accept else "cancelled")
        assert "private-name" not in str(status())
        assert path.exists()


def test_expiry_discard_revoke_and_limits(tmp_path, qtbot):
    from pathlib import Path

    from src.services import mcp_media
    from src.services.mcp_inbox import ApprovedParent

    auth = Authority()
    auth.set_policy("reviewed", ["media"])
    auth.admit("client", "sid")
    who = ("client", "sid", 1)
    auth.media.set_parent(ApprovedParent.select(str(tmp_path)))

    def exchange(tool, size=0, **args):
        item, file = auth.media.inbox.exchange(*who[:2], tool, args, size)
        return auth.media.admit_transfer(who, tool, item, file, 0)

    proof = exchange("prepare_image_transfer", workspace=str(tmp_path))
    Path(proof["destination"]).write_bytes(proof["challenge"].encode("ascii"))
    transfer = dict(transfer_id=proof["transfer_id"])
    exchange("verify_image_transfer", **transfer)
    for action in ("expire", "discard", "revoke"):
        job = exchange("prepare_image_import", size=10, **transfer)
        path = Path(job["destination"])
        path.write_bytes(b"unfinished")
        key = job["import_id"]
        if action == "expire":
            auth.media.jobs[key].expires = 0
            auth.media.purge(expired_only=True)
        elif action == "discard":
            auth.media.request(who, "discard_staged_image", dict(import_id=key))
        else:
            auth.set_policy("read", [])
        qtbot.waitUntil(lambda: not path.exists(), timeout=5000)
        with pytest.raises(McpFailure):
            auth.media.request(who, "get_image_import_status", dict(import_id=key))
    too_large = tmp_path / "big.png"
    with too_large.open("wb") as file:
        file.truncate(mcp_media.MAX_BYTES + 1)
    with pytest.raises(ValueError):
        normalize(too_large)


def test_rejection_releases_private_blobs(tmp_path, qtbot):
    db, _ = _open(tmp_path)
    try:
        auth = Authority()
        auth.set_policy("reviewed", ["media", "create"])
        auth.admit("client", "sid")
        tokens = _stage(qtbot, tmp_path, auth)
        task = AuthoringTask(lambda: db, lambda _: auth)
        request = _request(db, tokens)
        assert task.dispatch(request)["outcome"] == "proposed"
        assert not auth.media.jobs
        assert (
            task.dispatch(dict(request, native="reject", key="k", revision=1))[
                "outcome"
            ]
            == "rejected"
        )
        assert (
            not db.require_connection().execute("SELECT id FROM mcp_media").fetchall()
        )
        assert not list(tmp_path.rglob("*.webp"))
    finally:
        db.close()


def test_v9_proposals_survive_upgrade(tmp_path, monkeypatch):
    from src.services.migrations import recovery, runner
    from src.services.repositories.mcp_changes import Changes
    from tests.helpers.older_worlds import remove_event_links

    monkeypatch.setattr(recovery, "get_backup_directory", lambda: tmp_path / "backups")
    db, _ = _open(tmp_path)
    row = dict(
        client="local",
        key="request",
        revision=1,
        outcome="proposed",
        changeset=dict(operations=[]),
    )
    with db.transaction() as conn:
        Changes(conn, "w").append(row)
        conn.execute("DROP TABLE mcp_media")
        remove_event_links(conn)
        conn.execute("DELETE FROM migration_history")
        runner._stamp(conn, 9, "created_current", "created")
    db.close()
    db, _ = _open(tmp_path)
    try:
        assert db.migration_status["upgraded_from"] == 9
        assert Changes(db.require_connection(), "w").pending() == [row]
        assert (
            not db.require_connection().execute("SELECT id FROM mcp_media").fetchall()
        )
    finally:
        db.close()


def test_transferred_image_attaches_undoes_and_redoes(tmp_path, qtbot):
    import hashlib
    from pathlib import Path

    from src.services.mcp_inbox import ApprovedParent

    db, history = _open(tmp_path)
    try:
        auth = Authority()
        auth.set_policy("direct", ["create", "media"])
        auth.admit("client", "sid")
        source = tmp_path / "source.png"
        Image.effect_noise((90, 70), 50).save(source)
        data = source.read_bytes()
        workspace = tmp_path / "assistant"
        workspace.mkdir()
        auth.media.set_parent(ApprovedParent.select(str(workspace)))
        task = AuthoringTask(lambda: db, lambda _: auth)

        def call(tool, **arguments):
            request = _request(db, [])
            return task.dispatch({**request, "tool": tool, "arguments": arguments})

        proof = call("prepare_image_transfer", workspace=str(workspace))
        Path(proof["destination"]).write_bytes(proof["challenge"].encode("ascii"))
        transfer = proof["transfer_id"]
        call("verify_image_transfer", transfer_id=transfer)
        key = call(
            "prepare_image_import",
            transfer_id=transfer,
            byte_count=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        Path(key["destination"]).write_bytes(data)
        job = dict(import_id=key["import_id"])
        call("stage_image", **job)
        qtbot.waitUntil(
            lambda: call("get_image_import_status", **job)["state"] == "ready",
            timeout=30000,
        )
        (image,) = call("get_image_import_status", **job)["images"]
        request = _request(db, [image["staged_image_id"]])
        request["arguments"]["mode"] = "commit"
        ready = []
        task = AuthoringTask(lambda: db, lambda _: auth)
        task.ready.connect(ready.append)
        task.dispatch(request)
        result = execute_with_history(db, history, _take(ready), "execute")
        assert result.success, result.message
        assert not auth.media.jobs
        (attached,) = result.data["receipt"]["attachments"]
        files = {p: p.read_bytes() for p in tmp_path.rglob("*.webp")}
        assert len(files) == 2
        undone = execute_with_history(db, history, _restored(history, "undo"), "undo")
        assert undone.success and not list(tmp_path.rglob("*.webp"))
        redone = execute_with_history(db, history, _restored(history, "redo"), "redo")
        assert redone.success
        assert files == {p: p.read_bytes() for p in tmp_path.rglob("*.webp")}
        items = db.get_attachment_repo().list_by_owner("event", attached["owner_id"])
        assert [item.id for item in items] == [attached["id"]]
    finally:
        db.close()
