"""Media and change calls leave a trace without arguments or identifiers."""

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
def test_refused_change_logs_codes_only(tool, caplog):
    changes = {"operations": [{"operation": "create_entity", "name": SECRET}]}
    result = dict(status="ERROR", code="CONFLICT", reason_code="STATE_TIME_TAKEN")
    text = call(result, tool, {"changeset": changes}, caplog)
    assert f"tool={tool} status=ERROR code=CONFLICT" in text
    assert "reason=STATE_TIME_TAKEN" in text and SECRET not in text


@pytest.mark.parametrize(
    ("answer", "logged"),
    [
        (dict(status="OK", native="apply"), True),
        (dict(status="ERROR", code="CONFLICT", native="apply"), True),
        (dict(status="OK", native="preview", data=SECRET), False),
    ],
)
def test_review_outcomes_are_logged_without_content(answer, logged, caplog):
    from src.app.coordinators.mcp_coordinator import _log_review

    with caplog.at_level(logging.INFO, logger="src.services.mcp_session"):
        _log_review(answer)
    assert ("tool=review_apply" in caplog.text) is logged
    assert SECRET not in caplog.text


def test_reads_stay_quiet(caplog):
    text = call({"status": "OK"}, "read_map", {"id": SECRET}, caplog)
    assert "MCP call" not in text
