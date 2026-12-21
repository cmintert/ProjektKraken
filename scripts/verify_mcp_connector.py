"""Verify a built MCP console relay against a disposable queued-worker host."""

import argparse
import asyncio
import hashlib
import json
import queue
import secrets
import sys
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import keyring
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from PySide6.QtCore import Q_ARG, QMetaObject, Qt, QThread, QTimer
from PySide6.QtWidgets import QApplication

from scripts.mcp_verification_fixture import PLAYHEAD, WORLD_NOW, cases, seed
from src.app.command_coordinator import CommandCoordinator
from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.commands.registry import get_command_types
from src.core.mcp_access import SHARING_SCOPES, TOOLS
from src.services.worker import DatabaseWorker


def _describe(error: BaseException, token: str) -> list[str]:
    """Keep disposable-host diagnostics useful without recording credentials."""
    if isinstance(error, BaseExceptionGroup):
        return [item for child in error.exceptions for item in _describe(child, token)]
    message = str(error).replace(token, "[redacted]") if token else str(error)
    return [f"{type(error).__name__}: {message}"]


async def _exercise(
    client: Client, facts: dict[str, str], expected: str, errors: list[dict[str, Any]]
) -> list[str]:
    """Verify every tool, exact continuation and structured tool-error forwarding."""
    tested = []
    for name, args in cases(facts).items():
        response = await client.call_tool(name, {**args, "expected_revision": expected})
        assert response.structured_content["status"] == "OK", (
            name,
            response.structured_content,
        )
        if name == "get_image_preview":
            assert any(content.type == "image" for content in response.content)
        if name == "get_time_context":
            assert (
                response.structured_content["data"]["world_now"]["lore_day"]
                == WORLD_NOW
            )
            assert (
                response.structured_content["data"]["playhead"]["lore_day"] == PLAYHEAD
            )
        if name == "get_world_overview":
            counts = response.structured_content["data"]["counts"]["relationships"]
            assert counts["total_saved"] == len(
                {facts["relation_id"], facts["event_relation_id"]}
            )
            assert counts["by_endpoint_kinds"]["event_to_event"] == 1
        if name == "browse_relationships":
            assert {
                row["id"] for row in response.structured_content["data"]["rows"]
            } == {facts["relation_id"], facts["event_relation_id"]}
        tested.append(name)
    denied = {
        "request_capabilities": {"mode": "direct", "groups": ["create"]},
        "validate_changeset": {"changeset": {}},
        "submit_changeset": {"mode": "commit", "changeset": {}},
        "get_changeset_status": {
            "world_id": "connector-test",
            "idempotency_key": "missing",
        },
    }
    for name, args in denied.items():
        response = await client.call_tool(name, args)
        assert response.structured_content["status"] in {
            "AUTH_REQUIRED",
            "PERMISSION_DENIED",
        }
        tested.append(name)
    for name, args in {
        "prepare_generation_experiment": dict(
            kind="entity", target_id=facts["entity_id"], idempotency_key="disabled"
        ),
        "get_generation_experiment": dict(experiment_id="missing"),
        "start_generation_trial": dict(
            experiment_id="missing", idempotency_key="disabled"
        ),
        "get_generation_trial": dict(experiment_id="missing", trial_id="missing"),
        "cancel_generation_experiment": dict(experiment_id="missing"),
    }.items():
        response = await client.call_tool(name, args)
        assert response.structured_content["status"] == "SCOPE_DISABLED", name
        tested.append(name)
    assert set(tested) == set(TOOLS), set(TOOLS).symmetric_difference(tested)
    text, cursor = [], None
    while True:
        response = await client.call_tool(
            "read_object_section",
            {
                "kind": "entity",
                "id": facts["entity_id"],
                "section": "description",
                "cursor": cursor,
                "expected_revision": expected,
            },
        )
        page = response.structured_content["data"]
        text.append(page["text"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert "".join(text) == facts["description"]
    missing = await client.call_tool("get_object", {"kind": "entity", "id": "missing"})
    assert missing.is_error and missing.structured_content["status"] == "NOT_FOUND"
    for tool, arguments, status, reason in (
        (
            "browse_world",
            {"cursor": "invalid-cursor"},
            "STALE_CURSOR",
            "INVALID_CURSOR",
        ),
        (
            "get_context",
            {"kind": "entity", "id": facts["entity_id"], "mode": "at_playhead"},
            "INVALID_DATE",
            "LORE_DAY_REQUIRED",
        ),
    ):
        invalid = await client.call_tool(tool, arguments)
        assert invalid.is_error
        assert invalid.structured_content["status"] == status
        assert invalid.structured_content["reason_code"] == reason
        assert invalid.structured_content["retryable"] is False
        errors.append({"tool": tool, **invalid.structured_content})
        healthy = await client.call_tool("get_active_world", {})
        assert healthy.structured_content["status"] == "OK"
    return tested


async def _write_probe(executable: Path, decisions: queue.Queue) -> None:
    """Check a disposable profile only against the seeded host."""
    profile = "probe-" + uuid.uuid4().hex
    secret = secrets.token_hex(32)
    identity = hashlib.sha256(secret.encode()).hexdigest()
    service = "ProjektKraken.MCP"
    keyring.set_password(service, profile, secret)
    try:
        params = StdioServerParameters(
            command=str(executable.resolve()), env={"KRAKEN_MCP_PROFILE": profile}
        )
        async with Client(params, cache=None) as client:

            async def call(tool: str, **kwargs: Any) -> dict:
                result = await client.call_tool(tool, kwargs)
                return result.structured_content

            data = dict(
                world_id="connector-test",
                version=1,
                title="Trip",
                idempotency_key="probe",
                operations=[
                    dict(
                        operation="create_entity", temp_id="a", name="A", type="Person"
                    )
                ],
            )
            assert (await call("submit_changeset", mode="commit", changeset=data))[
                "status"
            ] == "PERMISSION_DENIED"
            response = await call(
                "request_capabilities", mode="direct", groups=["create"]
            )
            assert response["status"] == "OK", response["status"]
            session = response["data"]["session"]

            async def decide(action: str) -> None:
                done = threading.Event()
                decisions.put((identity, session, action, done))
                assert await asyncio.to_thread(done.wait, 5)

            await decide("allow")
            result = await call("submit_changeset", mode="commit", changeset=data)
            assert result["status"] == "OK", result["status"]
            assert result["data"]["outcome"] == "committed"
            await asyncio.sleep(0.25)
            recovered = await call(
                "get_changeset_status",
                world_id="connector-test",
                idempotency_key="probe",
            )
            assert recovered["data"] == result["data"]
            await decide("revoke")
            assert (await call("submit_changeset", mode="commit", changeset=data))[
                "status"
            ] == "PERMISSION_DENIED"
    finally:
        keyring.delete_password(service, profile)


def _decide(coordinator: McpCoordinator, decisions: queue.Queue) -> None:
    if not decisions.empty() and coordinator._session:
        identity, session, action, done = decisions.get_nowait()
        for sid, grant in coordinator._session.authority.rows().items():
            if (
                sid.startswith(session)
                and coordinator._session.authority.sessions[sid].client == identity
            ):
                coordinator.decide(sid, action, grant["epoch"])
                done.set()


def main() -> None:
    """Verify protocol modes without installing or altering client accounts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--authoring", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    arguments = parser.parse_args()
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    path = str((arguments.report.parent / "connector-test.kraken").resolve())
    facts = seed(Path(path))
    thread = QThread()
    worker = DatabaseWorker(path, get_command_types())
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    context = {
        "world_id": "connector-test",
        "world_name": "Connector test",
        "database": path,
    }
    coordinator = McpCoordinator(
        lambda: context,
        lambda: worker.db_service,
        thread,
        view_context=lambda: {"world_now": WORLD_NOW, "playhead": PLAYHEAD},
    )
    results: dict[str, object] = {}
    decisions: queue.Queue = queue.Queue()
    commands = CommandCoordinator(
        SimpleNamespace(current_world=SimpleNamespace(id="connector-test"))
    )
    commands.command_requested.connect(
        worker.run_command, Qt.ConnectionType.QueuedConnection
    )
    coordinator.submit_command = lambda cmd, keys: commands.try_execute_command(cmd)
    worker.command_finished.connect(
        coordinator.command_finished, Qt.ConnectionType.QueuedConnection
    )

    async def calls() -> None:
        for mode in ("legacy", "auto"):
            async with Client(
                StdioServerParameters(
                    command=str(arguments.executable.resolve())
                    if arguments.executable
                    else sys.executable,
                    args=[]
                    if arguments.executable
                    else ["-m", "src.integrations.mcp.connector"],
                ),
                mode=mode,
                cache=None,
            ) as client:
                tools = await client.list_tools()
                assert {tool.name for tool in tools.tools} == set(TOOLS)
                result = await client.call_tool("get_active_world")
                results[f"{mode}_result"] = result.structured_content
                assert result.structured_content["data"]["id"] == "connector-test"
                expected = result.structured_content["revision"]
                errors: list[dict[str, Any]] = []
                results[f"{mode}_tools"] = await _exercise(
                    client, facts, expected, errors
                )
                results[f"{mode}_errors"] = errors
                results[mode] = "passed"
        if arguments.authoring:
            await _write_probe(arguments.executable, decisions)
            results["authoring"] = "passed"

    def run_client() -> None:
        try:
            asyncio.run(calls())
        except Exception as exc:
            results["error"] = type(exc).__name__
            results["error_details"] = _describe(
                exc, coordinator._session.token if coordinator._session else ""
            )

    def initialized(success: bool) -> None:
        if success:
            QMetaObject.invokeMethod(
                worker,
                "initialize_history",
                Qt.ConnectionType.QueuedConnection,
                Q_ARG(str, "connector-test"),
            )
            coordinator.set_scopes([s for s in SHARING_SCOPES if s != "generation"])
            coordinator.enable()
        else:
            results["error"] = "Database initialization failed"
            app.quit()

    caller: threading.Thread | None = None

    def changed(state: dict) -> None:
        nonlocal caller
        if state["state"] == "Active" and caller is None:
            caller = threading.Thread(target=run_client)
            caller.start()

    poll = QTimer()
    poll.setInterval(50)

    def finished() -> None:
        _decide(coordinator, decisions)
        if caller is not None and not caller.is_alive():
            coordinator.stop()
            if coordinator.snapshot()["state"] == "Off":
                app.quit()

    poll.timeout.connect(finished)
    poll.start()
    QTimer.singleShot(90000, app.quit)
    worker.initialized.connect(initialized, Qt.ConnectionType.QueuedConnection)
    coordinator.changed.connect(changed)
    QMetaObject.invokeMethod(
        worker, "initialize_db", Qt.ConnectionType.QueuedConnection
    )
    try:
        app.exec()
    finally:
        coordinator.stop()
        coordinator._poll.stop()
        QMetaObject.invokeMethod(
            worker, "cleanup", Qt.ConnectionType.BlockingQueuedConnection
        )
        thread.quit()
        thread.wait(5000)
    if caller is not None:
        caller.join(15)
    results["evidence"] = (
        "packaged connector" if arguments.executable else "source connector"
    ) + " against queued-worker verification host"
    arguments.report.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    if (
        results.get("legacy") != "passed"
        or results.get("auto") != "passed"
        or (arguments.authoring and results.get("authoring") != "passed")
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
