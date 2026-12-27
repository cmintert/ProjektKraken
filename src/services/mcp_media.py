"""Local handoff of raster files. No tool accepts a path from the caller."""

import hashlib
import json
import logging
import os
import stat
import subprocess
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from src.core.mcp_access import McpFailure
from src.core.paths import get_user_data_path
from src.services.mcp_inbox import MAX_BYTES as MAX_BYTES
from src.services.mcp_inbox import ApprovedParent, InboxFile, McpImageInbox, Transfer
from src.services.mcp_uploads import Upload, sweep


def import_root() -> Path:
    """Keep local imports outside worlds and roaming profiles."""
    if os.name == "nt":
        # The packaged pywin32 shell module ships without type stubs.
        from win32com.shell import shell  # type: ignore[import-untyped]

        return Path(shell.SHGetFolderPath(0, 28, 0, 0)) / "ProjektKraken"
    return Path(get_user_data_path())


QUOTA = 256 * 1024 * 1024
MAX_BATCH = 10
logger = logging.getLogger(__name__)
UPLOAD_PURPOSES = ("gallery_image", "map_background")
TTL = 3600
MAX_JOBS = 64
CLIENT_JOBS = 20
LIMITS = dict(
    formats=["PNG", "JPEG", "WEBP"],
    max_bytes=MAX_BYTES,
    max_pixels=64_000_000,
    max_images=MAX_BATCH,
    quota_bytes=QUOTA,
    expires_seconds=TTL,
    sources=["upload", "reserved_file", "native_picker", "workspace_inbox"],
)
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="KrakenMedia")


@dataclass(frozen=True)
class Picture:
    """Final normalized bytes. Only the metadata is exposed to connectors."""

    image: bytes
    thumb: bytes
    preview: bytes
    width: int
    height: int
    format: str = ""

    @property
    def size(self) -> int:
        """Count all staged bytes."""
        return len(self.image) + len(self.thumb) + len(self.preview)

    def metadata(self) -> dict[str, Any]:
        """Return bounded public image facts."""
        facts: dict[str, Any] = dict(
            width=self.width,
            height=self.height,
            bytes=len(self.image),
            digest=hashlib.sha256(self.image + self.thumb + self.preview).hexdigest(),
        )
        if self.format:
            facts["format"] = self.format
        return facts


def _plain(path: Path) -> bool:
    if path.is_symlink() or path.is_junction():
        return False
    return not (
        path.exists()
        and getattr(path.lstat(), "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _read(path: Path) -> bytes:
    if not all(_plain(p) for p in (path, *path.parents)):
        raise ValueError
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_BYTES:
        raise ValueError
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError
    return data


def _upload_folder() -> Path:
    """Refuse redirected storage before creating or removing any upload."""
    folder = import_root() / "mcp-uploads"
    if not all(_plain(p) for p in (folder, *folder.parents)):
        raise McpFailure("UNAVAILABLE", "UPLOAD_STORAGE")
    return folder


def _sweep_uploads() -> None:
    try:
        sweep(_upload_folder())
    except (OSError, McpFailure):
        return


def discard_abandoned_uploads() -> None:
    """Clean up after an interrupted process without delaying startup."""
    _POOL.submit(_sweep_uploads)


def _helper(flag: str, data: bytes) -> bytes:
    """Isolate untrusted decoding using the packaged connector helper."""
    command = (
        [str(Path(sys.executable).with_name("KrakenMCP.exe")), flag]
        if getattr(sys, "frozen", False)
        else [sys.executable, "-m", "src.services.mcp_image_helper", flag]
    )
    return subprocess.run(
        command,
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=45,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def map_background(data: bytes) -> Picture:
    """Validate a map image and keep its bytes exactly as uploaded."""
    facts = json.loads(_helper("--map-helper", data))
    if "reason" in facts:
        raise McpFailure("INVALID_ARGUMENT", facts["reason"])
    width, height = facts["size"]
    return Picture(data, b"", b"", width, height, facts["format"])


def normalize(path: Path | InboxFile | Upload) -> Picture:
    """Convert one raster file to gallery images without its metadata."""
    raw = _helper(
        "--media-helper", _read(path) if isinstance(path, Path) else path.read()
    )
    header, body = raw.split(b"\n", 1)
    w, h, a, b = json.loads(header)
    if not (0 < a < b < len(body) and a <= MAX_BYTES):
        raise ValueError
    return Picture(body[:a], body[a:b], body[b:], w, h)


@dataclass
class Job:
    """One reservation or asynchronous picker selection."""

    owner: tuple[str, str, int]
    state: str
    path: Path | None = None
    expires: float = field(default_factory=lambda: time.monotonic() + TTL)
    images: dict[str, Picture] = field(default_factory=dict)
    pending_bytes: int = 0
    inbox_file: InboxFile | None = None
    upload: Upload | None = None
    purpose: str = ""
    reason: str = "IMAGE_REJECTED"

    def matches(self, purpose: str, size: int, sha256: str) -> bool:
        """Recognise the same declared file while its result is still usable."""
        return bool(
            self.upload
            and self.status != "failed"
            and self.purpose == purpose
            and (self.upload.size, self.upload.sha256) == (size, str(sha256).lower())
        )

    @property
    def status(self) -> str:
        """Report an upload as failed once its file was rejected."""
        if self.state == "uploading" and self.upload and not self.upload.active:
            return "failed"
        return self.state


class MediaQueue:
    """Share jobs only within the granting session and epoch."""

    def __init__(self) -> None:
        """Initialize per-generation import state."""
        self.jobs: dict[str, Job] = {}
        self.lock = RLock()
        self.inbox = McpImageInbox()
        # The transport announces its loopback port once it is listening.
        self.port = 0

    def reset_transfer(self, sid: str) -> None:
        """Invalidate outstanding transfer files without discarding staged assets."""
        with self.lock, self.inbox.lock:
            old = self.inbox.sessions.pop(sid, None)
            if old:
                _POOL.submit(old.challenge.discard, retire=True)
            for key, job in list(self.jobs.items()):
                if job.owner[1] == sid and job.inbox_file and job.state != "ready":
                    self._drop(key, retire=True)

    def set_parent(self, client: str, parent: ApprovedParent | None) -> None:
        """Only native setup can change the profile's approved root."""
        with self.lock, self.inbox.lock:
            old = self.inbox.parents.get(client)
            if old == parent:
                return
            for sid, item in list(self.inbox.sessions.items()):
                if item.client == client:
                    self.reset_transfer(sid)
            if parent:
                self.inbox.parents[client] = parent
            else:
                self.inbox.parents.pop(client, None)

    def admit_transfer(
        self,
        owner: tuple[str, str, int],
        tool: str,
        item: Transfer,
        reserved: InboxFile | None,
        pending_bytes: int,
    ) -> dict[str, Any]:
        """Publish only after a second authority check under the grant lock."""
        client, sid, _ = owner
        with self.lock, self.inbox.lock:
            if self.inbox.parents.get(client) != item.parent:
                raise McpFailure("UNAVAILABLE", "INBOX_PARENT_CHANGED")
            if tool == "prepare_image_transfer":
                self.reset_transfer(sid)
                self.inbox.sessions[sid] = item
                return dict(
                    transfer_id=item.token,
                    state="waiting",
                    destination=str(item.challenge.path),
                    challenge=item.nonce,
                )
            self.inbox.lookup(client, sid, item.token, ready=reserved is not None)
            if reserved is None:
                item.ready = True
                _POOL.submit(item.challenge.discard)
                return dict(transfer_id=item.token, state="ready")
            self.purge(expired_only=True)
            self._capacity(client)
            key = uuid4().hex
            self.jobs[key] = Job(
                owner, "reserved", pending_bytes=pending_bytes, inbox_file=reserved
            )
            return dict(import_id=key, state="reserved", destination=str(reserved.path))

    def _capacity(self, client: str) -> None:
        if (
            len(self.jobs) >= MAX_JOBS
            or sum(job.owner[0] == client for job in self.jobs.values()) >= CLIENT_JOBS
        ):
            raise McpFailure("BUSY")

    def _used(self, client: str, skip: Job | None = None) -> int:
        """Count staged images and declared uploads against one client."""
        return sum(
            sum(image.size for image in job.images.values())
            + (job.upload.size if job.upload and job.upload.active else 0)
            for job in self.jobs.values()
            if job.owner[0] == client and job is not skip
        )

    def reserve_upload(
        self,
        owner: tuple[str, str, int],
        size: int,
        sha256: str,
        pending_bytes: int = 0,
        purpose: str = "gallery_image",
    ) -> tuple[str, Upload]:
        """Admit one declared file within the shared quota and job limits."""
        if purpose not in UPLOAD_PURPOSES:
            raise McpFailure("INVALID_ARGUMENT", "UPLOAD_PURPOSE")
        with self.lock:
            self.purge(expired_only=True)
            for key, job in self.jobs.items():
                if job.owner == owner and job.matches(purpose, size, sha256):
                    # Preparing the same file again resumes it from its offset.
                    assert job.upload
                    return key, job.upload
            self._capacity(owner[0])
            folder = _upload_folder()
            try:
                folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            except OSError as error:
                raise McpFailure("UNAVAILABLE", "UPLOAD_STORAGE") from error
            upload = Upload(folder, size, sha256)
            if self._used(owner[0]) + pending_bytes + size > QUOTA:
                upload.discard()
                raise McpFailure("BUSY", "UPLOAD_QUOTA")
            key = uuid4().hex
            self.jobs[key] = Job(
                owner,
                "uploading",
                pending_bytes=pending_bytes,
                upload=upload,
                purpose=purpose,
            )
            return key, upload

    def find_upload(self, key: str, token: str) -> tuple[Job, Upload]:
        """Resolve an upload by its own credential, without revealing others."""
        with self.lock:
            self.purge(expired_only=True)
            job = self.jobs.get(key)
            if not job or not job.upload or not job.upload.accepts(token):
                raise McpFailure("NOT_FOUND", "UPLOAD_ENDED")
            return job, job.upload

    def stage_upload(self, key: str) -> None:
        """Process a verified upload once, however often it is completed."""
        with self.lock:
            job = self.jobs[key]
            if job.state == "uploading" and job.upload:
                job.state = "processing"
                _POOL.submit(self._process, key, job, [job.upload])

    def _drop(self, key: str, *, retire: bool = False) -> None:
        job = self.jobs.pop(key)
        if job.inbox_file:
            _POOL.submit(job.inbox_file.discard, retire=retire)
        if job.upload:
            job.upload.discard()
        if job.path and all(_plain(p) for p in job.path.parents):
            try:
                job.path.unlink(missing_ok=True)
            except OSError:
                pass

    def purge(self, sid: str | None = None, *, expired_only: bool = False) -> None:
        """Forget expired jobs or invalidate a session."""
        with self.lock, self.inbox.lock:
            for session, transfer in list(self.inbox.sessions.items()):
                if (sid is None or session == sid) and (
                    not expired_only
                    or (not transfer.ready and time.monotonic() >= transfer.expires)
                ):
                    self.reset_transfer(session)
            for key, job in list(self.jobs.items()):
                if (sid is None or sid == job.owner[1]) and (
                    not expired_only or time.monotonic() >= job.expires
                ):
                    self._drop(key)

    def rebind(self, owner: tuple[str, str, int], epoch: int) -> None:
        """Keep valid jobs when the same session retains its media permission."""
        with self.lock:
            self.purge(expired_only=True)
            for job in self.jobs.values():
                if job.owner == owner:
                    job.owner = (owner[0], owner[1], epoch)

    def _job(self, owner: tuple[str, str, int], key: str) -> Job:
        job = self.jobs.get(key)
        if not job or job.owner != owner or job.expires <= time.monotonic():
            raise McpFailure("NOT_FOUND")
        return job

    def request(
        self,
        owner: tuple[str, str, int],
        tool: str,
        args: dict[str, Any],
        pending_bytes: int = 0,
    ) -> dict[str, Any]:
        """Handle reservation, status and discard."""
        with self.lock:
            self.purge(expired_only=True)
            if tool in ("prepare_image_import", "request_image_selection"):
                self._capacity(owner[0])
                key = uuid4().hex
                if tool == "request_image_selection":
                    if any(j.state == "selecting" for j in self.jobs.values()):
                        raise McpFailure("BUSY")
                    self.jobs[key] = Job(
                        owner, "selecting", pending_bytes=pending_bytes
                    )
                    return dict(import_id=key, state="selecting")
                folder = (
                    import_root()
                    / "mcp-imports"
                    / hashlib.sha256(owner[0].encode()).hexdigest()
                )
                if not all(_plain(p) for p in (folder, *folder.parents)):
                    raise McpFailure("INVALID_ARGUMENT")
                folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                self._expire_files(folder)
                path = folder / (key + ".image")
                self.jobs[key] = Job(
                    owner, "reserved", path, pending_bytes=pending_bytes
                )
                return dict(import_id=key, destination=str(path), state="reserved")
            key = args["import_id"]
            job = self._job(owner, key)
            if tool == "discard_staged_image":
                self._drop(key)
                return dict(state="discarded")
            if tool == "stage_image" and job.state == "reserved":
                if job.inbox_file:
                    self.start(key, [job.inbox_file.path])
                elif job.path:
                    self.start(key, [job.path])
            return dict(
                import_id=key,
                state=job.status,
                images=[
                    dict(staged_image_id=k, **v.metadata())
                    for k, v in job.images.items()
                ],
            )

    @staticmethod
    def _expire_files(folder: Path) -> None:
        """Remove abandoned reserved destinations after an interrupted session."""
        import re

        for path in folder.glob("*.image"):
            try:
                if (
                    re.fullmatch("[a-f0-9]{32}", path.stem)
                    and _plain(path)
                    and time.time() - path.stat().st_mtime > TTL
                ):
                    path.unlink()
            except OSError:
                continue

    def start(self, key: str, paths: list[Path]) -> None:
        """Queue image processing outside GUI and database threads."""
        with self.lock:
            job = self.jobs.get(key)
            if not job or job.state not in ("selecting", "reserved"):
                return
            if not paths or len(paths) > MAX_BATCH:
                job.state = "failed" if paths else "cancelled"
                return
            job.state = "processing"
            sources = [job.inbox_file] if job.inbox_file else paths
            _POOL.submit(self._process, key, job, sources)

    def _process(
        self, key: str, job: Job, sources: Sequence[Path | InboxFile | Upload]
    ) -> None:
        try:
            images = {}
            for source in sources:
                with self.lock:
                    self._job(job.owner, key)
                images[uuid4().hex] = (
                    map_background(source.read())
                    if job.purpose == "map_background" and isinstance(source, Upload)
                    else normalize(source)
                )
                if sum(im.size for im in images.values()) > QUOTA:
                    raise ValueError
            with self.lock:
                self._job(job.owner, key)
                used = self._used(job.owner[0], job)
                if (
                    used + job.pending_bytes + sum(im.size for im in images.values())
                    > QUOTA
                ):
                    raise McpFailure("BUSY", "UPLOAD_QUOTA")
                job.images = images
                job.state = "ready"
        except Exception as error:
            with self.lock:
                if isinstance(error, McpFailure) and error.reason_code:
                    job.reason = error.reason_code
                job.state = "failed"
                logger.info("MCP image staging failed reason=%s", job.reason)
        finally:
            if job.upload:
                job.upload.discard()
            if job.inbox_file:
                job.inbox_file.discard()
            if job.path and all(_plain(p) for p in job.path.parents):
                try:
                    job.path.unlink(missing_ok=True)
                except OSError:
                    pass

    def resolve(
        self, owner: tuple[str, str, int], keys: set[str]
    ) -> dict[str, Picture]:
        """Resolve gallery images only within the granting session."""
        with self.lock:
            self.purge(expired_only=True)
            images = {
                k: v
                for j in self.jobs.values()
                if j.owner == owner and j.purpose != "map_background"
                for k, v in j.images.items()
                if k in keys
            }
            if images.keys() != keys:
                raise McpFailure("NOT_FOUND", "STAGED_IMAGE")
            return images

    def consume(self, keys: set[str]) -> None:
        """Release images transferred into a durable proposal or command."""
        with self.lock:
            for key, job in list(self.jobs.items()):
                if keys.intersection(job.images):
                    for image in keys:
                        job.images.pop(image, None)
                    if not job.images:
                        self._drop(key)
