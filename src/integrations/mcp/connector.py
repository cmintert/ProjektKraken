"""Console-only local MCP relay; it cannot enable sharing or access world files."""

import asyncio
import logging
import os
import re
import secrets
import sys
import time
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from src.core.mcp_access import DEADLINE_SECONDS, failure
from src.integrations.mcp.discovery import SessionDiscovery
from src.integrations.mcp.errors import bridge_failure
from src.integrations.mcp.tools import IMAGE_WAIT_SECONDS, create_catalogue

_instance = secrets.token_hex(32)
_identity = ""
_observation_id = secrets.token_hex(12)
_arguments: list[str] = []
_RECOVERY_SECONDS = 30
_interrupted: tuple[str, str, float] | None = None


def _selection() -> tuple[str, str]:
    env = os.environ.get("KRAKEN_MCP_PROFILE", "")
    if _arguments:
        match _arguments:
            case ["--profile", name]:
                pass
            case _:
                return "", "invalid"
        if env and name != env:
            return "", "conflict"
    elif env:
        name = env
    else:
        return "", "anonymous"
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name):
        return "", "invalid"
    return name, "identified"


def _credential(name: str) -> str:
    import keyring

    service = "ProjektKraken.MCP"
    value = keyring.get_password(service, name)
    if not value:
        value = secrets.token_hex(32)
        keyring.set_password(service, name, value)
    return value


def profile_header() -> dict[str, str]:
    """Report safe diagnostics separately from the proof of possession."""
    global _identity
    name, state = _selection()
    headers = {
        "X-Kraken-Identity": state,
        "X-Kraken-Relay": "1",
        "X-Kraken-Instance": _observation_id,
    }
    if name:
        try:
            _identity = _identity or _credential(name)
        except Exception:
            headers["X-Kraken-Identity"] = "keyring_unavailable"
            return headers
        if not re.fullmatch("[0-9a-f]{64}", _identity):
            headers["X-Kraken-Identity"] = "rejected"
            return headers
        headers["X-Kraken-Author"] = _identity + "." + _instance
    return headers


def _resume(token: str) -> None:
    """Only reuse a proof on a bounded interruption of this activation."""
    global _instance, _interrupted
    if _interrupted is None:
        return
    original, proof, deadline = _interrupted
    if (
        token != original
        or time.monotonic() >= deadline
        or profile_header().get("X-Kraken-Author") != proof
    ):
        _instance = secrets.token_hex(32)
        _interrupted = None


def _interruption(error: dict[str, Any], token: str, proof: str) -> None:
    global _instance, _interrupted
    if error["status"] in {"BUSY", "INVALID_INPUT", "REQUEST_TOO_LARGE"}:
        return
    if token and proof and error.get("retryable"):
        if _interrupted is None:
            _interrupted = (token, proof, time.monotonic() + _RECOVERY_SECONDS)
        return
    _instance = secrets.token_hex(32)
    _interrupted = None
    error["reauthorization_required"] = True


def _recovery(tool: str, data: dict[str, Any]) -> dict[str, Any]:
    """Never suggest replaying an uncertain submission before receipt lookup."""
    if tool == "submit_changeset" and data["status"] in {
        "TIMEOUT",
        "TRANSIENT_FAILURE",
        "PROTOCOL_ERROR",
        "UNAVAILABLE",
        "INTERNAL_ERROR",
    }:
        data["retryable"] = False
        data.pop("retry_after_ms", None)
        data["suggested_action"] = (
            "check_get_changeset_status_with_original_world_and_key_before_retry"
        )
    return data


async def forward(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Discover each call afresh, so restarts never reuse revoked credentials."""
    global _interrupted
    token = proof = ""
    try:
        descriptor = SessionDiscovery().read()
        token = descriptor["token"]
        _resume(token)
        headers = profile_header()
        proof = headers.get("X-Kraken-Author", "")
        async with asyncio.timeout(DEADLINE_SECONDS + 1):
            async with httpx2.AsyncClient(
                headers={
                    "Authorization": f"Bearer {descriptor['token']}",
                    **headers,
                },
                follow_redirects=False,
                trust_env=False,
                timeout=DEADLINE_SECONDS,
            ) as http:
                async with Client(
                    streamable_http_client(
                        f"http://127.0.0.1:{descriptor['port']}/mcp",
                        http_client=http,
                    ),
                    cache=None,
                ) as client:
                    result = await client.call_tool(tool, arguments)
                    if _interrupted and _interrupted[:2] == (token, proof):
                        _interrupted = None
                    data = result.structured_content
                    if not isinstance(data, dict) or not isinstance(
                        data.get("status"), str
                    ):
                        return _recovery(tool, failure("PROTOCOL_ERROR"))
                    if result.is_error and data["status"] == "OK":
                        return _recovery(tool, failure("PROTOCOL_ERROR"))
                    for content in result.content:
                        if content.type == "image" and data["status"] == "OK":
                            data["_image"] = content.data
                    return _recovery(tool, data)
    except Exception as exc:
        error = bridge_failure(exc)
        _interruption(error, token, proof)
        return _recovery(tool, error)


async def _disconnect() -> None:
    global _instance, _interrupted
    try:
        descriptor = SessionDiscovery().read()
        async with httpx2.AsyncClient(trust_env=False, timeout=1) as http:
            await http.post(
                f"http://127.0.0.1:{descriptor['port']}/mcp",
                headers={
                    "Authorization": f"Bearer {descriptor['token']}",
                    "X-Kraken-End": "1",
                    **profile_header(),
                },
            )
    except Exception:
        logging.debug("Connector session already unavailable")
    finally:
        _instance = secrets.token_hex(32)
        _interrupted = None


def main() -> None:
    """Serve only protocol messages on stdout; no Qt or app startup."""
    if sys.argv[1:] == ["--media-helper"]:
        from src.services.mcp_image_helper import media_main

        media_main()
        return
    if sys.argv[1:] == ["--map-helper"]:
        from src.services.mcp_image_helper import map_main

        map_main()
        return
    if sys.argv[1:] == ["--image-helper"]:
        from src.services.mcp_image_helper import main as image_main

        image_main()
        return
    if sys.argv[1:] == ["--semantic-helper"]:
        from src.services.mcp_semantic_helper import main as semantic_main

        semantic_main()
        return
    _arguments[:] = sys.argv[1:]
    logging.basicConfig(level=logging.CRITICAL)
    try:
        create_catalogue(forward, IMAGE_WAIT_SECONDS).run(transport="stdio")
    finally:
        asyncio.run(_disconnect())


if __name__ == "__main__":
    main()
