"""Local image handoff beneath one user-approved folder. No caller-supplied source filenames."""

import hashlib
import os
import secrets
import stat
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from src.core.mcp_access import McpFailure

Identity = tuple[int, int]
CHALLENGE_SECONDS = 120
MAX_PATH_LENGTH = 4096
MAX_BYTES = 32 * 1024 * 1024


def _fail(reason: str = "INBOX_UNAVAILABLE") -> McpFailure:
    return McpFailure("UNAVAILABLE", reason)


def _identity(path: Path, *, directory: bool = True) -> Identity:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise _fail()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise _fail()
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise _fail()
    if not info.st_ino:
        raise _fail()
    return info.st_dev, info.st_ino


def _local(value: str) -> Path:
    if not value or len(value) > MAX_PATH_LENGTH or value.startswith(("\\\\", "//")):
        raise _fail()
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or path == Path(path.anchor):
        raise _fail()
    if os.name == "nt":
        import ctypes

        if path.drive.startswith("\\\\") or os.path.isreserved(path):
            raise _fail()
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3):
            raise _fail()
    return path


def _directory(path: Path) -> Identity:
    for parent in reversed(path.parents):
        _identity(parent)
    return _identity(path)


@dataclass(frozen=True)
class ApprovedParent:
    """Persist only this user-selected location and its filesystem identity."""

    path: Path
    identity: Identity

    @classmethod
    def select(cls, value: str) -> "ApprovedParent":
        """Capture a native selection outside the UI thread."""
        path = _local(value)
        return cls(path, _directory(path))

    def workspace(self, value: str) -> Path:
        """Reject unrelated paths before touching candidate files."""
        path = _local(value)
        if not path.is_relative_to(self.path):
            raise _fail("INBOX_OUTSIDE_PARENT")
        if _directory(self.path) != self.identity:
            raise _fail("INBOX_PARENT_CHANGED")
        _directory(path)
        if not path.resolve(strict=True).is_relative_to(self.path.resolve(strict=True)):
            raise _fail("INBOX_OUTSIDE_PARENT")
        return path


def _delete_windows(path: Path, expected: Identity, directory: bool) -> None:
    """Mark the verified Windows handle for deletion without reopening its name."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.restype = wintypes.HANDLE
    create.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    # DELETE | FILE_READ_ATTRIBUTES, share reads only, OPEN_EXISTING,
    # FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS.
    handle = create(str(path), 0x10080, 1, None, 3, 0x02200000, None)
    if handle == ctypes.c_void_p(-1).value:
        return
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise
    try:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != expected:
            return
        if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            return
        # FileDispositionInfo rejects non-empty directories.
        delete = wintypes.BOOL(True)
        kernel.SetFileInformationByHandle(
            wintypes.HANDLE(handle), 4, ctypes.byref(delete), ctypes.sizeof(delete)
        )
    finally:
        os.close(fd)


def _discard_posix(path: Path, folder_id: Identity, file_id: Identity) -> None:
    """Claim the entry in private storage before deciding whether to unlink it."""
    if sys.platform == "win32":
        raise _fail()
    parent = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(parent)
        if (info.st_dev, info.st_ino) != folder_id:
            return
        # A cross-device rename fails closed. Never recursively clean this
        # directory: a raced replacement must survive even if restoration fails.
        private = Path(tempfile.mkdtemp(prefix="kraken-retire-"))
        claimed = private / path.name
        try:
            os.rename(path.name, claimed, src_dir_fd=parent)
            moved = claimed.lstat()
            if (moved.st_dev, moved.st_ino) != file_id or moved.st_nlink != 1:
                # Restore without overwriting a subsequent arrival.
                os.link(claimed, path.name, dst_dir_fd=parent, follow_symlinks=False)
            claimed.unlink()
        finally:
            private.rmdir()
    finally:
        os.close(parent)


@dataclass(frozen=True)
class InboxFile:
    """A precreated single-use file. Never follow or remove replacements."""

    path: Path
    folder_id: Identity
    file_id: Identity
    size: int
    sha256: str = ""

    @classmethod
    def create(
        cls, folder: Path, folder_id: Identity, size: int, sha256: str = ""
    ) -> "InboxFile":
        """Reserve an empty file for in-place writes only."""
        if _directory(folder) != folder_id:
            raise _fail()
        path = folder / (uuid4().hex + ".transfer")
        with path.open("xb") as stream:
            info = os.fstat(stream.fileno())
        return cls(path, folder_id, (info.st_dev, info.st_ino), size, sha256.lower())

    def check(self) -> None:
        """Reject a substituted file, partial copy or changed directory."""
        if _directory(self.path.parent) != self.folder_id:
            raise _fail()
        if _identity(self.path, directory=False) != self.file_id:
            raise _fail()
        if self.path.stat().st_size != self.size:
            raise _fail("INBOX_INCOMPLETE")

    def read(self) -> bytes:
        """Check the opened handle as well as both path snapshots."""
        if not 0 < self.size <= MAX_BYTES:
            raise McpFailure("INVALID_ARGUMENT", "IMAGE_LIMIT")
        self.check()
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        if sys.platform != "win32":
            flags |= os.O_NONBLOCK | os.O_NOFOLLOW
        with os.fdopen(os.open(self.path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(before.st_mode)
                or (before.st_dev, before.st_ino) != self.file_id
                or before.st_nlink != 1
            ):
                raise _fail()
            data = stream.read(self.size + 1)
            if (
                len(data) != self.size
                or os.fstat(stream.fileno()).st_mtime_ns != before.st_mtime_ns
            ):
                raise _fail("INBOX_INCOMPLETE")
        self.check()
        if self.sha256 and hashlib.sha256(data).hexdigest() != self.sha256:
            raise McpFailure("INVALID_ARGUMENT", "IMAGE_DIGEST")
        return data

    def discard(self, *, retire: bool = False) -> None:
        """Leave foreign or replaced files untouched."""
        try:
            if _directory(self.path.parent) != self.folder_id:
                return
            try:
                if _identity(self.path, directory=False) == self.file_id:
                    if os.name == "nt":
                        _delete_windows(self.path, self.file_id, False)
                    else:
                        _discard_posix(self.path, self.folder_id, self.file_id)
            except FileNotFoundError:
                pass
            # POSIX rmdir cannot target a verified handle. Leave empty
            # workspace folders in place instead of removing a replacement.
            if retire and os.name == "nt":
                _delete_windows(self.path.parent, self.folder_id, True)
        except (OSError, McpFailure):
            return


@dataclass
class Transfer:
    """One verified workspace per authenticated session."""

    client: str
    parent: ApprovedParent
    workspace: Path
    token: str
    challenge: InboxFile
    nonce: str
    expires: float
    ready: bool = False


class McpImageInbox:
    """One sharing generation. Guard state separately from filesystem work."""

    def __init__(self) -> None:
        """Start with no verified workspaces."""
        self.parent: ApprovedParent | None = None
        self.sessions: dict[str, Transfer] = {}
        self.lock = RLock()

    def status(self, client: str, sid: str) -> str:
        """Return a path-free public status."""
        with self.lock:
            if self.parent is None:
                return "unconfigured"
            item = self.sessions.get(sid)
            if item and item.client != client:
                return "unverified"
            if item and item.ready:
                return "ready"
            if item and item.expires > time.monotonic():
                return "waiting"
            return "unverified"

    def prepare(self, client: str, sid: str, workspace: str) -> Transfer:
        """Prepare a fresh proof target beneath the selected local parent."""
        with self.lock:
            parent = self.parent
        if not parent:
            raise _fail("INBOX_NOT_CONFIGURED")
        path = parent.workspace(workspace)
        root = path / ".kraken-inbox"
        # On Windows 0700 overrides inherited workspace ACLs and excludes
        # restricted client tokens. Preserve the approved workspace ACL.
        mode = 0o777 if os.name == "nt" else 0o700
        root.mkdir(mode=mode, exist_ok=True)
        _directory(root)
        folder = root / uuid4().hex
        folder.mkdir(mode=mode)
        nonce = secrets.token_hex(24)
        challenge = InboxFile.create(folder, _directory(folder), len(nonce))
        return Transfer(
            client,
            parent,
            path,
            uuid4().hex,
            challenge,
            nonce,
            time.monotonic() + CHALLENGE_SECONDS,
        )

    def lookup(self, client: str, sid: str, token: str, *, ready: bool) -> Transfer:
        """Bind every reservation to its authenticated client and current workspace."""
        with self.lock:
            item = self.sessions.get(sid)
            if (
                not item
                or item.client != client
                or item.token != token
                or item.parent != self.parent
            ):
                raise _fail("INBOX_VERIFY_REQUIRED")
            if item.ready != ready or (not ready and time.monotonic() >= item.expires):
                raise _fail("INBOX_VERIFY_REQUIRED")
            return item

    def exchange(
        self, client: str, sid: str, tool: str, args: dict[str, Any], size: int = 0
    ) -> tuple[Transfer, InboxFile | None]:
        """Run filesystem operations on the worker before final admission."""
        item = None
        try:
            if tool == "prepare_image_transfer":
                return self.prepare(client, sid, args["workspace"]), None
            verify = tool == "verify_image_transfer"
            item = self.lookup(client, sid, args["transfer_id"], ready=not verify)
            item.parent.workspace(str(item.workspace))
            proof = item.challenge
            if verify:
                if not secrets.compare_digest(proof.read(), item.nonce.encode("ascii")):
                    raise _fail("INBOX_PROOF_FAILED")
                return item, None
            return item, InboxFile.create(
                proof.path.parent, proof.folder_id, size, args.get("sha256") or ""
            )
        except McpFailure as failure:
            if item and failure.reason_code in {
                "INBOX_PARENT_CHANGED",
                "INBOX_UNAVAILABLE",
            }:
                self._invalidate(item)
            raise
        except (OSError, ValueError, RuntimeError) as error:
            if item:
                self._invalidate(item)
            raise _fail() from error

    def _invalidate(self, item: Transfer) -> None:
        """Stop reporting readiness when the verified location disappears."""
        with self.lock:
            item.ready = False
            item.expires = 0
