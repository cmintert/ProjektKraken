"""Uploads over the real loopback server, including the ready-made commands."""

import hashlib
import io
import logging
import os
import shutil
import socket
import subprocess
import threading
import time

import httpx
import pytest
from PIL import Image
from uvicorn.protocols.http.auto import AutoHTTPProtocol

from src.core.mcp_access import McpFailure
from src.integrations.mcp import upload_route
from src.integrations.mcp.discovery import SessionDiscovery
from src.integrations.mcp.server import LocalMcpServer
from src.services import mcp_media
from src.services.mcp_session import McpSession
from src.services.mcp_upload_command import upload_command

pytestmark = pytest.mark.ci_fast


def png(size=(1000, 1000), **options):
    """Random pixels keep the file large enough to interrupt."""
    result = io.BytesIO()
    image = Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))
    image.save(result, "PNG", compress_level=0, **options)
    return result.getvalue()


DATA = png()
DIGEST = hashlib.sha256(DATA).hexdigest()
OWNER = ("client", "sid", 1)


class Host:
    """One sharing session with a media grant and helpers for raw requests."""

    def __init__(self, root):
        self.folder = root / "local" / "mcp-uploads"
        self.session = McpSession({"world_id": "w"}, lambda request: None)
        self.auth = self.session.authority
        self.auth.request("client", "sid", "reviewed", ["media"])
        self.auth.decide("sid", "allow", 0)
        ready = threading.Event()
        self.server = LocalMcpServer(
            self.session, SessionDiscovery(root / "mcp"), lambda _result: ready.set()
        )
        self.server.start()
        assert ready.wait(8)
        self.port = self.auth.media.port

    def reserve(self, data=DATA, digest=None, purpose="gallery_image"):
        digest = digest or hashlib.sha256(data).hexdigest()
        return self.auth.media.reserve_upload(OWNER, len(data), digest, 0, purpose)

    def url(self, key):
        return f"http://127.0.0.1:{self.port}/upload/{key}"

    def send(self, key, token, data, offset=0, **headers):
        return httpx.patch(
            self.url(key),
            content=data,
            headers={
                "Authorization": f"Bearer {token}",
                "Upload-Offset": str(offset),
                **headers,
            },
        )

    def begin(self, key, upload, sent):
        """Open a transfer and leave it waiting for the remaining bytes."""
        link = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        link.sendall(
            (
                f"PATCH /upload/{key} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                f"Authorization: Bearer {upload.token}\r\nUpload-Offset: 0\r\n"
                f"Content-Length: {upload.size}\r\n\r\n"
            ).encode()
            + DATA[:sent]
        )
        return link

    def files(self):
        return list(self.folder.glob("*"))


def until(condition, seconds=8):
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit
        time.sleep(0.01)


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_media, "import_root", lambda: tmp_path / "local")
    item = Host(tmp_path)
    yield item
    item.server.stop()
    item.server.join(8)
    assert not item.server.is_alive()
    assert not item.files()


def shells():
    if os.name == "nt":
        yield "powershell", True
        if shutil.which("pwsh"):
            yield "pwsh", True
    elif shutil.which("sh") and shutil.which("curl"):
        yield "sh", False


@pytest.fixture(params=list(shells()), ids=lambda item: item[0])
def run(request, host):
    shell, windows = request.param

    def execute(path, key, upload):
        made = upload_command(
            host.port, key, upload.token, upload.size, windows=windows
        )
        flags = ["-NoProfile", "-Command"] if windows else ["-c"]
        quoted = str(path).replace("'", "''")
        done = subprocess.run(
            [shell, *flags, made["command"].replace("<FILE>", quoted)],
            capture_output=True,
            timeout=60,
            check=False,
        )
        assert not done.stderr
        lines = done.stdout.decode(errors="replace").splitlines()
        assert len(lines) == 1, lines
        return lines[0]

    return execute


def test_command_resumes_and_repeats_its_result(host, run, tmp_path):
    folder = tmp_path / ("art's [v1] {a,b}" if os.name == "nt" else "art [v1] {a,b}")
    folder.mkdir()
    path = folder / "Übersicht 1.png"
    path.write_bytes(DATA)
    key, upload = host.reserve()
    # A lost connection keeps the bytes that arrived.
    host.begin(key, upload, 1_500_000).close()
    until(lambda: upload.received == 1_500_000)
    line = run(path, key, upload)
    staged = line.removeprefix("OK checksum matched, staged_image_id=")
    assert host.auth.media.resolve(OWNER, {staged})[staged].width == 1000
    assert upload.received == len(DATA)
    assert run(path, key, upload) == line


@pytest.fixture
def lossy(monkeypatch):
    """Lose the client's connection during the next transfers."""
    cuts = [0]
    offsets = []
    original = upload_route.UploadRoute._append

    async def append(headers, receive, upload):
        offsets.append(upload.received)
        seen = 0

        async def lose():
            nonlocal seen
            if cuts[0] and seen > 500_000:
                cuts[0] -= 1
                return {"type": "http.disconnect"}
            message = await receive()
            seen += len(message.get("body", b""))
            return message

        await original(headers, lose, upload)

    monkeypatch.setattr(upload_route.UploadRoute, "_append", staticmethod(append))
    return cuts, offsets


def test_one_command_survives_lost_connections(host, run, tmp_path, lossy):
    cuts, offsets = lossy
    path = tmp_path / "image.png"
    path.write_bytes(DATA)
    key, upload = host.reserve()
    cuts[0] = 2
    assert run(path, key, upload).startswith("OK ")
    assert len(offsets) == 3 and offsets == sorted(set(offsets))


@pytest.mark.parametrize("dropped", [{1}, {3}, {4}, {3, 4}, {2, 4}])
def test_one_command_survives_refused_connections(
    host, run, tmp_path, lossy, monkeypatch, dropped
):
    """Drop whole connections: 1 is the offset query, 2 the transfer, and so on."""
    count = 0
    original = AutoHTTPProtocol.connection_made

    def connection_made(self, transport):
        nonlocal count
        count += 1
        original(self, transport)
        if count in dropped:
            transport.abort()

    monkeypatch.setattr(AutoHTTPProtocol, "connection_made", connection_made)
    path = tmp_path / "image.png"
    path.write_bytes(DATA)
    key, upload = host.reserve()
    lossy[0][0] = 1
    assert run(path, key, upload).startswith("OK ")
    assert count > max(dropped)


def test_preparing_the_same_file_again_resumes_it(host, run, tmp_path, lossy):
    cuts, offsets = lossy
    path = tmp_path / "image.png"
    path.write_bytes(DATA)
    key, upload = host.reserve()
    cuts[0] = 5
    assert run(path, key, upload).startswith("INTERRUPTED")
    assert 0 < upload.received < len(DATA)
    again, same = host.reserve(digest=DIGEST.upper())
    assert (again, same) == (key, upload)
    # Another purpose or session never receives this upload or its token.
    assert host.reserve(purpose="map_background")[0] != key
    media = host.auth.media
    other = media.reserve_upload(("client", "other", 1), len(DATA), DIGEST)
    assert other[0] != key and other[1].token != upload.token
    line = run(path, again, same)
    assert line.startswith("OK ") and offsets[-1] > 0
    assert host.reserve()[0] == key and run(path, key, upload) == line


def test_command_explains_problems_in_one_line(host, run, tmp_path):
    path = tmp_path / "image.png"
    key, upload = host.reserve()
    assert run(path, key, upload).startswith("ERROR: file missing")
    path.write_bytes(DATA + b"changed")
    assert run(path, key, upload).startswith("ERROR: file missing or size")
    assert upload.received == 0
    path.write_bytes(DATA[::-1])
    assert "UPLOAD_DIGEST" in run(path, key, upload)
    assert not host.files()
    path.write_bytes(DATA)
    assert "UPLOAD_ENDED" in run(path, key, upload)
    host.server.stop()
    host.server.join(8)
    assert "no answer from Kraken" in run(path, key, upload)


@pytest.mark.parametrize(
    "fault", ["token", "other", "session", "missing", "key", "origin", "host"]
)
def test_refused_requests_change_nothing(host, fault):
    key, upload = host.reserve()
    _, second = host.reserve(purpose="map_background")
    token, headers = upload.token, {}
    if fault == "token":
        token = "wrong"
    elif fault == "other":
        token = second.token
    elif fault == "session":
        token = host.session.token
    elif fault == "missing":
        headers["Authorization"] = ""
    elif fault == "origin":
        headers["Origin"] = "https://attacker.example"
    elif fault == "host":
        headers["Host"] = "attacker.example"
    target = "0" * 32 if fault == "key" else key
    for data in (DATA, b""):
        reply = host.send(target, token, data, **headers)
        assert reply.status_code == (403 if fault in ("origin", "host") else 404)
        assert key not in reply.text
    assert upload.received == 0 and upload.active


def test_upload_token_opens_nothing_else(host):
    key, upload = host.reserve()
    bearer = {"Authorization": f"Bearer {upload.token}"}
    root = f"http://127.0.0.1:{host.port}"
    assert httpx.post(root + "/mcp", headers=bearer).status_code == 401
    assert httpx.get(host.url(key), headers=bearer).status_code == 405
    assert httpx.head(host.url(key) + "?a=1", headers=bearer).status_code == 405
    head = httpx.head(host.url(key), headers=bearer)
    assert head.status_code == 200 and head.headers["upload-offset"] == "0"


def test_offset_and_length_are_enforced(host):
    key, upload = host.reserve()
    assert host.send(key, upload.token, DATA[:1000]).status_code == 202
    for offset in ("0", "5000", "", "-1", "x", "9" * 30):
        reply = host.send(key, upload.token, DATA[:10], offset)
        assert reply.status_code == 409 and "UPLOAD_OFFSET" in reply.text
    assert upload.received == 1000
    reply = host.send(key, upload.token, DATA, 1000)
    assert reply.status_code == 422 and "UPLOAD_TOO_LONG" in reply.text
    assert not host.files()


def test_undeclared_length_cannot_exceed_reservation(host):
    key, upload = host.reserve(DATA[:1000])
    reply = host.send(
        key, upload.token, (DATA[i : i + 600] for i in range(0, 1800, 600))
    )
    assert "UPLOAD_TOO_LONG" in reply.text
    assert not host.files()


@pytest.mark.parametrize("end", ["revoke", "expire", "discard", "disconnect", "stop"])
def test_ending_during_transfer_leaves_nothing(host, end):
    key, upload = host.reserve()
    link = host.begin(key, upload, 2_000_000)
    until(lambda: upload.received > 0)
    media = host.auth.media
    if end == "revoke":
        host.auth.decide("sid", "revoke", 1)
    elif end == "expire":
        media.jobs[key].expires = 0
        media.purge(expired_only=True)
    elif end == "discard":
        media.request(OWNER, "discard_staged_image", dict(import_id=key))
    elif end == "disconnect":
        host.auth.disconnect("sid")
    else:
        # Stopping sharing and switching worlds both revoke the session.
        host.session.revoke("WORLD_CHANGED")
    assert not host.files() and not media.jobs
    try:
        link.sendall(DATA[2_000_000:])
        reply = link.recv(4096)
    except OSError:
        reply = b""
    link.close()
    assert b"OK " not in reply
    assert not host.files() and not media.jobs


def test_permission_is_rechecked_after_verification(host, monkeypatch):
    key, upload = host.reserve()
    original = upload.read

    def revoke_while_hashing():
        data = original()
        host.auth.decide("sid", "revoke", 1)
        return data

    monkeypatch.setattr(upload, "read", revoke_while_hashing)
    reply = host.send(key, upload.token, DATA)
    assert reply.status_code == 404 and "OK" not in reply.text
    assert not host.auth.media.jobs


def test_changed_grant_is_checked_without_purge(host):
    """Do not rely on file removal alone to enforce the permission."""
    key, upload = host.reserve()
    host.auth.sessions["sid"].groups = ("create",)
    with pytest.raises(McpFailure, match="PERMISSION_DENIED"):
        host.auth.finish_upload(key, upload.token)
    assert host.send(key, upload.token, DATA).status_code == 403


def test_stalled_uploads_do_not_block_mcp(host):
    assert upload_route.MAX_ACTIVE == 2
    active = [host.reserve(digest=digit * 64) for digit in "12"]
    links = [host.begin(key, upload, 1_200_000) for key, upload in active]
    until(lambda: all(upload.received for _, upload in active))
    key, upload = host.reserve()
    reply = host.send(key, upload.token, DATA)
    assert reply.status_code == 429 and upload.received == 0
    started = time.monotonic()
    reply = httpx.post(
        f"http://127.0.0.1:{host.port}/mcp",
        headers={
            "Authorization": f"Bearer {host.session.token}",
            "Accept": "application/json, text/event-stream",
        },
        json=dict(jsonrpc="2.0", id=1, method="tools/list", params={}),
    )
    assert reply.status_code == 200 and "prepare_upload" in reply.text
    assert time.monotonic() - started < 5
    for link in links:
        link.close()
    until(lambda: host.send(key, upload.token, DATA).status_code != 429)


def test_idle_transfer_ends_but_can_resume(host, monkeypatch):
    monkeypatch.setattr(upload_route, "IDLE_SECONDS", 0.2)
    key, upload = host.reserve()
    link = host.begin(key, upload, 1_200_000)
    assert b" 408 " in link.recv(4096)
    link.close()
    assert 0 < upload.received < len(DATA)
    rest = host.send(key, upload.token, DATA[upload.received :], upload.received)
    assert rest.text.startswith("OK ")


def encoded(style, orientation=None):
    result = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    Image.effect_noise((300, 200), 60).save(result, style, exif=exif)
    return result.getvalue()


@pytest.mark.parametrize("style", ["PNG", "JPEG", "WEBP"])
@pytest.mark.parametrize("orientation", [None, 1])
def test_map_background_keeps_exact_bytes(host, style, orientation):
    data = encoded(style, orientation)
    key, upload = host.reserve(data, purpose="map_background")
    reply = host.send(key, upload.token, data)
    assert reply.text.startswith("OK "), reply.text
    media = host.auth.media
    status = media.request(OWNER, "get_image_import_status", dict(import_id=key))
    (image,) = status["images"]
    assert image["format"] == style
    assert (image["width"], image["height"]) == (300, 200)
    assert image["digest"] == hashlib.sha256(data).hexdigest()
    staged = image["staged_image_id"]
    assert media.jobs[key].images[staged].image == data
    assert not host.files()
    # Map images are not gallery images and cannot be attached as one.
    with pytest.raises(McpFailure):
        media.resolve(OWNER, {staged})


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
    [("gallery_image", name) for name in BROKEN]
    + [("map_background", name) for name in (*BROKEN, *ROTATED)],
)
def test_unusable_images_leave_nothing(host, purpose, case):
    make, reason = {**BROKEN, **ROTATED}[case]
    data = make()
    key, upload = host.reserve(data, purpose=purpose)
    reply = host.send(key, upload.token, data)
    assert reply.status_code == 422
    expected = "IMAGE_REJECTED" if purpose == "gallery_image" else reason
    assert expected in reply.text
    media = host.auth.media
    assert not media.jobs[key].images and not host.files()
    assert media._used("client") == 0
    status = media.request(OWNER, "get_image_import_status", dict(import_id=key))
    assert status["state"] == "failed" and not status["images"]


def test_slow_staging_points_to_status(host, monkeypatch):
    release = threading.Event()
    original = mcp_media.normalize

    def slow(source):
        release.wait(10)
        return original(source)

    monkeypatch.setattr(mcp_media, "normalize", slow)
    monkeypatch.setattr(upload_route, "STAGING_SECONDS", 0.2)
    key, upload = host.reserve()
    reply = host.send(key, upload.token, DATA)
    assert reply.status_code == 202 and reply.text.startswith("PENDING")
    assert f"import_id={key}" in reply.text
    release.set()

    def state():
        return host.auth.media.request(
            OWNER, "get_image_import_status", dict(import_id=key)
        )["state"]

    until(lambda: state() == "ready", 20)


def test_revocation_while_staging_discards_result(host, monkeypatch):
    entered = threading.Event()
    original = mcp_media.normalize

    def revoked(source):
        entered.set()
        host.auth.decide("sid", "revoke", 1)
        return original(source)

    monkeypatch.setattr(mcp_media, "normalize", revoked)
    key, upload = host.reserve()
    reply = host.send(key, upload.token, DATA)
    assert entered.is_set() and "OK" not in reply.text
    assert not host.auth.media.jobs and not host.files()


def test_unknown_purpose_is_refused(host):
    with pytest.raises(McpFailure) as error:
        host.reserve(purpose="geometry")
    assert error.value.reason_code == "UPLOAD_PURPOSE"
    assert not host.auth.media.jobs


def test_outcomes_are_logged_without_identifiers(host, caplog):
    key, upload = host.reserve()
    with caplog.at_level(logging.INFO, logger=upload_route.__name__):
        reply = host.send(key, upload.token, DATA)
        host.send("0" * 32, "wrong", b"")
    assert "status=200 outcome=OK checksum matched" in caplog.text
    assert "status=404 outcome=ERROR UPLOAD_ENDED" in caplog.text
    staged = reply.text.strip().rpartition("=")[2]
    for secret in (key, upload.token, staged):
        assert secret not in caplog.text


def test_staging_failure_logs_its_reason(host, caplog):
    data = b"not an image"
    key, upload = host.reserve(data)
    with caplog.at_level(logging.INFO, logger=mcp_media.__name__):
        host.send(key, upload.token, data)
        until(lambda: "staging failed" in caplog.text)
    assert "reason=IMAGE_REJECTED" in caplog.text
