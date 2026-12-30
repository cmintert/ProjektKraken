"""Private staged images and reversible publication of gallery assets."""

import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path
from uuid import uuid4

from src.core.image_attachment import ImageAttachment
from src.core.mcp_access import McpFailure
from src.services.asset_store import AssetStore
from src.services.command_transactions import after_command
from src.services.mcp_map_images import recover_maps
from src.services.mcp_media import QUOTA, Picture
from src.services.repositories.attachment_repository import AttachmentRepository


def pending_bytes(conn: sqlite3.Connection, client: str) -> int:
    """Budget durable proposals alongside temporary jobs for this client."""
    used = conn.execute(
        "SELECT COALESCE(SUM(length(image)+length(thumb)+length(preview)),0) FROM mcp_media WHERE state='pending' AND client=?",
        (client,),
    ).fetchone()[0]
    return int(used)


def reserve(conn: sqlite3.Connection, client: str, images: dict[str, Picture]) -> None:
    """Transfer submitted images to durable proposal ownership."""
    if not images:
        return
    used = pending_bytes(conn, client)
    if used + sum(im.size for im in images.values()) > QUOTA:
        raise McpFailure("CONFLICT", "MEDIA_QUOTA")
    for key, im in images.items():
        save(conn, key, client, "pending", im)


def save(
    conn: sqlite3.Connection, key: str, client: str, state: str, im: Picture
) -> None:
    """Store sanitized bytes under a private lifecycle state."""
    conn.execute(
        "INSERT INTO mcp_media VALUES(?,?,?,?,?,?,?,?)",
        (key, client, state, im.width, im.height, im.image, im.thumb, im.preview),
    )


def load(conn: sqlite3.Connection, key: str, client: str, state: str) -> Picture:
    """Require matching client and lifecycle state."""
    row = conn.execute(
        "SELECT image,thumb,preview,width,height FROM mcp_media WHERE id=? AND client=? AND state=?",
        (key, client, state),
    ).fetchone()
    if not row:
        raise McpFailure("CONFLICT", "MISSING_MEDIA")
    return Picture(*row)


def release(
    conn: sqlite3.Connection, keys: set[str], client: str, state: str = "pending"
) -> None:
    """Release only the selected private records."""
    for key in keys:
        conn.execute(
            "DELETE FROM mcp_media WHERE id=? AND client=? AND state=?",
            (key, client, state),
        )


def _paths(store: AssetStore, kind: str, owner: str, key: str) -> tuple[Path, Path]:
    if (
        kind not in ("entity", "event")
        or not re.fullmatch(r"[a-zA-Z0-9_-]+", owner)
        or not re.fullmatch("[a-f0-9]{32}", key)
    ):
        raise ValueError("Invalid gallery identity")

    def target(thumb: bool) -> Path:
        path = store.get_owner_dir(kind, owner, thumb) / ("mcp-" + key + ".webp")
        if (
            path.resolve() != path
            or path.is_symlink()
            or any(p.is_junction() for p in path.parents)
        ):
            raise ValueError("Invalid managed directory")
        return path

    return target(False), target(True)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _journal(store: AssetStore, attachment: ImageAttachment, im: Picture) -> Path:
    folder = store.project_root / ".mcp-recovery"
    if folder.resolve() != folder or folder.is_junction():
        raise ValueError("Invalid recovery location")
    folder.mkdir(exist_ok=True)
    entry = folder / (uuid4().hex + ".json")
    draft = entry.with_suffix(".draft")
    with draft.open("x", encoding="utf-8") as file:
        json.dump(
            [
                attachment.owner_type,
                attachment.owner_id,
                attachment.id,
                _digest(im.image),
                _digest(im.thumb),
            ],
            file,
        )
        file.flush()
        os.fsync(file.fileno())
    draft.rename(entry)
    return entry


MAX_JOURNAL_BYTES = 4096


def _cleanup(entry: Path, store: AssetStore, repo: AttachmentRepository) -> None:
    if entry.is_symlink() or entry.stat().st_size > MAX_JOURNAL_BYTES:
        raise ValueError("Invalid recovery record")
    kind, owner, key, main, thumb = json.loads(entry.read_text(encoding="utf-8"))
    paths = _paths(store, kind, owner, key)
    entry.with_suffix(".part").unlink(missing_ok=True)
    if not repo.get(key):
        for path, expected in zip(paths, (main, thumb), strict=True):
            if path.exists():
                if _digest(path.read_bytes()) != expected:
                    raise ValueError("Independent gallery file retained")
                path.unlink()
    entry.unlink()


def recover(store: AssetStore, repo: AttachmentRepository) -> None:
    """Reconcile interrupted writes against SQLite after journal recovery."""
    folder = store.project_root / ".mcp-recovery"
    if folder.resolve() == folder and not folder.is_junction():
        for draft in folder.glob("*.draft"):
            if re.fullmatch("[a-f0-9]{32}", draft.stem):
                draft.unlink()
        for entry in folder.glob("*.json"):
            _cleanup(entry, store, repo)
        recover_maps(store.project_root, repo._require_connection())


def publish(
    store: AssetStore,
    repo: AttachmentRepository,
    attachment: ImageAttachment,
    im: Picture,
) -> None:
    """Create exclusive paths and compensate if any later operation fails."""
    paths = _paths(store, attachment.owner_type, attachment.owner_id, attachment.id)
    if any(p.exists() for p in paths):
        raise FileExistsError("Gallery path already occupied")
    entry = _journal(store, attachment, im)
    after_command(lambda: entry.unlink(), lambda: _cleanup(entry, store, repo))
    for path, content in zip(paths, (im.image, im.thumb), strict=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = entry.with_suffix(".part")
        with temp.open("xb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        if os.name == "nt":
            temp.rename(path)
        else:
            os.link(temp, path)
            temp.unlink()
    attachment.image_rel_path, attachment.thumb_rel_path = (
        p.relative_to(store.project_root).as_posix() for p in paths
    )
    repo.insert(attachment)


def retire(
    store: AssetStore, repo: AttachmentRepository, attachment: ImageAttachment
) -> Picture:
    """Keep redo content in the same transaction. Remove files only after commit."""
    image, thumb = _paths(
        store, attachment.owner_type, attachment.owner_id, attachment.id
    )
    if not attachment.resolution:
        raise ValueError("Unknown image dimensions")
    im = Picture(image.read_bytes(), thumb.read_bytes(), b"", *attachment.resolution)
    entry = _journal(store, attachment, im)
    after_command(lambda: _cleanup(entry, store, repo), lambda: entry.unlink())
    repo.delete(attachment.id)
    return im


def content_digest(im: Picture) -> str:
    """Identify the final managed image and thumbnail."""
    return _digest(im.image + im.thumb)
