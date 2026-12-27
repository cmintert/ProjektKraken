"""Partial uploads in private storage outside worlds. No network or authority."""

import hashlib
import re
import secrets
import tempfile
from pathlib import Path
from threading import RLock

from src.core.mcp_access import McpFailure
from src.services.mcp_inbox import MAX_BYTES

_PREFIX = "upload-"


class Upload:
    """One declared file, appended in order and readable only when it matches.

    The open handle owns the file. The operating system removes it when the
    handle closes, including after a crash, and no path is ever reopened.
    """

    def __init__(self, folder: Path, size: int, sha256: str) -> None:
        """Fix the length and digest before accepting any bytes."""
        if type(size) is not int or not 0 < size <= MAX_BYTES:
            raise McpFailure("INVALID_ARGUMENT", "UPLOAD_LIMIT")
        sha256 = sha256.lower() if isinstance(sha256, str) else ""
        if not re.fullmatch("[0-9a-f]{64}", sha256):
            raise McpFailure("INVALID_ARGUMENT", "UPLOAD_DIGEST_FORMAT")
        self.size, self.sha256 = size, sha256
        self.token = secrets.token_urlsafe(24)
        self.received = 0
        self.lock = RLock()
        try:
            self._stream = tempfile.TemporaryFile(prefix=_PREFIX, dir=folder)
        except OSError as error:
            raise McpFailure("UNAVAILABLE", "UPLOAD_STORAGE") from error

    def accepts(self, token: str) -> bool:
        """Compare the credential that authorises only this upload."""
        return secrets.compare_digest(token.encode(), self.token.encode())

    @property
    def active(self) -> bool:
        """Report whether the partial file still exists."""
        return not self._stream.closed

    def _require_active(self) -> None:
        if not self.active:
            raise McpFailure("NOT_FOUND", "UPLOAD_ENDED")

    def append(self, offset: int, data: bytes) -> int:
        """Add bytes at the current end. A stale offset changes nothing."""
        with self.lock:
            self._require_active()
            if offset != self.received:
                raise McpFailure("CONFLICT", "UPLOAD_OFFSET")
            if offset + len(data) > self.size:
                self.discard()
                raise McpFailure("INVALID_ARGUMENT", "UPLOAD_TOO_LONG")
            try:
                self._stream.seek(offset)
                self._stream.write(data)
                self._stream.flush()
            except OSError as error:
                self.discard()
                raise McpFailure("UNAVAILABLE", "UPLOAD_STORAGE") from error
            self.received += len(data)
            return self.received

    def read(self) -> bytes:
        """Return the complete file only if its digest matches the declaration."""
        with self.lock:
            self._require_active()
            if self.received != self.size:
                raise McpFailure("CONFLICT", "UPLOAD_INCOMPLETE")
            try:
                self._stream.seek(0)
                data = self._stream.read(self.size + 1)
            except OSError as error:
                self.discard()
                raise McpFailure("UNAVAILABLE", "UPLOAD_STORAGE") from error
            if hashlib.sha256(data).hexdigest() != self.sha256:
                self.discard()
                raise McpFailure("INVALID_ARGUMENT", "UPLOAD_DIGEST")
            return data

    def discard(self) -> None:
        """Remove the file. Repeated calls are harmless."""
        with self.lock:
            try:
                self._stream.close()
            except OSError:
                # A failed flush still closes the handle, which removes the file.
                pass


def sweep(folder: Path) -> None:
    """Remove files that outlived their process, for example after a power cut.

    Deleting the name of a live upload is safe because its handle stays valid.
    """
    for path in folder.glob(_PREFIX + "*"):
        try:
            path.unlink()
        except OSError:
            continue
