"""Upload reservations keep their limits and never leave files behind."""

import hashlib
import os
import subprocess
import sys

import pytest

from src.core.mcp_access import McpFailure
from src.services import mcp_media
from src.services.mcp_authority import Authority
from src.services.mcp_inbox import MAX_BYTES
from src.services.mcp_media import CLIENT_JOBS, QUOTA, MediaQueue, Picture
from src.services.mcp_uploads import Upload, sweep

pytestmark = pytest.mark.ci_fast

OWNER = ("codex", "session", 1)
DATA = bytes(range(256)) * 40
DIGEST = hashlib.sha256(DATA).hexdigest()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_media, "import_root", lambda: tmp_path)
    return tmp_path / "mcp-uploads"


@pytest.fixture
def media(folder):
    queue = MediaQueue()
    yield queue
    queue.purge()
    assert not list(folder.glob("*"))


def fresh():
    """Declare unrelated content. The same declaration would be resumed."""
    return os.urandom(32).hex()


def reserve(queue, size=len(DATA), digest=DIGEST, owner=OWNER, pending=0):
    return queue.reserve_upload(owner, size, digest, pending)


def reason(error):
    return error.value.reason_code


def test_interrupted_upload_resumes_to_matching_digest(media):
    key, upload = reserve(media)
    assert upload.append(0, DATA[:3000]) == 3000
    # The client lost the reply and repeats its first part.
    with pytest.raises(McpFailure) as error:
        upload.append(0, DATA[:3000])
    assert reason(error) == "UPLOAD_OFFSET"
    with pytest.raises(McpFailure) as error:
        upload.read()
    assert reason(error) == "UPLOAD_INCOMPLETE"
    assert upload.received == 3000
    upload.append(upload.received, DATA[3000:])
    assert upload.read() == DATA
    state = media.request(OWNER, "get_image_import_status", dict(import_id=key))
    assert state["state"] == "uploading"


def test_offset_beyond_end_leaves_no_gap(media):
    _, upload = reserve(media)
    with pytest.raises(McpFailure) as error:
        upload.append(10, DATA[10:])
    assert reason(error) == "UPLOAD_OFFSET"
    assert upload.received == 0


@pytest.mark.parametrize("fault", ["long", "digest", "storage"])
def test_terminal_rejection_removes_file(media, folder, monkeypatch, fault):
    digest = "0" * 64 if fault == "digest" else DIGEST
    _, upload = reserve(media, digest=digest)
    upload.append(0, DATA[:100])
    if fault == "long":
        with pytest.raises(McpFailure) as error:
            upload.append(100, DATA)
        assert reason(error) == "UPLOAD_TOO_LONG"
    elif fault == "digest":
        upload.append(100, DATA[100:])
        with pytest.raises(McpFailure) as error:
            upload.read()
        assert reason(error) == "UPLOAD_DIGEST"
    else:

        def full(data):
            raise OSError("disk full")

        monkeypatch.setattr(upload._stream, "write", full, raising=False)
        with pytest.raises(McpFailure) as error:
            upload.append(100, DATA[100:])
        assert reason(error) == "UPLOAD_STORAGE"
    assert not list(folder.iterdir())
    with pytest.raises(McpFailure) as error:
        upload.append(upload.received, b"x")
    assert reason(error) == "UPLOAD_ENDED"


@pytest.mark.parametrize("end", ["expire", "discard", "purge", "revoke", "close"])
def test_every_ending_removes_partial_file(folder, end):
    auth = Authority()
    auth.request("codex", "session", "reviewed", ["media"])
    auth.decide("session", "allow", 0)
    key, upload = reserve(auth.media)
    upload.append(0, DATA[:100])
    if end == "expire":
        auth.media.jobs[key].expires = 0
        auth.media.purge(expired_only=True)
    elif end == "discard":
        auth.media.request(OWNER, "discard_staged_image", dict(import_id=key))
    elif end == "purge":
        auth.disconnect("session")
    elif end == "revoke":
        auth.decide("session", "revoke", 1)
    else:
        auth.close()
    assert not auth.media.jobs
    assert not list(folder.iterdir())
    with pytest.raises(McpFailure) as error:
        upload.append(100, DATA[100:])
    assert reason(error) == "UPLOAD_ENDED"


@pytest.mark.parametrize(
    "size,digest,expected",
    [
        (0, DIGEST, "UPLOAD_LIMIT"),
        (-1, DIGEST, "UPLOAD_LIMIT"),
        (True, DIGEST, "UPLOAD_LIMIT"),
        (MAX_BYTES + 1, DIGEST, "UPLOAD_LIMIT"),
        (10, "abc", "UPLOAD_DIGEST_FORMAT"),
        (10, None, "UPLOAD_DIGEST_FORMAT"),
    ],
)
def test_invalid_declaration_creates_nothing(media, folder, size, digest, expected):
    with pytest.raises(McpFailure) as error:
        reserve(media, size, digest)
    assert reason(error) == expected
    assert not media.jobs and not list(folder.iterdir())


def test_quota_counts_reservations_images_and_proposals(media, folder):
    media.jobs["staged"] = mcp_media.Job(
        OWNER, "ready", images={"a": Picture(b"x" * 100, b"", b"", 1, 1)}
    )
    for _ in range(QUOTA // MAX_BYTES - 1):
        reserve(media, MAX_BYTES, fresh())
    room = MAX_BYTES - 100
    for size, pending in ((room + 1, 0), (room, 1)):
        with pytest.raises(McpFailure) as error:
            reserve(media, size, fresh(), pending=pending)
        assert reason(error) == "UPLOAD_QUOTA"
    # Refused reservations keep no file. POSIX hides the open ones as well.
    held = QUOTA // MAX_BYTES - 1 if os.name == "nt" else 0
    assert len(list(folder.iterdir())) == held
    # Another client keeps its own allowance.
    reserve(media, MAX_BYTES, owner=("other", "session", 1))
    key, _ = reserve(media, room)
    media.request(OWNER, "discard_staged_image", dict(import_id=key))
    reserve(media, room)


def test_uploads_share_client_job_limit(media):
    for _ in range(CLIENT_JOBS):
        reserve(media, digest=fresh())
    with pytest.raises(McpFailure) as error:
        reserve(media, digest=fresh())
    assert error.value.code == "BUSY"
    with pytest.raises(McpFailure):
        media.request(OWNER, "prepare_image_import", {})


def test_upload_survives_unrelated_permission_change(folder):
    auth = Authority()
    auth.request("codex", "session", "reviewed", ["media"])
    auth.decide("session", "allow", 0)
    key, upload = reserve(auth.media)
    upload.append(0, DATA[:100])
    auth.request("codex", "session", "reviewed", ["create"])
    auth.decide("session", "allow", 1)
    upload.append(100, DATA[100:])
    assert upload.read() == DATA
    assert auth.media.jobs[key].owner[2] == auth.sessions["session"].epoch
    auth.close()


def test_startup_removes_abandoned_files_only(folder, tmp_path):
    folder.mkdir()
    (folder / "upload-stale").write_bytes(b"left by a power cut")
    (folder / "unrelated.txt").write_text("keep")
    live = Upload(folder, len(DATA), DIGEST)
    live.append(0, DATA[:100])
    mcp_media.discard_abandoned_uploads()
    mcp_media._POOL.submit(lambda: None).result(10)
    mcp_media._sweep_uploads()
    assert not (folder / "upload-stale").exists()
    assert (folder / "unrelated.txt").exists()
    live.append(100, DATA[100:])
    assert live.read() == DATA
    live.discard()
    assert [p.name for p in folder.iterdir()] == ["unrelated.txt"]
    sweep(tmp_path / "missing")


def test_crash_leaves_no_file(tmp_path):
    code = (
        "import os,sys; from pathlib import Path; "
        "from src.services.mcp_uploads import Upload; "
        "u=Upload(Path(sys.argv[1]),10,'0'*64); u.append(0,b'part'); os._exit(7)"
    )
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], timeout=60)
    assert done.returncode == 7
    assert not list(tmp_path.iterdir())
