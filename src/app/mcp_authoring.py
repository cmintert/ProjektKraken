"""Worker-side preparation for connector and native review requests."""

import json
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from src.commands.mcp_planning import prepare
from src.core.mcp_access import MAX_RESULT_BYTES, McpFailure, failure
from src.services.mcp_authority import Authority
from src.services.mcp_baselines import baseline
from src.services.mcp_contracts import check_preconditions
from src.services.mcp_read_service import McpReadService
from src.services.mcp_read_task import DatabaseProvider


class AuthoringTask(QObject):
    """Run on the existing database thread with detached request data."""

    finished = Signal(dict)

    def __init__(
        self, database: DatabaseProvider, authority: Callable[[str], Authority | None]
    ) -> None:
        """Bind worker-owned storage and thread-safe generation lookup."""
        super().__init__()
        self.database = database
        self.authority = authority

    @Slot(dict)
    def run(self, r: dict[str, Any]) -> None:
        """Keep validation errors free of private paths and saved prose."""
        try:
            result = {
                "status": "OK",
                "world_id": r["world_id"],
                "data": self.dispatch(r),
            }
            if len(json.dumps(result).encode()) > MAX_RESULT_BYTES:
                raise McpFailure("RESULT_TOO_LARGE")
        except McpFailure as exc:
            result = exc.as_result()
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            result = failure("INVALID_ARGUMENT", "CHECK_CHANGESET")
        except Exception:
            result = failure("INTERNAL_ERROR")
        self.finished.emit(dict(request_id=r["request_id"], result=result))

    def dispatch(self, r: dict[str, Any]) -> dict[str, Any]:
        """Resolve the current activation before touching the world."""
        db = self.database()
        auth = self.authority(r["generation"])
        if not db or str(db.db_path) != r["database"] or not auth:
            raise McpFailure("WORLD_CHANGED")
        args = r["arguments"]
        world = r["world_id"]
        check_preconditions(args, r, McpReadService.revision(db))
        if r["tool"] == "get_authoring_baseline":
            return baseline(db, world, args["kind"], args["id"])
        auth.check(r["sid"], r["epoch"], "propose", set(), start=True)
        plan = prepare(db, world, args["changeset"])
        auth.check(r["sid"], r["epoch"], "propose", plan.groups)
        return dict(
            outcome="validated", timing=plan.timing.review() if plan.timing else None
        )
