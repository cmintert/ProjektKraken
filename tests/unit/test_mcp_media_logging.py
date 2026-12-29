"""Media and change calls leave a trace without arguments or identifiers."""

import asyncio
import logging

import pytest

from src.services.mcp_call_log import CallLog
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
    with caplog.at_level(logging.INFO, logger="src.services.mcp_call_log"):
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
        (dict(status="OK", native="revise", data={"outcome": "conflicted"}), True),
    ],
)
def test_review_outcomes_are_logged_without_content(answer, logged, caplog):
    from src.app.coordinators.mcp_coordinator import _log_review

    with caplog.at_level(logging.INFO, logger="src.services.mcp_call_log"):
        _log_review(answer)
    assert (f"tool=review_{answer['native']}" in caplog.text) is logged
    assert SECRET not in caplog.text


def test_reads_log_their_name_and_duration_only(caplog):
    text = call({"status": "OK"}, "read_map", {"id": SECRET}, caplog)
    assert "tool=read_map status=OK" in text and " ms=" in text
    assert SECRET not in text


def test_change_log_says_what_confirmation_was_sent(caplog):
    """Separates a wrong value from a right value that was refused."""
    log = CallLog()
    issued = dict(fingerprint="f1" * 32, plan_id="plan-1", needs_review=True)

    def record(tool, confirmation=None, result=None):
        changeset = dict(
            idempotency_key=SECRET,
            operations=[{"operation": "update_event"}, {"operation": SECRET}],
        )
        if confirmation:
            changeset["confirmation"] = confirmation
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="src.services.mcp_call_log"):
            log.record(
                tool,
                {"mode": "commit", "changeset": changeset},
                result or {"status": "OK"},
                0.5,
            )
        assert SECRET not in caplog.text and "f1f1" not in caplog.text
        return caplog.text

    validated = record(
        "validate_changeset", result={"status": "OK", "data": {"timing": issued}}
    )
    assert "needs_review=True" in validated and "ops=update_event,other" in validated
    assert "confirmation=missing" in record("submit_changeset")
    assert "confirmation=plan_id" in record("submit_changeset", "plan-1")
    assert "confirmation=unknown_value" in record("submit_changeset", SECRET)
    text = record("submit_changeset", "f1" * 32)
    assert "confirmation=latest_validation" in text
    assert "mode=commit" in text and "ms=500" in text


def test_cancelled_calls_are_logged(caplog):
    async def cancel() -> None:
        session = McpSession({"world_id": "world"}, lambda request: None)
        task = asyncio.create_task(session.call("read_map", {"id": SECRET}))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    with caplog.at_level(logging.INFO, logger="src.services.mcp_call_log"):
        asyncio.run(cancel())
    assert "tool=read_map status=CANCELLED" in caplog.text
    assert SECRET not in caplog.text
