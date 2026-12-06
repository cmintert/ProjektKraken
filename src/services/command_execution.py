"""Atomic command effects and persistent history, behind worker entry points."""

from collections.abc import Callable
from typing import Literal

from src.core.command import CommandProtocol, CommandResult
from src.services.command_transactions import command_transaction
from src.services.db_service import DatabaseService
from src.services.history_service import HistoryService

Action = Literal["execute", "undo", "redo"]


class _FailedResult(Exception):
    silent_transaction_rollback = True

    def __init__(self, result: CommandResult) -> None:
        self.result = result


def execute_with_history(
    database: DatabaseService,
    history: HistoryService | None,
    command: CommandProtocol,
    action: Action,
    *,
    snapshot_command: Callable[[CommandProtocol], dict[str, object]] | None = None,
) -> CommandResult:
    """Commit command effects, history, and any required acknowledgement state."""
    try:
        with command_transaction(database, restore_retry_state=True):
            raw = (
                command.undo(database)
                if action == "undo"
                else command.execute(database)
            )
            result = _normalize(raw, action)
            if not result.success:
                raise _FailedResult(result)
            if history is not None and getattr(command, "is_undoable", True):
                history.record_transition(command, action)
            if snapshot_command is not None:
                try:
                    result.data["command_state"] = snapshot_command(command)
                except Exception as exc:
                    # The database transaction logs exception messages on rollback.
                    raise RuntimeError("Command state snapshot failed.") from exc
        return result
    except _FailedResult as failure:
        return failure.result


def _normalize(raw: object, action: Action) -> CommandResult:
    if isinstance(raw, CommandResult):
        return raw
    if raw is None and action == "undo":
        return CommandResult(success=True)
    if isinstance(raw, bool):
        return CommandResult(success=raw)
    return CommandResult(success=False, message="Invalid command result.")
