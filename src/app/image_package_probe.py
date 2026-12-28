"""Exercise the frozen image decoders through the shared-folder transfer."""

import hashlib
import io
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image

from src.services.mcp_inbox import ApprovedParent
from src.services.mcp_media import GALLERY, MAP, MediaQueue

_EDGE = 900
_OWNER = ("package-probe", "session", 1)


def _require(condition: object, message: str) -> None:
    if not condition:
        raise RuntimeError(f"Packaged image transfer failed: {message}")


def _picture() -> bytes:
    result = io.BytesIO()
    pixels = os.urandom(_EDGE * _EDGE * 3)
    Image.frombytes("RGB", (_EDGE, _EDGE), pixels).save(result, "PNG", compress_level=0)
    return result.getvalue()


def _call(media: MediaQueue, tool: str, **args: Any) -> dict[str, Any]:
    size = args.get("byte_count", 0)
    item, reserved = media.inbox.exchange(*_OWNER[:2], tool, args, size)
    purpose = args.get("purpose", GALLERY)
    return media.admit_transfer(_OWNER, tool, item, reserved, 0, purpose)


def _stage(
    media: MediaQueue, transfer: str, data: bytes, purpose: str, digest: str
) -> tuple[dict[str, Any], list[bytes]]:
    """Copy one picture in place and wait for its staged bytes."""
    job = _call(
        media,
        "prepare_image_import",
        transfer_id=transfer,
        byte_count=len(data),
        sha256=digest,
        purpose=purpose,
    )
    Path(job["destination"]).write_bytes(data)
    query = dict(import_id=job["import_id"])
    status = media.request(_OWNER, "stage_image", query)
    limit = time.monotonic() + 60
    while status["state"] == "processing":
        _require(time.monotonic() < limit, "staging did not finish")
        time.sleep(0.02)
        status = media.request(_OWNER, "get_image_import_status", query)
    images = media.jobs[job["import_id"]].images.values()
    return status, [picture.image for picture in images]


def probe_images() -> dict[str, object]:
    """Convert, keep and refuse pictures without opening or changing a world."""
    data = _picture()
    digest = hashlib.sha256(data).hexdigest()
    with TemporaryDirectory(
        prefix="kraken-image-probe-", ignore_cleanup_errors=True
    ) as temp:
        root = Path(temp).resolve()
        media = MediaQueue()
        media.set_parent(ApprovedParent.select(str(root)))
        try:
            proof = _call(media, "prepare_image_transfer", workspace=str(root))
            Path(proof["destination"]).write_bytes(proof["challenge"].encode("ascii"))
            transfer = proof["transfer_id"]
            _call(media, "verify_image_transfer", transfer_id=transfer)
            _, gallery = _stage(media, transfer, data, GALLERY, digest)
            _require(
                gallery and gallery[0][8:12] == b"WEBP",
                "gallery image was not converted",
            )
            _, kept = _stage(media, transfer, data, MAP, digest)
            _require(kept == [data], "map bytes changed")
            status, _ = _stage(media, transfer, data, MAP, "0" * 64)
            _require(
                status.get("reason_code") == "IMAGE_DIGEST",
                "a wrong checksum was accepted",
            )
        finally:
            media.purge()
    return {
        "bytes": len(data),
        "gallery_converted": True,
        "map_unchanged": True,
        "wrong_checksum_refused": True,
    }
