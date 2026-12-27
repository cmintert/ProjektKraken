"""Resumable loopback uploads, bounded separately from MCP requests."""

import asyncio
import logging
import re
import time
from http import HTTPStatus

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from src.core.mcp_access import McpFailure
from src.services.mcp_session import McpSession
from src.services.mcp_upload_command import UPLOAD_PREFIX
from src.services.mcp_uploads import Upload

logger = logging.getLogger(__name__)

MAX_ACTIVE = 2
IDLE_SECONDS = 10.0
TRANSFER_SECONDS = 120.0
STAGING_SECONDS = 25.0
_BLOCK = 1024 * 1024
_KEY = re.compile("[0-9a-f]{32}")
_NUMBER = re.compile("[0-9]{1,9}")
_STATUS = {
    "NOT_FOUND": 404,
    "PERMISSION_DENIED": 403,
    "CONFLICT": 409,
    "INVALID_ARGUMENT": 422,
    "BUSY": 429,
    "UNAVAILABLE": 503,
}

Headers = dict[bytes, list[bytes]]


def collect_headers(scope: Scope) -> Headers:
    """Keep repeated headers visible so ambiguous requests can be refused."""
    values: Headers = {}
    for key, value in scope.get("headers", []):
        values.setdefault(key.lower(), []).append(value)
    return values


def foreign(headers: Headers, port: int) -> bool:
    """Detect browser pages and DNS rebinding for every loopback route."""
    return b"origin" in headers or headers.get(b"host") != [
        f"127.0.0.1:{port}".encode()
    ]


def _single(headers: Headers, name: bytes) -> str:
    values = headers.get(name, [])
    return values[0].decode("latin-1") if len(values) == 1 else ""


class UploadRoute:
    """Serve HEAD and PATCH for uploads. Pass every other path on unchanged."""

    def __init__(self, app: ASGIApp, session: McpSession, port: int) -> None:
        """Only a single-upload token is accepted here, never the session token."""
        self.app, self.session, self.port = app, session, port
        self._active = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Answer with one plain line, which is all the client's model sees."""
        if scope["type"] != "http" or not scope["path"].startswith(UPLOAD_PREFIX):
            await self.app(scope, receive, send)
            return
        headers = {"cache-control": "no-store"}
        try:
            status, line = await self._serve(scope, receive, headers)
        except McpFailure as error:
            result = error.as_result()
            status = _STATUS.get(error.code, 400)
            line = f"ERROR {result['reason_code']}: {result['suggested_action']}"
        except TimeoutError:
            status, line = 408, "INTERRUPTED: run the same command again"
        if not self.session.active:
            # Sharing stopped while the request was running.
            status, line = 403, "ERROR SESSION_ENDED: sharing has stopped"
            headers.pop("upload-offset", None)
        if scope["method"] != "HEAD" or status >= HTTPStatus.BAD_REQUEST:
            # The outcome without its identifiers.
            logger.info(
                "MCP upload method=%s status=%d outcome=%s",
                scope["method"] if scope["method"] in ("HEAD", "PATCH") else "other",
                status,
                line.split(":", 1)[0].split(",", 1)[0],
            )
        await PlainTextResponse(line + "\n", status, headers)(scope, receive, send)

    async def _serve(
        self, scope: Scope, receive: Receive, reply: dict[str, str]
    ) -> tuple[int, str]:
        headers = collect_headers(scope)
        if not self.session.active or foreign(headers, self.port):
            raise McpFailure("PERMISSION_DENIED", "SESSION_ENDED")
        method = scope["method"]
        if method not in ("HEAD", "PATCH") or scope.get("query_string"):
            return 405, "ERROR METHOD"
        key = scope["path"].removeprefix(UPLOAD_PREFIX)
        scheme, _, token = _single(headers, b"authorization").partition(" ")
        if scheme != "Bearer" or not _KEY.fullmatch(key):
            raise McpFailure("NOT_FOUND", "UPLOAD_ENDED")
        upload = self.session.authority.open_upload(key, token)
        if method == "HEAD":
            reply["upload-offset"] = str(upload.received)
            return 200, ""
        if self._active >= MAX_ACTIVE:
            raise McpFailure("BUSY", "UPLOAD_BUSY")
        self._active += 1
        try:
            # A finished upload has no file left. Repeat only its result.
            if upload.active:
                async with asyncio.timeout(TRANSFER_SECONDS):
                    await self._append(headers, receive, upload)
            return await self._finish(key, token, upload)
        finally:
            self._active -= 1

    @staticmethod
    async def _append(headers: Headers, receive: Receive, upload: Upload) -> None:
        """Store what arrived, including the bytes before a lost connection."""
        given = _single(headers, b"upload-offset")
        if not _NUMBER.fullmatch(given):
            raise McpFailure("CONFLICT", "UPLOAD_OFFSET")
        offset = int(given)
        length = _single(headers, b"content-length") or "0"
        if not _NUMBER.fullmatch(length) or offset + int(length) > upload.size:
            upload.discard()
            raise McpFailure("INVALID_ARGUMENT", "UPLOAD_TOO_LONG")
        block, more = bytearray(), True
        while more:
            async with asyncio.timeout(IDLE_SECONDS):
                message = await receive()
            block.extend(message.get("body", b""))
            more = message.get("more_body", False)
            if len(block) >= _BLOCK or not more:
                # Disk work stays off the loop that also answers MCP calls.
                offset = await asyncio.to_thread(upload.append, offset, bytes(block))
                block.clear()

    async def _finish(self, key: str, token: str, upload: Upload) -> tuple[int, str]:
        if upload.received < upload.size:
            return 202, "INTERRUPTED: run the same command again"
        authority = self.session.authority
        await asyncio.to_thread(authority.finish_upload, key, token)
        limit = time.monotonic() + STAGING_SECONDS
        while time.monotonic() < limit:
            # Each look repeats the permission check, so revocation ends the wait.
            if staged := authority.upload_result(key, token):
                return 200, f"OK checksum matched, staged_image_id={staged}"
            await asyncio.sleep(0.05)
        return 202, f"PENDING: use get_image_import_status with import_id={key}"
