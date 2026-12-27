"""Exercise the frozen upload route, private storage and image decoders."""

import hashlib
import io
import os
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from src.integrations.mcp.discovery import SessionDiscovery
from src.integrations.mcp.server import LocalMcpServer
from src.services.mcp_session import McpSession
from src.services.mcp_upload_command import upload_command
from src.services.mcp_uploads import Upload

_EDGE = 900
_PART = 1_200_000
_OWNER = ("package-probe", "session", 1)


def _require(condition: object, message: str) -> None:
    if not condition:
        raise RuntimeError(f"Packaged upload failed: {message}")


def _until(condition: Callable[[], object], message: str) -> None:
    limit = time.monotonic() + 10
    while not condition():
        _require(time.monotonic() < limit, message)
        time.sleep(0.01)


def _picture() -> bytes:
    result = io.BytesIO()
    pixels = os.urandom(_EDGE * _EDGE * 3)
    Image.frombytes("RGB", (_EDGE, _EDGE), pixels).save(result, "PNG", compress_level=0)
    return result.getvalue()


class _Probe:
    """One private sharing session that no other client can discover."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.data = _picture()
        self.path = root / "artwork.png"
        self.path.write_bytes(self.data)
        self.session = McpSession({"world_id": "package-probe"}, lambda _r: None)
        self.auth = self.session.authority
        self.auth.request(_OWNER[0], _OWNER[1], "reviewed", ["media"])
        self.auth.decide(_OWNER[1], "allow", 0)
        ready = threading.Event()
        self.server = LocalMcpServer(
            self.session, SessionDiscovery(root / "mcp"), lambda _r: ready.set()
        )
        self.server.start()
        _require(ready.wait(20) and self.auth.media.port, "server did not start")

    def reserve(self, purpose: str) -> tuple[str, Upload]:
        digest = hashlib.sha256(self.data).hexdigest()
        epoch = self.auth.sessions[_OWNER[1]].epoch
        owner = (_OWNER[0], _OWNER[1], epoch)
        return self.auth.media.reserve_upload(owner, len(self.data), digest, 0, purpose)

    def send_part(self, key: str, upload: Upload) -> socket.socket:
        port = self.auth.media.port
        link = socket.create_connection(("127.0.0.1", port), timeout=10)
        head = (
            f"PATCH /upload/{key} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            f"Authorization: Bearer {upload.token}\r\nUpload-Offset: 0\r\n"
            f"Content-Length: {upload.size}\r\n\r\n"
        )
        link.sendall(head.encode() + self.data[:_PART])
        return link

    def run_command(self, key: str, upload: Upload) -> bytes:
        made = upload_command(self.auth.media.port, key, upload.token, upload.size)
        shell = (
            ["powershell", "-NoProfile", "-Command"]
            if made["shell"] == "powershell"
            else ["sh", "-c"]
        )
        path = str(self.path).replace("'", "''")
        done = subprocess.run(
            [*shell, made["command"].replace("<FILE>", path)],
            capture_output=True,
            timeout=60,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _require(done.stdout.startswith(b"OK "), done.stdout.decode(errors="replace"))
        staged = done.stdout.strip().rpartition(b"=")[2].decode()
        return self.auth.media.jobs[key].images[staged].image

    def end_early(self, end: Callable[[str], None]) -> None:
        key, upload = self.reserve("gallery_image")
        with self.send_part(key, upload):
            _until(lambda: upload.received, "no bytes arrived")
            end(key)
            _require(not upload.active, "partial file survived")
            _require(key not in self.auth.media.jobs, "reservation survived")

    def expire(self, key: str) -> None:
        self.auth.media.jobs[key].expires = 0
        self.auth.media.purge(expired_only=True)

    def close(self) -> None:
        self.server.stop()
        self.server.join(10)


def probe_uploads() -> dict[str, object]:
    """Resume, stage and cancel uploads without opening or changing a world."""
    with TemporaryDirectory(prefix="kraken-upload-probe-") as temp:
        probe = _Probe(Path(temp))
        try:
            key, upload = probe.reserve("gallery_image")
            probe.send_part(key, upload).close()
            _until(lambda: upload.received == _PART, "partial data was lost")
            gallery = probe.run_command(key, upload)
            _require(gallery[8:12] == b"WEBP", "gallery image was not converted")
            key, upload = probe.reserve("map_background")
            _require(probe.run_command(key, upload) == probe.data, "map bytes changed")
            probe.auth.media.purge()
            probe.end_early(probe.expire)
            probe.end_early(lambda _key: probe.auth.decide(_OWNER[1], "revoke", 1))
        finally:
            probe.close()
    return {
        "resumed_from": _PART,
        "bytes": len(probe.data),
        "gallery_converted": True,
        "map_unchanged": True,
        "expiry_removed_file": True,
        "revocation_removed_file": True,
    }
