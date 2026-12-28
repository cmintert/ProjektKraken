"""Pictures staged through the shared folder keep their bytes, limits and reasons."""

import asyncio
import hashlib
import io
import logging
import threading
import time
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from src.core.mcp_access import MEDIA_TOOLS, McpFailure
from src.integrations.mcp import tools
from src.integrations.mcp.tools import create_catalogue
from src.services import mcp_media
from src.services.mcp_authority import Authority
from src.services.mcp_inbox import MAX_BYTES, ApprovedParent
from src.services.mcp_media import GALLERY, MAP, Picture, check_reservation

pytestmark = pytest.mark.ci_fast

OWNER = ("codex", "session", 1)


class Folder:
    """One verified workspace and the calls an assistant makes in it."""

    def __init__(self, root):
        self.auth = Authority("reviewed", ["media"])
        self.auth.admit("codex", "session")
        self.media = self.auth.media
        self.media.set_parent(ApprovedParent.select(str(root)))
        proof = self.call("prepare_image_transfer", workspace=str(root))
        Path(proof["destination"]).write_bytes(proof["challenge"].encode("ascii"))
        self.transfer = proof["transfer_id"]
        self.call("verify_image_transfer", transfer_id=self.transfer)

    def call(self, tool, **args):
        size = args.get("byte_count", 0)
        item, file = self.media.inbox.exchange(*OWNER[:2], tool, args, size)
        purpose = args.get("purpose", GALLERY)
        return self.media.admit_transfer(OWNER, tool, item, file, 0, purpose)

    def reserve(self, data, purpose=GALLERY, digest=None):
        args = dict(
            transfer_id=self.transfer,
            byte_count=len(data),
            purpose=purpose,
            sha256=digest or hashlib.sha256(data).hexdigest(),
        )
        assert check_reservation(args) == purpose
        job = self.call("prepare_image_import", **args)
        path = Path(job["destination"])
        path.write_bytes(data)
        return job["import_id"], path

    def status(self, key, tool="get_image_import_status"):
        return self.media.request(OWNER, tool, dict(import_id=key))

    def stage(self, data, purpose=GALLERY, digest=None):
        key, path = self.reserve(data, purpose, digest)
        self.status(key, "stage_image")
        until(lambda: self.status(key)["state"] != "processing")
        until(lambda: not path.exists())
        return key, self.status(key)


def until(condition, seconds=20):
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit
        time.sleep(0.01)


@pytest.fixture
def folder(tmp_path):
    item = Folder(tmp_path)
    yield item
    item.auth.close()


def encoded(style, orientation=None):
    result = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    Image.effect_noise((300, 200), 60).save(result, style, exif=exif)
    return result.getvalue()


@pytest.mark.parametrize("style", ["PNG", "JPEG", "WEBP"])
@pytest.mark.parametrize("orientation", [None, 1])
def test_map_background_keeps_exact_bytes(folder, style, orientation):
    data = encoded(style, orientation)
    digest = hashlib.sha256(data).hexdigest()
    # Clients may write the checksum in capitals.
    key, status = folder.stage(data, MAP, digest.upper())
    (image,) = status["images"]
    assert image["format"] == style and image["digest"] == digest
    assert (image["width"], image["height"]) == (300, 200)
    staged = image["staged_image_id"]
    assert folder.media.jobs[key].images[staged].image == data
    # Map images are not gallery images and cannot be attached as one.
    with pytest.raises(McpFailure):
        folder.media.resolve(OWNER, {staged})


def test_gallery_image_is_converted_and_can_be_attached(folder):
    _, status = folder.stage(encoded("PNG"))
    staged = status["images"][0]["staged_image_id"]
    picture = folder.media.resolve(OWNER, {staged})[staged]
    assert picture.image[8:12] == b"WEBP"
    assert "reason_code" not in status


@pytest.mark.parametrize("purpose", [GALLERY, MAP])
def test_damaged_copy_is_refused_with_its_reason(folder, purpose, caplog):
    data = encoded("PNG")
    with caplog.at_level(logging.INFO, logger=mcp_media.__name__):
        key, status = folder.stage(data, purpose, "0" * 64)
    assert status["state"] == "failed" and not status["images"]
    assert status["reason_code"] == "IMAGE_DIGEST"
    assert "recompute" in status["suggested_action"]
    assert "reason=IMAGE_DIGEST" in caplog.text and key not in caplog.text


def oversized():
    result = io.BytesIO()
    Image.new("1", (8001, 8001)).save(result, "PNG")
    return result.getvalue()


def animated():
    result = io.BytesIO()
    frames = [Image.new("RGB", (20, 20), color) for color in ("red", "blue")]
    frames[0].save(result, "WEBP", save_all=True, append_images=frames[1:])
    return result.getvalue()


def bitmap():
    result = io.BytesIO()
    Image.new("RGB", (20, 20)).save(result, "BMP")
    return result.getvalue()


BROKEN = {
    "text": (lambda: b"not an image", "IMAGE_REJECTED"),
    "bmp": (bitmap, "IMAGE_REJECTED"),
    "animated": (animated, "IMAGE_REJECTED"),
    "cut": (lambda: encoded("JPEG")[:-3000], "IMAGE_REJECTED"),
    "pixels": (oversized, "IMAGE_PIXELS"),
}
# Gallery images are rotated while they are converted, so only maps refuse this.
ROTATED = {
    style: (lambda style=style: encoded(style, 6), "IMAGE_ROTATION")
    for style in ("PNG", "JPEG", "WEBP")
}


@pytest.mark.parametrize(
    "purpose,case",
    [(GALLERY, name) for name in BROKEN]
    + [(MAP, name) for name in (*BROKEN, *ROTATED)],
)
def test_unusable_images_leave_nothing(folder, purpose, case):
    make, reason = {**BROKEN, **ROTATED}[case]
    key, status = folder.stage(make(), purpose)
    assert status["state"] == "failed" and not status["images"]
    expected = "IMAGE_REJECTED" if purpose == GALLERY else reason
    assert status["reason_code"] == expected
    assert not folder.media.jobs[key].images
    assert folder.media._used("codex") == 0


def test_incomplete_copy_names_the_problem(folder):
    key, path = folder.reserve(encoded("PNG"))
    path.write_bytes(b"part")
    folder.status(key, "stage_image")
    until(lambda: folder.status(key)["state"] == "failed")
    assert folder.status(key)["reason_code"] == "INBOX_INCOMPLETE"


def test_quota_is_shared_with_staged_images(folder, monkeypatch):
    monkeypatch.setattr(mcp_media, "QUOTA", 1000)
    folder.media.jobs["staged"] = mcp_media.Job(
        OWNER, "ready", images={"a": Picture(b"x" * 900, b"", b"", 1, 1)}
    )
    small = io.BytesIO()
    Image.effect_noise((12, 12), 80).save(small, "PNG")
    assert 100 < len(small.getvalue()) < 1000
    _, status = folder.stage(small.getvalue(), MAP)
    assert status["reason_code"] == "IMAGE_QUOTA"


def test_revocation_while_staging_discards_result(folder, monkeypatch):
    entered = threading.Event()
    original = mcp_media.normalize

    def revoked(source):
        folder.auth.set_policy("read", [])
        entered.set()
        return original(source)

    monkeypatch.setattr(mcp_media, "normalize", revoked)
    key, path = folder.reserve(encoded("PNG"))
    folder.status(key, "stage_image")
    assert entered.wait(10)
    until(lambda: not path.exists())
    assert not folder.media.jobs


VALID = dict(byte_count=10, sha256="0" * 64, purpose=MAP)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"byte_count": 0}, "IMAGE_LIMIT"),
        ({"byte_count": True}, "IMAGE_LIMIT"),
        ({"byte_count": MAX_BYTES + 1}, "IMAGE_LIMIT"),
        ({"byte_count": None}, "IMAGE_LIMIT"),
        ({"purpose": "geometry"}, "IMAGE_PURPOSE"),
        ({"sha256": None}, "IMAGE_DIGEST_FORMAT"),
        ({"sha256": "abc"}, "IMAGE_DIGEST_FORMAT"),
        ({"sha256": "abc", "purpose": GALLERY}, "IMAGE_DIGEST_FORMAT"),
        ({"sha256": 7}, "IMAGE_DIGEST_FORMAT"),
    ],
)
def test_invalid_declaration_is_refused(change, reason):
    assert check_reservation(VALID) == MAP
    assert check_reservation(dict(byte_count=10)) == GALLERY
    with pytest.raises(McpFailure) as error:
        check_reservation({**VALID, **change})
    assert error.value.reason_code == reason


def test_tool_passes_declaration_and_needs_a_verified_folder():
    calls = []

    async def record(tool, arguments):
        calls.append((tool, arguments))
        return {"status": "OK", "data": {}}

    server = create_catalogue(record)

    def use(**arguments):
        calls.clear()
        asyncio.run(server.call_tool("prepare_image_import", arguments))
        return calls

    use(transfer_id="t", byte_count=10, sha256="0" * 64, purpose=MAP)
    assert calls[0][1].items() >= dict(transfer_id="t", **VALID).items()
    use(transfer_id="t", byte_count=10)
    assert "sha256" not in calls[0][1]
    # No other destination exists, so an incomplete call never reaches Kraken.
    for incomplete in ({}, dict(purpose=MAP), dict(transfer_id="t")):
        with pytest.raises(ToolError):
            use(**incomplete)
        assert not calls


@pytest.mark.parametrize(
    "wait,replies,expected",
    [
        (5.0, ["selecting", "processing", "ready"], 3),
        (5.0, ["selecting", "cancelled"], 2),
        (5.0, [None], 1),  # An error result has no state and returns at once.
        (0.0, ["selecting"], 1),
        (0.05, ["selecting"] * 50, None),
    ],
)
def test_status_waits_for_the_users_choice(monkeypatch, wait, replies, expected):
    monkeypatch.setattr(tools, "_IMAGE_POLL_SECONDS", 0.01)
    seen = []

    async def reply(tool, arguments):
        state = replies[len(seen)]
        seen.append(state)
        if state is None:
            return {"status": "UNAVAILABLE"}
        return {"status": "OK", "data": {"state": state}}

    server = create_catalogue(reply, wait)
    asyncio.run(server.call_tool("get_image_import_status", {"import_id": "i"}))
    if expected is None:
        assert 1 < len(seen) < len(replies)
    else:
        assert len(seen) == expected


def test_slow_reply_cannot_extend_the_wait(monkeypatch):
    """The last request gets only the remaining time, not its own deadline."""
    monkeypatch.setattr(tools, "_IMAGE_POLL_SECONDS", 0.05)
    cancelled = []

    async def reply(tool, arguments):
        if seen:
            try:
                await asyncio.sleep(3)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise
        seen.append(True)
        return {"status": "OK", "data": {"state": "selecting", "import_id": "i"}}

    seen = []
    server = create_catalogue(reply, 0.3)
    started = time.monotonic()
    result = asyncio.run(
        server.call_tool("get_image_import_status", {"import_id": "i"})
    )
    assert time.monotonic() - started < 1.5
    assert cancelled == [True]
    # The assistant still learns that the picker is open and can ask again.
    assert result.structured_content["status"] == "OK"
    assert result.structured_content["data"]["state"] == "selecting"


def test_no_direct_upload_remains():
    async def unused(tool, arguments):
        raise AssertionError

    server = create_catalogue(unused)
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert set(MEDIA_TOOLS) <= names and "prepare_upload" not in names
    assert "generate a picture" in server.instructions
