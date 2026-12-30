"""Publish an assistant's map image so that an interrupted change leaves no file."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path
from uuid import uuid4

from src.services.command_transactions import after_command

_FOLDER = ".mcp-recovery"
_SUFFIX = ".map"
_MAX_RECORD_BYTES = 4096


def _folder(root: Path) -> Path:
    folder = root / _FOLDER
    if folder.resolve() != folder or folder.is_symlink() or folder.is_junction():
        raise ValueError("Invalid recovery location")
    return folder


def record_publication(root: Path, map_id: str, image_path: str, data: bytes) -> None:
    """Note the file before it is written, until the change is complete.

    A normal failure removes the file with the command. The record covers a
    program that ends between writing the file and saving the map.
    """
    folder = _folder(root.resolve())
    folder.mkdir(exist_ok=True)
    entry = folder / (uuid4().hex + _SUFFIX)
    draft = entry.with_suffix(".draft")
    with draft.open("x", encoding="utf-8") as file:
        json.dump([map_id, image_path, hashlib.sha256(data).hexdigest()], file)
        file.flush()
        os.fsync(file.fileno())
    draft.rename(entry)
    after_command(lambda: entry.unlink(), lambda: entry.unlink())


def recover_maps(root: Path, connection: sqlite3.Connection) -> None:
    """Remove images whose map was never saved, and forget completed ones."""
    root = root.resolve()
    folder = _folder(root)
    for entry in folder.glob("*" + _SUFFIX):
        if (
            not re.fullmatch("[a-f0-9]{32}", entry.stem)
            or entry.is_symlink()
            or entry.stat().st_size > _MAX_RECORD_BYTES
        ):
            raise ValueError("Invalid recovery record")
        map_id, image_path, digest = json.loads(entry.read_text(encoding="utf-8"))
        saved = connection.execute(
            "SELECT 1 FROM maps WHERE id=? OR image_path=?", (map_id, image_path)
        ).fetchone()
        path = root / image_path
        maps = root / "assets" / "maps"
        if saved is None and path.exists():
            if path.resolve() != path or path.parent != maps:
                raise ValueError("Invalid managed path")
            if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                path.unlink()
        entry.unlink()
