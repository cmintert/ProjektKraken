"""Recovery and isolation checks using file-backed snapshots."""

import argparse
import json
import multiprocessing
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from src.cli.backup import list_backups
from src.core.backup_config import BackupConfig
from src.services import backup_catalog as catalog
from src.services.backup_service import BackupService, BackupType

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "first"
    folder.mkdir()
    path = folder / "world.kraken"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE sample (value TEXT)")
    (folder / "world.json").write_text(
        json.dumps({"id": "shared", "db_filename": path.name})
    )
    return path


@pytest.fixture
def backups(tmp_path):
    return BackupService(
        BackupConfig(
            backup_dir=tmp_path / "copies",
            auto_save_retention_count=1,
            daily_retention_count=1,
            weekly_retention_count=1,
        )
    )


@pytest.mark.parametrize(
    "kind", [BackupType.DAILY, BackupType.WEEKLY, BackupType.AUTO_SAVE]
)
def test_isolated_replacement(source, backups, tmp_path, kind, monkeypatch, capsys):
    second = shutil.copytree(source.parent, tmp_path / "copy") / source.name
    original = backups.create_backup(source, kind)
    other = backups.create_backup(second, kind)
    latest = backups.create_backup(source, kind)
    assert original.backup_path != latest.backup_path
    assert not original.backup_path.exists()
    assert {row.backup_path for row in backups.list_backups()} == {
        latest.backup_path,
        other.backup_path,
    }
    monkeypatch.setattr("src.cli.backup.BackupService", lambda: backups)
    assert list_backups(argparse.Namespace(database=str(source), verbose=True)) == 0
    output = capsys.readouterr().out
    assert latest.backup_path.name in output and other.backup_path.name not in output
    moved = source.parent.rename(tmp_path / "moved") / source.name
    assert backups.create_backup(moved, kind).source_id != latest.source_id
    assert latest.backup_path.exists()


@pytest.mark.parametrize("failure", ["snapshot", "index", "delete"])
def test_failed_publication(source, backups, monkeypatch, failure):
    old = backups.create_backup(source, BackupType.DAILY)
    replace, unlink = Path.replace, Path.unlink

    def publish(path, target):
        if path.name == failure:
            raise OSError("publication failed")
        return replace(path, target)

    def expire(path, **kwargs):
        if failure == "delete" and path == old.backup_path:
            raise PermissionError("locked")
        return unlink(path, **kwargs)

    monkeypatch.setattr(Path, "replace", publish)
    monkeypatch.setattr(Path, "unlink", expire)
    result = backups.create_backup(source, BackupType.DAILY)
    assert bool(result) == (failure == "delete")
    assert old.backup_path.exists()
    rows = backups.list_backups()
    assert len(rows) == (1 if failure == "snapshot" else 2)
    if failure == "index":
        recovered = next(row for row in rows if row.status == "recovered")
        assert not recovered.source_id
        assert backups.restore_backup(
            recovered.backup_path, source.parent / "restored.kraken"
        )


def test_legacy_and_mismatch_are_protected(source, backups):
    row = backups.create_backup(source, BackupType.DAILY)
    index = row.backup_path.parent / ".backup_index.json"
    legacy = row.to_dict()
    legacy.pop("source_id")
    index.write_text(
        json.dumps([legacy, legacy | {"checksum": "stale", "timestamp": "2099-01-01"}])
    )
    assert [item.checksum for item in backups.list_backups()] == [row.checksum]
    current = backups.create_backup(source, BackupType.DAILY)
    assert row.backup_path.exists()
    with closing(sqlite3.connect(current.backup_path)) as db:
        db.execute("CREATE TABLE changed (value TEXT)")
    assert backups.create_backup(source, BackupType.DAILY)
    assert {item.status for item in backups.list_backups()} == {
        "legacy",
        "checksum mismatch",
        "",
    }
    index.write_text("[")
    assert backups.create_backup(source, BackupType.DAILY) is None
    assert index.read_text() == "["
    assert len(backups.list_backups()) == 3


def _writer(root, source, ready, start):
    service = BackupService(BackupConfig(backup_dir=root))
    ready.set()
    assert start.wait(15)
    assert service.create_backup(source)


def _exit_locked(root):
    with catalog.locked(root):
        os._exit(7)


def test_process_lock_released_after_exit_and_concurrent_writes(backups, source):
    ctx = multiprocessing.get_context("spawn")
    root = backups.config.backup_dir
    interrupted = ctx.Process(target=_exit_locked, args=(root,))
    interrupted.start()
    interrupted.join(20)
    assert interrupted.exitcode == 7
    start = ctx.Event()
    ready = [ctx.Event(), ctx.Event()]
    writers = [
        ctx.Process(target=_writer, args=(root, source, event, start))
        for event in ready
    ]
    for writer in writers:
        writer.start()
    assert all(event.wait(20) for event in ready)
    start.set()
    for writer in writers:
        writer.join(20)
        assert writer.exitcode == 0
    rows = backups.list_backups()
    assert len(rows) == 2 and all(row.source_id for row in rows)


def test_verify_missing_and_empty(backups, tmp_path):
    path = tmp_path / "missing.kraken"
    assert not backups.verify_backup(path)
    assert not path.exists()
    path.touch()
    assert not backups.verify_backup(path)


def test_reused_database_location_and_external_copies(backups, source, tmp_path):
    backups.config.external_backup_path = tmp_path / "external"
    original = backups.create_backup(source, BackupType.DAILY)
    manifest = source.parent / "world.json"
    manifest.write_text(json.dumps({"id": "new", "db_filename": source.name}))
    current = backups.create_backup(source, BackupType.DAILY)
    assert current.source_id != original.source_id
    assert original.backup_path.exists()
    for row in (original, current):
        copy = tmp_path / "external" / "daily" / row.backup_path.name
        assert catalog.checksum(copy) == row.checksum


def test_zero_manual_limit_keeps_newest(backups, source):
    backups.config.manual_retention_count = 0
    first = backups.create_backup(source)
    latest = backups.create_backup(source)
    assert latest.backup_path.exists()
    assert not first.backup_path.exists()
