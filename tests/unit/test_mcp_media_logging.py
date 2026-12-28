"""Media calls leave a diagnosable trace without arguments or identifiers."""

import asyncio
import logging

import pytest

from src.services.mcp_session import McpSession

pytestmark = pytest.mark.ci_fast

SECRET = "C:/private/artwork.png"


def call(result, tool, arguments, caplog):
    session = McpSession(
        {"world_id": "w"},
        lambda request: session.complete(
            dict(request_id=request["request_id"], result=result)
        ),
    )
    with caplog.at_level(logging.INFO, logger="src.services.mcp_session"):
        assert asyncio.run(session.call(tool, arguments)) == result
    return caplog.text


def test_failed_media_call_logs_its_reason_only(caplog):
    result = dict(status="ERROR", code="BUSY", reason_code="IMAGE_QUOTA")
    text = call(result, "prepare_image_transfer", {"workspace": SECRET}, caplog)
    assert "tool=prepare_image_transfer status=ERROR code=BUSY" in text
    assert "reason=IMAGE_QUOTA" in text
    assert SECRET not in text


@pytest.mark.parametrize("tool", ["submit_changeset", "validate_changeset"])
def test_attaching_an_image_is_logged(tool, caplog):
    changes = {"operations": [{"operation": "attach_image", "caption": SECRET}]}
    text = call({"status": "OK"}, tool, {"changeset": changes}, caplog)
    assert f"tool={tool} status=OK" in text and SECRET not in text


def test_other_calls_stay_quiet(caplog):
    changes = {"operations": [{"operation": "create_entity"}]}
    text = call({"status": "OK"}, "submit_changeset", {"changeset": changes}, caplog)
    assert "MCP media call" not in text
