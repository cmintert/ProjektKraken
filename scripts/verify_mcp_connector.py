"""Verify a source or packaged MCP relay against a disposable queued-worker host.

On Windows, run packaged probes with native Python. Store Python can redirect
LocalAppData, hiding the host's discovery file from the packaged relay. When
borrowing project site-packages, include them in PYTHONPATH for child helpers
and load their .pth files with site.addsitedir in the host. Use a fresh report
directory for each run. These checks do not exercise an external desktop client.
"""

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
from src.services.mcp_inbox import ApprovedParent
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
        "prepare_upload": {
            "purpose": "gallery_image",
            "byte_count": 1,
            "sha256": "0" * 64,
        },
        "prepare_image_transfer": {"workspace": "untrusted"},
        "verify_image_transfer": {"transfer_id": "invalid"},
        "prepare_image_import": {},
        "stage_image": {"import_id": "missing"},
        "request_image_selection": {},
        "get_image_import_status": {"import_id": "missing"},
        "discard_staged_image": {"import_id": "missing"},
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
        if name == "request_capabilities":
            assert (
                response.structured_content["reason_code"]
                == "CONFIGURE_CONNECTOR_PROFILE"
            )
            assert (
                "client_connections" in response.structured_content["suggested_action"]
            )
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


def _launch(executable: Path | None) -> list[str]:
    if executable:
        return [str(executable.resolve())]
    return [
        sys.executable,
        str(Path(__file__).resolve().parents[1] / "mcp_launcher.py"),
    ]


async def _write_probe(
    executable: Path | None, decisions: queue.Queue, workspace: Path
) -> None:
    """Check a disposable profile only against the seeded host."""
    profile = "probe-" + uuid.uuid4().hex
    secret = secrets.token_hex(32)
    identity = hashlib.sha256(secret.encode()).hexdigest()
    service = "ProjektKraken.MCP"
    keyring.set_password(service, profile, secret)
    try:
        params = StdioServerParameters(
            command=_launch(executable)[0],
            args=[*_launch(executable)[1:], "--profile", profile],
        )
        async with Client(params, cache=None) as client:

            async def call(tool: str, **kwargs: Any) -> dict:
                result = await client.call_tool(tool, kwargs)
                return result.structured_content

            capabilities = (await call("get_capabilities"))["data"]
            assert capabilities["connection"]["identity"] == "identified"
            assert capabilities["authoring"]["client"] == identity[:12]
            assert capabilities["authoring"]["mode"] == "read"
            assert "request_capabilities" in capabilities["tools"]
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
                decisions.put(
                    (
                        identity,
                        session,
                        action,
                        done,
                        ApprovedParent.select(str(workspace)),
                    )
                )
                assert await asyncio.to_thread(done.wait, 5)

            await decide("allow")
            validated = await call("validate_changeset", changeset=data)
            assert validated["data"]["required_groups"] == ["create"]
            result = await call("submit_changeset", mode="commit", changeset=data)
            assert result["status"] == "OK", result["status"]
            assert result["data"]["outcome"] == "committed"
            recovered = await call(
                "get_changeset_status",
                world_id="connector-test",
                idempotency_key="probe",
            )
            assert recovered["data"] == result["data"]
            access = (await call("get_capabilities"))["data"]["authoring"]
            assert access["groups"] == ["create", "media"]
            assert not access["pending"] and access["decision"] == 1
            await _media_probe(call, executable, result["data"]["ids"]["a"], workspace)
            await decide("revoke")
            assert (await call("submit_changeset", mode="commit", changeset=data))[
                "status"
            ] == "PERMISSION_DENIED"
    finally:
        keyring.delete_password(service, profile)


async def _media_probe(
    call: Any, executable: Path | None, owner: str, workspace: Path
) -> None:
    """Check the image helper and direct attachment through stdio."""
    import os
    import subprocess
    from io import BytesIO

    from PIL import Image

    proof = (await call("prepare_image_transfer", workspace=str(workspace)))["data"]
    token = proof["transfer_id"]
    target = Path(proof["destination"])
    assert target.is_relative_to(workspace / ".kraken-inbox")
    target.write_bytes(proof["challenge"].encode("ascii"))
    verified = await call("verify_image_transfer", transfer_id=token)
    assert verified["data"]["state"] == "ready"
    if source := os.getenv("KRAKEN_TEST_MEDIA"):
        raw = Path(source).read_bytes()
    else:
        buffer = BytesIO()
        Image.new("RGB", (64, 48), "blue").save(buffer, "PNG")
        raw = buffer.getvalue()
    job = (await call("prepare_image_import", transfer_id=token, byte_count=len(raw)))[
        "data"
    ]
    path = Path(job["destination"])
    assert path.parent == target.parent
    path.write_bytes(raw)
    encoded = await asyncio.to_thread(
        subprocess.run,
        [*_launch(executable), "--media-helper"],
        input=path.read_bytes(),
        stdout=subprocess.PIPE,
        timeout=45,
        check=True,
    )
    assert encoded.stdout.split(b"\n", 1)[1].startswith(b"RIFF")
    await call("stage_image", import_id=job["import_id"])
    for _ in range(100):
        state = (await call("get_image_import_status", import_id=job["import_id"]))[
            "data"
        ]
        if state["state"] != "processing":
            break
        await asyncio.sleep(0.1)
    assert state["state"] == "ready"
    saved = (await call("get_authoring_baseline", kind="entity", id=owner))["data"]
    op = dict(
        operation="attach_image",
        owner=dict(kind="entity", id=owner),
        caption="Portrait",
        expected_revision=saved["gallery_revision"],
        staged_image_id=state["images"][0]["staged_image_id"],
    )
    batch = dict(
        world_id="connector-test",
        version=1,
        title="Portrait",
        idempotency_key="image",
        operations=[op],
    )
    result = await call("submit_changeset", mode="commit", changeset=batch)
    assert result["status"] == "OK", result["status"]
    attachment = result["data"]["attachments"][0]["id"]
    assert attachment in str(await call("list_attachments", kind="entity", id=owner))


def _decide(coordinator: McpCoordinator, decisions: queue.Queue) -> None:
    if not decisions.empty() and coordinator._session:
        identity, session, action, done, parent = decisions.get_nowait()
        for sid, grant in coordinator._session.authority.rows().items():
            if (
                sid.startswith(session)
                and coordinator._session.authority.sessions[sid].client == identity
            ):
                coordinator._session.authority.media.set_parent(identity, parent)
                coordinator.decide(sid, action, grant["decision"])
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
            await _write_probe(
                arguments.executable, decisions, arguments.report.parent.resolve()
            )
            results["workspace_image"] = "passed"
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
