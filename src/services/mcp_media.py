"""Local handoff of raster files. No tool accepts a path from the caller."""

import hashlib
import json
import logging
import os
import re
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

from src.core.mcp_access import McpFailure, failure
from src.services.mcp_inbox import MAX_BYTES as MAX_BYTES
from src.services.mcp_inbox import ApprovedParent, InboxFile, McpImageInbox, Transfer

QUOTA = 256 * 1024 * 1024
MAX_BATCH = 10
logger = logging.getLogger(__name__)
GALLERY, MAP = IMAGE_PURPOSES = ("gallery_image", "map_background")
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
    sources=["native_picker", "workspace_inbox"],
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


def check_reservation(args: dict[str, Any]) -> str:
    """Validate a declared image and return its purpose."""
    size, digest = args.get("byte_count"), args.get("sha256")
    purpose = args.get("purpose", GALLERY)
    if type(size) is not int or not 0 < size <= MAX_BYTES:
        raise McpFailure("INVALID_ARGUMENT", "IMAGE_LIMIT")
    if purpose not in IMAGE_PURPOSES:
        raise McpFailure("INVALID_ARGUMENT", "IMAGE_PURPOSE")
    # A map keeps its bytes, so nothing later would reveal a damaged copy.
    if (digest is not None or purpose == MAP) and not (
        isinstance(digest, str) and re.fullmatch("[0-9a-fA-F]{64}", digest)
    ):
        raise McpFailure("INVALID_ARGUMENT", "IMAGE_DIGEST_FORMAT")
    return str(purpose)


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
    """Validate a map image and keep its bytes exactly as received."""
    facts = json.loads(_helper("--map-helper", data))
    if "reason" in facts:
        raise McpFailure("INVALID_ARGUMENT", facts["reason"])
    width, height = facts["size"]
    return Picture(data, b"", b"", width, height, facts["format"])


def normalize(path: Path | InboxFile) -> Picture:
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
    expires: float = field(default_factory=lambda: time.monotonic() + TTL)
    images: dict[str, Picture] = field(default_factory=dict)
    pending_bytes: int = 0
    inbox_file: InboxFile | None = None
    purpose: str = GALLERY
    reason: str = "IMAGE_REJECTED"


class MediaQueue:
    """Share jobs only within the granting session and epoch."""

    def __init__(self) -> None:
        """Initialize per-generation import state."""
        self.jobs: dict[str, Job] = {}
        self.lock = RLock()
        self.inbox = McpImageInbox()

    def reset_transfer(self, sid: str) -> None:
        """Invalidate outstanding transfer files without discarding staged assets."""
        with self.lock, self.inbox.lock:
            old = self.inbox.sessions.pop(sid, None)
            if old:
                _POOL.submit(old.challenge.discard, retire=True)
            for key, job in list(self.jobs.items()):
                if job.owner[1] == sid and job.inbox_file and job.state != "ready":
                    self._drop(key, retire=True)

    def set_parent(self, parent: ApprovedParent | None) -> None:
        """Only native setup can change the approved root."""
        with self.lock, self.inbox.lock:
            if self.inbox.parent == parent:
                return
            for sid in list(self.inbox.sessions):
                self.reset_transfer(sid)
            self.inbox.parent = parent

    def admit_transfer(
        self,
        owner: tuple[str, str, int],
        tool: str,
        item: Transfer,
        reserved: InboxFile | None,
        pending_bytes: int,
        purpose: str = GALLERY,
    ) -> dict[str, Any]:
        """Publish only after a second authority check under its lock."""
        client, sid, _ = owner
        with self.lock, self.inbox.lock:
            if self.inbox.parent != item.parent:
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
                owner,
                "reserved",
                pending_bytes=pending_bytes,
                inbox_file=reserved,
                purpose=purpose,
            )
            return dict(import_id=key, state="reserved", destination=str(reserved.path))

    def _capacity(self, client: str) -> None:
        if (
            len(self.jobs) >= MAX_JOBS
            or sum(job.owner[0] == client for job in self.jobs.values()) >= CLIENT_JOBS
        ):
            raise McpFailure("BUSY")

    def _used(self, client: str, skip: Job | None = None) -> int:
        """Count staged images against one client."""
        return sum(
            image.size
            for job in self.jobs.values()
            if job.owner[0] == client and job is not skip
            for image in job.images.values()
        )

    def _drop(self, key: str, *, retire: bool = False) -> None:
        job = self.jobs.pop(key)
        if job.inbox_file:
            _POOL.submit(job.inbox_file.discard, retire=retire)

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
        """Handle picker selections, staging, status and discard."""
        with self.lock:
            self.purge(expired_only=True)
            if tool == "request_image_selection":
                self._capacity(owner[0])
                if any(j.state == "selecting" for j in self.jobs.values()):
                    raise McpFailure("BUSY")
                purpose = args.get("purpose", GALLERY)
                if purpose not in IMAGE_PURPOSES:
                    raise McpFailure("INVALID_ARGUMENT", "IMAGE_PURPOSE")
                key = uuid4().hex
                self.jobs[key] = Job(
                    owner, "selecting", pending_bytes=pending_bytes, purpose=purpose
                )
                return dict(import_id=key, state="selecting")
            key = args["import_id"]
            job = self._job(owner, key)
            if tool == "discard_staged_image":
                self._drop(key)
                return dict(state="discarded")
            if tool == "stage_image" and job.state == "reserved" and job.inbox_file:
                self.start(key, [job.inbox_file.path])
            result = dict(
                import_id=key,
                state=job.state,
                images=[
                    dict(staged_image_id=k, **v.metadata())
                    for k, v in job.images.items()
                ],
            )
            if job.state == "failed":
                known = failure("INVALID_ARGUMENT", job.reason)
                for name in ("reason_code", "suggested_action"):
                    result[name] = known[name]
            return result

    def start(self, key: str, paths: list[Path]) -> None:
        """Queue image processing outside GUI and database threads."""
        with self.lock:
            job = self.jobs.get(key)
            if not job or job.state not in ("selecting", "reserved"):
                return
            if not paths or len(paths) > MAX_BATCH:
                job.state = "failed" if paths else "cancelled"
                job.reason = "IMAGE_LIMIT"
                return
            job.state = "processing"
            sources = [job.inbox_file] if job.inbox_file else paths
            _POOL.submit(self._process, key, job, sources)

    def _process(self, key: str, job: Job, sources: Sequence[Path | InboxFile]) -> None:
        try:
            images = {}
            for source in sources:
                with self.lock:
                    self._job(job.owner, key)
                images[uuid4().hex] = (
                    map_background(
                        _read(source) if isinstance(source, Path) else source.read()
                    )
                    if job.purpose == MAP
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
                    raise McpFailure("BUSY", "IMAGE_QUOTA")
                job.images = images
                job.state = "ready"
        except Exception as error:
            with self.lock:
                if isinstance(error, McpFailure) and error.reason_code:
                    job.reason = error.reason_code
                job.state = "failed"
                logger.info("MCP image staging failed reason=%s", job.reason)
        finally:
            if job.inbox_file:
                job.inbox_file.discard()

    def resolve(
        self,
        owner: tuple[str, str, int],
        keys: set[str],
        backgrounds: set[str] | None = None,
    ) -> dict[str, Picture]:
        """Resolve images only within the granting session and for their purpose.

        Args:
            owner: The assistant process that staged them.
            keys: Every image to resolve.
            backgrounds: Those of them that become map backgrounds.
        """
        backgrounds = backgrounds or set()
        with self.lock:
            self.purge(expired_only=True)
            images = {
                k: v
                for j in self.jobs.values()
                if j.owner == owner
                for k, v in j.images.items()
                if k in keys and (j.purpose == MAP) == (k in backgrounds)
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
