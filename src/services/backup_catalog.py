"""Backup catalogue, serialized publication and conservative retention."""

import hashlib
import json
import logging
import os
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.world import World, canonical_path
from src.services.database_restore_service import verify_database

logger = logging.getLogger(__name__)


class BackupType(Enum):
    """Snapshot schedules."""

    AUTO_SAVE = "auto"
    DAILY = "daily"
    WEEKLY = "weekly"
    MANUAL = "manual"


@dataclass
class BackupMetadata:
    """An indexed snapshot or a protected discovery without verified ownership."""

    backup_path: Path
    backup_type: BackupType
    timestamp: datetime
    size: int
    checksum: str
    description: str = ""
    source_id: str = ""
    status: str = ""

    def to_dict(self) -> dict:
        """Keep the original JSON fields readable by older installations."""
        return vars(self) | {
            "backup_path": str(self.backup_path),
            "backup_type": self.backup_type.value,
            "timestamp": self.timestamp.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BackupMetadata":
        """Legacy rows have no reliable source identity."""
        return cls(
            Path(data["backup_path"]),
            BackupType(data["backup_type"]),
            datetime.fromisoformat(data["timestamp"]),
            int(data["size"]),
            data["checksum"],
            data.get("description", ""),
            data.get("source_id", ""),
            data.get("status", ""),
        )


def source_key(database: Path, world_id: str = "") -> str:
    """Distinguish copied manifests while keeping absolute paths out of names."""
    database = database.resolve()
    manifest = database.parent / "world.json"
    if (
        not world_id
        and manifest.is_file()
        and manifest.resolve().parent == database.parent
    ):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if data.get("id"):
            world = World.inspect(database.parent)
            if world and world.resolve_database_path() == database:
                world_id = world.id
    return hashlib.sha256(
        f"{world_id}\0{canonical_path(database)}".encode()
    ).hexdigest()


def checksum(path: Path) -> str:
    """Hash the exact published bytes."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def locked(root: Path) -> Iterator[None]:
    """Use SQLite's process locks only. No catalogue data lives in this file."""
    root.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(root / ".backup.lock", timeout=10)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        yield


def directory(root: Path, kind: BackupType) -> Path:
    """Only direct children of the configured directory are managed."""
    folder = root.resolve() / kind.value
    if folder.resolve() != folder:
        raise ValueError(f"Redirected backup directory: {folder}")
    folder.mkdir(exist_ok=True)
    return folder


def write_index(folder: Path, rows: list[BackupMetadata]) -> None:
    """Publish a complete index or leave the previous version intact."""
    with TemporaryDirectory(dir=folder) as stage:
        temp = Path(stage) / "index"
        with temp.open("w", encoding="utf-8") as stream:
            json.dump([row.to_dict() for row in rows], stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(folder / ".backup_index.json")


def _entries(folder: Path, kind: BackupType) -> dict[Path, list[BackupMetadata]]:
    entries: dict[Path, list[BackupMetadata]] = defaultdict(list)
    index = folder / ".backup_index.json"
    if index.exists():
        data = json.loads(index.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Invalid backup index")
        for record in data:
            row = BackupMetadata.from_dict(record)
            path = row.backup_path.absolute()
            if (
                path.parent != folder
                or path.resolve() != path
                or path.is_symlink()
                or path.suffix != ".kraken"
                or row.backup_type != kind
            ):
                raise ValueError(f"Unexpected backup path in index: {path}")
            if path.is_file():
                row.backup_path = path
                entries[path].append(row)
    return entries


def _match(path: Path, records: list[BackupMetadata]) -> BackupMetadata:
    digest = checksum(path)
    matches = [
        r for r in records if r.checksum == digest and r.size == path.stat().st_size
    ]
    row = max(matches or records, key=lambda r: r.timestamp)
    if not matches:
        row.status = "checksum mismatch"
    elif len({r.source_id for r in matches}) != 1:
        row.status = "ambiguous"
    elif not row.source_id:
        row.status = row.status or "legacy"
    elif not re.fullmatch(r"[a-f0-9]{64}", row.source_id) or not re.search(
        rf"_{row.source_id[:12]}_[a-f0-9]{{32}}\.kraken$", path.name
    ):
        row.status = "ambiguous"
    if row.status:
        row.source_id = ""
    return row


def read_index(
    folder: Path,
    kind: BackupType,
    *,
    strict: bool = True,
    source: str = "",
    duplicates_only: bool = False,
) -> list[BackupMetadata]:
    """Discover published snapshots after interruptions without assigning ownership."""
    try:
        entries = _entries(folder, kind)
    except (OSError, ValueError, KeyError, TypeError):
        if strict:
            raise
        logger.exception(
            "Unreadable backup index in %s. Showing verified files.", folder
        )
        entries = {}
    rows = []
    for path, records in entries.items():
        unrelated = source and records[0].source_id != source
        if len(records) == 1 and (duplicates_only or unrelated):
            rows.append(records[0])
        else:
            rows.append(_match(path, records))
    for path in folder.glob("*.kraken"):
        if path in entries or path.is_symlink() or not path.is_file():
            continue
        try:
            verify_database(path)
            stat = path.stat()
            rows.append(
                BackupMetadata(
                    path,
                    kind,
                    datetime.fromtimestamp(stat.st_mtime),
                    stat.st_size,
                    checksum(path),
                    status="recovered",
                )
            )
        except (OSError, ValueError, sqlite3.Error):
            logger.warning("Cannot verify unindexed snapshot %s", path)
    return rows


def prune(
    folder: Path,
    rows: list[BackupMetadata],
    source: str,
    limit: int,
    newest: BackupMetadata | None = None,
) -> None:
    """Keep distinct periods for one source. Never prune unassigned files."""
    if limit == 0:
        # Older manual settings allowed zero. Always keep a usable snapshot.
        limit = 1
    if limit < -1:
        return
    candidates = [r for r in rows if r.source_id == source and not r.status]
    candidates.sort(key=lambda r: (r is newest, r.timestamp), reverse=True)
    periods: set[object] = set()
    removed = set()
    for row in candidates:
        period: object = row.backup_path
        if row.backup_type == BackupType.DAILY:
            period = row.timestamp.date()
        elif row.backup_type == BackupType.WEEKLY:
            period = row.timestamp.isocalendar()[:2]
        if period not in periods and (limit == -1 or len(periods) < limit):
            periods.add(period)
            continue
        path = row.backup_path
        try:
            if (
                path.resolve() == path
                and not path.is_symlink()
                and checksum(path) == row.checksum
            ):
                path.unlink()
                removed.add(path)
        except OSError:
            logger.exception("Could not remove expired backup %s", path)
    if removed:
        write_index(folder, [r for r in rows if r.backup_path not in removed])
