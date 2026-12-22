"""Console-only local MCP relay; it cannot enable sharing or access world files."""

import asyncio
import logging
import os
import re
import secrets
import sys
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from src.core.mcp_access import DEADLINE_SECONDS, failure
from src.integrations.mcp.discovery import SessionDiscovery
from src.integrations.mcp.errors import bridge_failure
from src.integrations.mcp.tools import create_catalogue

_instance = secrets.token_hex(32)
_identity = ""
_observation_id = secrets.token_hex(12)
_arguments: list[str] = []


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


async def forward(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Discover each call afresh, so restarts never reuse revoked credentials."""
    try:
        descriptor = SessionDiscovery().read()
        async with asyncio.timeout(DEADLINE_SECONDS + 1):
            async with httpx2.AsyncClient(
                headers={
                    "Authorization": f"Bearer {descriptor['token']}",
                    **profile_header(),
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
                    data = result.structured_content
                    if not isinstance(data, dict) or not isinstance(
                        data.get("status"), str
                    ):
                        return failure("PROTOCOL_ERROR")
                    if result.is_error and data["status"] == "OK":
                        return failure("PROTOCOL_ERROR")
                    for content in result.content:
                        if content.type == "image" and data["status"] == "OK":
                            data["_image"] = content.data
                    return data
    except Exception as exc:
        global _instance
        _instance = secrets.token_hex(32)
        return bridge_failure(exc)


async def _disconnect() -> None:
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


def main() -> None:
    """Serve only protocol messages on stdout; no Qt or app startup."""
    if sys.argv[1:] == ["--media-helper"]:
        from src.services.mcp_image_helper import media_main

        media_main()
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
        create_catalogue(forward).run(transport="stdio")
    finally:
        asyncio.run(_disconnect())


if __name__ == "__main__":
    main()
