"""Command Coordinator.

Handles command execution, undo/redo stack management, and communication with the
database worker thread.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, List, Literal, Optional, cast

from PySide6.QtCore import QObject, Signal, Slot

from src.app.command_feedback import present_deletion_feedback
from src.core.operation_trace import event as trace_event
from src.core.operation_trace import from_request as trace_from_request
from src.core.operation_trace import new_trace, safe_id

if TYPE_CHECKING:
    from src.commands.base_command import BaseCommand, CommandResult
    from src.core.protocols import MainWindowProtocol

logger = logging.getLogger(__name__)

_HistoryAction = Literal["undo", "redo"]


@dataclass
class _PendingHistoryAction:
    action: _HistoryAction
    command: "BaseCommand"
    command_id: str
    world_id: str
    epoch: int
    operation_id: str | None = None

    def matches(self, trace: dict[str, str | int | float], result_name: str) -> bool:
        """Check that the result acknowledges this dispatched attempt."""
        return (
            self.operation_id is not None
            and trace["operation_id"] == self.operation_id
            and trace["action"] == self.action
            and result_name.startswith(f"{self.action.title()}_")
            and trace["command_id"] == self.command_id
            and trace["world_id"] == safe_id(self.world_id)
            and trace["epoch"] == self.epoch
        )


class CommandCoordinator(QObject):
    """Coordinates command execution and worker thread communication.

    Manages:
    - Command submission to worker thread
    - Result handling
    - Undo/redo stack management
    - Command history persistence (Phase 2)

    Attributes:
        command_requested: Signal emitted when a command needs execution.
        undo_requested: Signal emitted when undo operation is requested.
        redo_requested: Signal emitted when redo operation is requested.
        history_changed: Signal emitted when undo/redo history changes.
            Carries two lists of snapshot dicts (undo, redo) so that
            receivers never need to touch live command objects.

    """

    # Signals
    command_requested = Signal(object)
    undo_requested = Signal(object)  # Emits the command to undo
    redo_requested = Signal(object)  # Emits the command to redo
    clear_persistent_history_requested = Signal()
    history_changed = Signal(list, list)  # (undo_snapshots, redo_snapshots)
    command_preparing = Signal(object)  # Main-thread intent enrichment only
    graph_command_finished = Signal(object)

    def __init__(self, main_window: "MainWindowProtocol") -> None:
        """Initialize the command coordinator.

        Args:
            main_window: Reference to the MainWindow instance.

        """
        super().__init__()
        self.window = main_window
        self.undo_stack: List["BaseCommand"] = []
        self.redo_stack: List["BaseCommand"] = []
        self.max_stack_size = 100  # Limit memory usage
        self._pending_history_action: _PendingHistoryAction | None = None
        self._pending_commands: Dict[str, "BaseCommand"] = {}
        self._history_epoch = 0
        self.mutations_suspended = False
        self.defer_command: Callable[["BaseCommand"], bool] | None = None
        logger.debug("CommandCoordinator initialized with undo/redo support")

    # ------------------------------------------------------------------
    # Snapshot helpers
    # ------------------------------------------------------------------

    def _snapshot_cmd(self, cmd: "BaseCommand") -> Dict[str, object]:
        """Create a lightweight, thread-safe snapshot dict from a command.

        The snapshot is a plain dict with only serialisable values so it
        can safely be passed across signal/slot boundaries without
        touching the live command object again.

        Args:
            cmd: The command to snapshot.

        Returns:
            Dict with ``description`` and ``timestamp`` keys.
        """
        try:
            desc = cmd.get_description()
        except Exception:
            desc = cmd.__class__.__name__
        return {
            "description": desc,
            "timestamp": getattr(cmd, "timestamp", None),
        }

    def _build_snapshots(self) -> tuple:
        """Build (undo_snapshots, redo_snapshots) from the current stacks.

        Returns:
            Tuple of two lists of snapshot dicts.
        """
        undo = [self._snapshot_cmd(c) for c in self.undo_stack]
        redo = [self._snapshot_cmd(c) for c in self.redo_stack]
        return undo, redo

    def _emit_history_changed(self) -> None:
        """Emit ``history_changed`` with pre-built snapshot lists.

        All callers should use this helper instead of emitting the signal
        directly so that snapshot creation and signal emission are atomic
        from the perspective of the main-thread event loop.
        """
        undo, redo = self._build_snapshots()
        self.history_changed.emit(undo, redo)

    def _serialize_command(
        self, command: "BaseCommand", action: str = "save"
    ) -> dict[str, object]:
        """Create a worker-safe command intent without sharing a live object."""
        world_id = self._current_world_id()
        payload: dict[str, object] = {
            "type": command.__class__.__name__,
            "data": command.to_dict(),
            "base": command.base_state_dict(),
        }
        trace = new_trace(command, action, world_id, self._history_epoch)
        payload["trace"] = trace
        trace_event(trace, "requested")
        return payload

    def _current_world_id(self) -> str:
        world = getattr(self.window, "current_world", None)
        return str(getattr(world, "id", ""))

    @staticmethod
    def _restore_command(
        payload: object,
        fallback: Optional["BaseCommand"] = None,
    ) -> Optional["BaseCommand"]:
        """Reconstruct canonical worker state on the Qt main thread."""
        if not isinstance(payload, dict):
            return fallback
        data = payload.get("data", {})
        base = payload.get("base", {})
        if not isinstance(data, dict) or not isinstance(base, dict):
            return fallback
        command_class = fallback.__class__ if fallback is not None else None
        if command_class is None:
            from src.commands.registry import get_command_types

            command_class = get_command_types().get(str(payload.get("type", "")))
        if command_class is None:
            return fallback
        try:
            command = command_class.from_dict(data)
            command.restore_base_state(base)
            return command
        except Exception:
            logger.exception(
                "Could not restore canonical command state for %s",
                payload.get("type", ""),
            )
            return fallback

    @Slot(object)
    def load_history_payloads(self, payloads: object) -> None:
        """Restore both ordered stacks, or expose no unsafe partial history."""
        from src.app.history_payloads import restore_stacks

        world_id = self._current_world_id()
        payload_world = payloads.get("world_id") if isinstance(payloads, dict) else None
        if world_id and payload_world is not None and payload_world != world_id:
            return
        try:
            undo, redo = restore_stacks(payloads, self.max_stack_size)
        except Exception:
            logger.exception("Could not restore command history")
            undo, redo = [], []
        else:
            pending = self._pending_history_action
            if (
                pending is not None
                and payload_world == world_id
                and pending.world_id != world_id
            ):
                self._pending_history_action = None
        self.undo_stack, self.redo_stack = undo, redo
        self._emit_history_changed()

    @property
    def history_operation_pending(self) -> bool:
        """Whether undo or redo is being prepared or awaiting its result."""
        return self._pending_history_action is not None

    def begin_exclusive_mutation(self) -> bool:
        """Reserve mutation dispatch after earlier commands have settled."""
        if (
            self.mutations_suspended
            or self._pending_commands
            or self.history_operation_pending
        ):
            return False
        self.mutations_suspended = True
        return True

    def execute_command(self, command: "BaseCommand") -> None:
        """Submit a command from a caller that does not track dispatch acceptance."""
        self.try_execute_command(command)

    def try_execute_command(self, command: "BaseCommand") -> bool:
        """Accept a command for dispatch or deferred review.

        Args:
            command: The command object to execute.

        """
        if self.mutations_suspended:
            logger.warning("Command rejected while mutation dispatch is suspended")
            return False
        if self.defer_command is not None and self.defer_command(command):
            return True
        logger.debug(f"Executing command: {command.__class__.__name__}")
        self.command_preparing.emit(command)
        payload = self._serialize_command(command)
        self.track_command(command)
        self.command_requested.emit(payload)
        return True

    @Slot(object)
    def track_command(self, command: "BaseCommand") -> None:
        """Retain a main-thread command by ID until its worker result arrives."""
        self._pending_commands[command.command_id] = command

    @Slot()
    def undo(self) -> None:
        """Request undo of the last executed command."""
        self._request_history_action("undo")

    @Slot()
    def redo(self) -> None:
        """Request redo of the last undone command."""
        self._request_history_action("redo")

    def _request_history_action(self, action: _HistoryAction) -> None:
        """Reserve the history operation before calling Qt preparation handlers."""
        stack = self.undo_stack if action == "undo" else self.redo_stack
        if self.mutations_suspended or not stack:
            return
        if self.history_operation_pending or self._pending_commands:
            logger.debug("%s skipped while another operation is in progress", action)
            return

        command = stack[-1]
        pending = _PendingHistoryAction(
            action,
            command,
            safe_id(command.command_id),
            self._current_world_id(),
            self._history_epoch,
        )
        self._pending_history_action = pending
        try:
            self.command_preparing.emit(command)
            if not self._can_dispatch_history_action(pending):
                self._release_history_action(pending)
                return
            payload = self._serialize_command(command, action)
            if not self._can_dispatch_history_action(pending):
                self._release_history_action(pending)
                return
            trace = trace_from_request(payload)
            if trace is None or trace["command_id"] != pending.command_id:
                raise ValueError("Invalid history request trace")
            pending.operation_id = str(trace["operation_id"])
            signal = self.undo_requested if action == "undo" else self.redo_requested
            signal.emit(payload)
        except Exception as exc:
            logger.error("Could not submit %s: %s", action, type(exc).__name__)
            if self._release_history_action(pending):
                self._show_error(f"Could not request {action}.")

    def _can_dispatch_history_action(self, pending: _PendingHistoryAction) -> bool:
        stack = self.undo_stack if pending.action == "undo" else self.redo_stack
        return (
            self._pending_history_action is pending
            and pending.epoch == self._history_epoch
            and pending.world_id == self._current_world_id()
            and bool(stack)
            and stack[-1] is pending.command
            and not self.mutations_suspended
            and not self._pending_commands
        )

    def _release_history_action(self, pending: _PendingHistoryAction) -> bool:
        if self._pending_history_action is not pending:
            return False
        self._pending_history_action = None
        return True

    def can_undo(self) -> bool:
        """Check if undo operation is available.

        Returns:
            bool: True if there are commands in the undo stack.

        """
        return len(self.undo_stack) > 0

    def can_redo(self) -> bool:
        """Check if redo operation is available.

        Returns:
            bool: True if there are commands in the redo stack.

        """
        return len(self.redo_stack) > 0

    def clear_history(self) -> None:
        """Clear all undo/redo history.

        Clears both in-memory stacks and persistent history in the database.
        Should be called when switching worlds to avoid cross-world undo.
        """
        logger.debug("Clearing undo/redo history")
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._pending_commands.clear()
        self._pending_history_action = None
        self._history_epoch += 1
        self.clear_persistent_history_requested.emit()
        self._emit_history_changed()

    def _accept_result_trace(self, result: "CommandResult") -> bool:
        """Reject results from an earlier history or world context."""
        trace = result.data.get("operation_trace")
        if not isinstance(trace, dict):
            return True
        if trace.get("epoch") != self._history_epoch:
            trace_event(trace, "discarded", reason="history_reset")
            return False
        if trace.get("world_id") != safe_id(self._current_world_id()):
            trace_event(trace, "discarded", reason="world_changed")
            self._pending_commands.pop(str(trace.get("command_id", "")), None)
            return False
        trace_event(
            trace, "received", outcome="succeeded" if result.success else "failed"
        )
        return True

    @Slot(object)
    def on_command_result(self, result: "CommandResult") -> None:
        """Handle command execution result from worker thread.

        This slot runs on the **main thread** (connected via
        ``QueuedConnection``).  It updates the in-memory undo/redo
        stacks, builds lightweight snapshots, emits
        ``history_changed(undo_snapshots, redo_snapshots)``. Persistent
        history is owned and updated by the database worker.

        Args:
            result: CommandResult object containing execution status.

        """
        is_undo_redo = result.command_name.startswith(("Undo_", "Redo_"))
        accept_result = (
            self._finish_history_action if is_undo_redo else self._accept_result_trace
        )
        if not accept_result(result):
            return

        from src.core.command import is_graph_connection_result

        graph_result = is_graph_connection_result(result)
        command_id = str(result.data.get("command_id", ""))
        tracked_command = (
            self._pending_commands.pop(command_id, None)
            if command_id and not is_undo_redo
            else None
        )

        if result.success:
            logger.debug("Command result succeeded: %s", result.command_name)

            # Add command to undo stack if it was successful
            # The command object should be in result.data
            command = self._restore_command(
                result.data.get("command_state"),
                tracked_command,
            )
            if command is None:
                legacy_command = result.data.get("command")
                if legacy_command is not None:
                    command = cast("BaseCommand", legacy_command)
            if (
                not is_undo_redo
                and command is not None
                and getattr(command, "is_undoable", True)
            ):
                self.undo_stack.append(command)
                self.redo_stack.clear()  # Clear redo stack on new action

                # Limit stack size to prevent memory bloat
                if len(self.undo_stack) > self.max_stack_size:
                    removed = self.undo_stack.pop(0)
                    logger.debug(
                        f"Removed oldest command from stack: "
                        f"{removed.__class__.__name__}"
                    )

                # Emit snapshots for UI (fast, no I/O)
                self._emit_history_changed()
                self.log_stack_state()

            if graph_result:
                self.graph_command_finished.emit(result)
            else:
                present_deletion_feedback(result, self.window)

        else:
            if graph_result:
                self.graph_command_finished.emit(result)
                if not is_undo_redo:
                    return
            if not is_undo_redo and "temporal_dependencies" in result.data:
                from PySide6.QtWidgets import QWidget

                from src.app.coordinators.temporal_deletion import (
                    confirm_temporal_deletion,
                )

                retry = confirm_temporal_deletion(
                    result.data,
                    self.window if isinstance(self.window, QWidget) else None,
                )
                if retry is not None:
                    self.execute_command(retry)
                return
            if not is_undo_redo and "linked_borders_review" in result.data:
                from PySide6.QtWidgets import QWidget

                from src.app.coordinators.temporal_deletion import (
                    confirm_linked_borders_deletion,
                )

                delete = confirm_linked_borders_deletion(
                    result.data,
                    self.window if isinstance(self.window, QWidget) else None,
                    getattr(self.window, "calendar_converter", None),
                )
                if delete is not None:
                    self.execute_command(delete)
                return
            logger.debug("Command result failed: %s", result.command_name)
            self._show_error(result.message)

    @Slot(object)
    def on_graph_preflight_failure(self, result: "CommandResult") -> None:
        """Return a timing preparation failure to its still-open graph draft."""
        from src.core.command import is_graph_connection_result

        if is_graph_connection_result(result):
            self.graph_command_finished.emit(result)

    def _finish_history_action(self, result: "CommandResult") -> bool:
        """Consume the matching attempt and allow feedback for the current context."""
        pending = self._pending_history_action
        trace = trace_from_request({"trace": result.data.get("operation_trace")})
        if (
            pending is None
            or trace is None
            or not pending.matches(trace, result.command_name)
        ):
            if trace is not None:
                trace_event(trace, "discarded", reason="history_attempt_mismatch")
            return False

        self._pending_history_action = None
        if pending.world_id != self._current_world_id():
            trace_event(trace, "discarded", reason="world_changed")
            return False
        if not self._accept_result_trace(result):
            return False
        if result.success:
            self._apply_history_transition(pending, result)
        return True

    def _apply_history_transition(
        self, pending: _PendingHistoryAction, result: "CommandResult"
    ) -> None:
        pending_command = pending.command
        source, destination = (
            (self.undo_stack, self.redo_stack)
            if pending.action == "undo"
            else (self.redo_stack, self.undo_stack)
        )
        if not source or source[-1] is not pending_command:
            return
        canonical = (
            self._restore_command(result.data.get("command_state"), pending_command)
            or pending_command
        )
        source.pop()
        destination.append(canonical)
        self._emit_history_changed()
        self.log_stack_state()

    def log_stack_state(self) -> None:
        """Log a compact summary of the undo/redo stacks."""
        next_undo = self.undo_stack[-1].get_description() if self.undo_stack else "none"
        next_redo = self.redo_stack[-1].get_description() if self.redo_stack else "none"
        logger.debug(
            "Command stacks: undo=%d (next=%s), redo=%d (next=%s)",
            len(self.undo_stack),
            next_undo,
            len(self.redo_stack),
            next_redo,
        )

    def _show_error(self, message: str) -> None:
        """Display error message to user.

        Args:
            message: Error message to display.

        """
        from PySide6.QtWidgets import QMessageBox, QWidget

        QMessageBox.critical(
            cast(QWidget, self.window), "Command Error", f"Operation failed:\n{message}"
        )
