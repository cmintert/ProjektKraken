"""Attachment recovery against real SQLite and managed files."""

import shutil
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from src.commands.image_commands import AddImagesCommand, RemoveImageCommand
from src.services.asset_store import AssetStore
from src.services.attachment_service import AttachmentService
from src.services.command_execution import execute_with_history
from src.services.command_transactions import AssetRecoveryError
from src.services.history_service import HistoryService

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def images(db_service, tmp_path):
    store = AssetStore(str(tmp_path))
    service = AttachmentService(db_service.get_attachment_repo(), store)
    db_service.attachment_service = service
    sources = []
    for name in ("first", "bad", "last"):
        path = tmp_path / f"{name}.png"
        Image.new("RGB", (4, 4), "red").save(path)
        sources.append(str(path))
    return service, sources


def files(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in (root / "assets").rglob("*")
        if p.is_file()
    }


def fail_insert(db):
    db.get_connection().execute(
        """CREATE TRIGGER reject_bad AFTER INSERT ON image_attachments
        WHEN NEW.source LIKE '%bad.png'
        BEGIN SELECT RAISE(FAIL, 'bad insert'); END"""
    )


@pytest.mark.parametrize("history_failure", [False, True])
def test_mixed_import(images, db_service, tmp_path, history_failure, monkeypatch):
    service, paths = images
    fail_insert(db_service)
    command = AddImagesCommand("event", "owner", paths)
    history = HistoryService(db_service, "world")
    if history_failure:
        monkeypatch.setattr(
            history, "record_transition", Mock(side_effect=RuntimeError("history"))
        )
        with pytest.raises(RuntimeError, match="history"):
            execute_with_history(db_service, history, command, "execute")
        assert not files(tmp_path)
        assert not service.get_attachments("event", "owner")
        return
    result = execute_with_history(db_service, history, command, "execute")
    assert result.success
    assert result.data["failures"] == {paths[1]: "bad insert"}
    rows = service.get_attachments("event", "owner")
    assert [row.source for row in rows] == paths[::2]
    assert [row.order_index for row in rows] == [0, 1]
    assert set(files(tmp_path)) == {
        path for row in rows for path in (row.image_rel_path, row.thumb_rel_path)
    }
    remove = RemoveImageCommand(rows[0].id)
    before = files(tmp_path)
    assert execute_with_history(db_service, history, remove, "execute").success
    assert execute_with_history(db_service, history, remove, "undo").success
    assert files(tmp_path) == before


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("failure", ["database", "thumbnail"])
def test_failed_moves(images, db_service, tmp_path, monkeypatch, restore, failure):
    service, paths = images
    row = service.add_images("event", "owner", [paths[1]])[0]
    if restore:
        _, info = service.remove_image(row.id)
    before = files(tmp_path)
    if failure == "database":
        if restore:
            fail_insert(db_service)
        else:
            db_service.get_connection().execute(
                """CREATE TRIGGER reject_delete BEFORE DELETE ON image_attachments
                BEGIN SELECT RAISE(ABORT, 'delete failed'); END"""
            )
    else:
        move = shutil.move

        def fail_thumbnail(source, target):
            if "thumbnails" in Path(source).parts or "thumbnails" in Path(target).parts:
                raise OSError("thumbnail failed")
            return move(source, target)

        monkeypatch.setattr(shutil, "move", fail_thumbnail)
    with pytest.raises(sqlite3.IntegrityError if failure == "database" else OSError):
        if restore:
            service.restore_image(info)
        else:
            service.remove_image(row.id)
    assert files(tmp_path) == before
    assert (service.get_attachment(row.id) is None) == restore


def test_cleanup_failure_stops_batch(images, db_service, monkeypatch, tmp_path):
    service, paths = images
    fail_insert(db_service)
    unlink = Path.unlink

    def blocked(path, **kwargs):
        if path.suffix == ".webp":
            raise PermissionError("locked")
        return unlink(path, **kwargs)

    monkeypatch.setattr(Path, "unlink", blocked)
    with pytest.raises(AssetRecoveryError, match="bad insert.*webp"):
        service.add_images("event", "owner", paths[1:])
    assert not service.get_attachments("event", "owner")
    assert len(files(tmp_path)) == 2


def test_undo_preserves_independent_replacement(images, db_service, tmp_path):
    service, paths = images
    row = service.add_images("event", "owner", paths[:1])[0]
    command = RemoveImageCommand(row.id)
    assert command.execute(db_service).success
    target = tmp_path / row.image_rel_path
    target.write_bytes(b"replacement")
    before = files(tmp_path)
    with pytest.raises(FileExistsError):
        command.undo(db_service)
    assert files(tmp_path) == before
    assert service.get_attachment(row.id) is None
    target.unlink()
    command.undo(db_service)
    assert service.get_attachment(row.id).id == row.id


def test_failed_cleanup_aborts_command(images, db_service, monkeypatch, tmp_path):
    service, paths = images
    fail_insert(db_service)
    unlink = Path.unlink
    blocked = True

    def fail_once(path, **kwargs):
        nonlocal blocked
        if blocked and path.suffix == ".webp":
            blocked = False
            raise PermissionError("locked")
        return unlink(path, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_once)
    result = AddImagesCommand("event", "owner", paths).execute(db_service)
    assert not result.success
    assert "Recovery failed" in result.message
    assert not service.get_attachments("event", "owner")
    assert not files(tmp_path)
