"""Measure synthetic MCP validation and atomic SQLite history on a worker thread.

Run as a standalone module. Candidate limits apply only inside this process.
"""

import json
import logging
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from src.commands import mcp_planning
from src.commands.mcp_authoring import AuthoringTask
from src.commands.mcp_changes import McpChangesCommand
from src.services.command_execution import execute_with_history
from src.services.db_service import DatabaseService
from src.services.history_service import HistoryService
from src.services.mcp_authority import Authority


def workload(count: int, kib: int) -> str:
    """Create an investigation with named people, incidents and links."""
    ops: list[dict[str, Any]] = []
    for i in range(count):
        op: dict[str, Any]
        match i % 3:
            case 0:
                op = dict(
                    operation="create_entity", name=f"Dispatcher {i}", type="Person"
                )
            case 1:
                op = dict(
                    operation="create_event", name=f"Call {i}", lore_date=float(i)
                )
            case _:
                op = dict(
                    operation="create_relation",
                    rel_type="witnessed",
                    source=dict(kind="entity", temp_id=str(i - 2)),
                    target=dict(kind="event", temp_id=str(i - 1)),
                )
        ops.append(dict(op, temp_id=str(i)))
    data = dict(
        world_id="w",
        version=1,
        title="Night shift",
        idempotency_key="k",
        operations=ops,
    )
    prose = [op for op in ops if op["operation"] != "create_relation"]
    size = (kib * 1024 - len(json.dumps(data))) // len(prose) - 20
    for op in prose:
        op["description"] = (
            "The phone rang at the closed hospital. " * (size // 39 + 1)
        )[:size]
    return json.dumps(data)


def measure(payload: str) -> dict[str, Any]:
    """Include planning, the history transaction and receipt generation."""
    with tempfile.TemporaryDirectory() as root:
        db = DatabaseService(str(Path(root) / "probe.kraken"))
        db.connect()
        try:
            auth = Authority()
            auth.request("client", "sid", "direct", ["create"])
            auth.decide("sid", "allow", 0)
            task = AuthoringTask(lambda: db, lambda generation: auth)
            ready: list[dict[str, Any]] = []
            task.ready.connect(ready.append)
            start = time.monotonic()
            request = dict(
                generation="g",
                world_id="w",
                database=str(db.db_path),
                client="client",
                sid="sid",
                epoch=1,
                deadline=start + 10,
                tool="validate_changeset",
                arguments=dict(changeset=json.loads(payload)),
            )
            task.dispatch(request)
            validated = time.monotonic()
            # Measure the unthrottled pair and report which would hit the old gate.
            auth.sessions["sid"].last_call = 0
            task.dispatch(
                dict(
                    request,
                    tool="submit_changeset",
                    arguments=dict(mode="commit", changeset=json.loads(payload)),
                )
            )
            queued = ready.pop()
            command = McpChangesCommand(queued["title"])
            command.restore_base_state(queued["base"])
            result = execute_with_history(
                db, HistoryService(db, "w"), command, "execute"
            )
            if not result.success:
                raise RuntimeError("Synthetic commit failed")
            return dict(
                bytes=len(payload),
                validation_ms=round((validated - start) * 1000),
                total_ms=round((time.monotonic() - start) * 1000),
                receipt_bytes=len(json.dumps(result.data["receipt"])),
            )
        finally:
            db.close()


def main() -> None:
    """Sample Qt timer gaps and Python allocations during the matrix."""
    app = QCoreApplication([])
    logging.basicConfig(level=logging.WARNING)
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        patch.object(mcp_planning, "MAX_OPERATIONS", 100),
    ):
        for count in (20, 50, 100):
            for kib in (64, 128, 256):
                body = workload(count, kib)
                ticks = [time.monotonic()]
                loop = QEventLoop()
                timer = QTimer(app)
                tracemalloc.start()
                future = pool.submit(measure, body)

                def tick() -> None:
                    ticks.append(time.monotonic())
                    if future.done():
                        loop.quit()

                timer.timeout.connect(tick)
                timer.start(10)
                loop.exec()
                timer.stop()
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
                gap = max(b - a for a, b in zip(ticks, ticks[1:], strict=False))
                logging.warning(
                    "operations=%s KiB=%s peak_KiB=%s max_tick_ms=%s %s",
                    count,
                    kib,
                    peak // 1024,
                    round(gap * 1000),
                    future.result(),
                )


if __name__ == "__main__":
    main()
