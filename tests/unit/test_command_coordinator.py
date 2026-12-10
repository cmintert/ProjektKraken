import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QObject

from src.app.command_coordinator import CommandCoordinator
from src.app.coordinators.transfer_coordinator import create_transfer_coordinator
from src.commands.base_command import BaseCommand, CommandResult
from src.core.operation_trace import safe_id
from src.services.db_service import DatabaseService

pytestmark = pytest.mark.ci_fast


class MockCommand(BaseCommand):
    """Mock command for testing."""

    def __init__(self, name="MockCommand"):
        super().__init__()
        self.name = name
        self.executed_count = 0
        self.undone_count = 0

    def execute(self, db_service: DatabaseService):
        self.executed_count += 1
        self._is_executed = True
        return CommandResult(
            success=True,
            message=f"{self.name} executed",
            command_name=self.name,
            data={"command": self},
        )

    def undo(self, db_service: DatabaseService):
        self.undone_count += 1
        self._is_executed = False

    def get_description(self):
        return f"Mock: {self.name}"

    def to_dict(self) -> dict:
        return {"name": self.name}

    @classmethod
    def from_dict(cls, data: dict) -> "MockCommand":
        return cls(name=data.get("name", "MockCommand"))


class MockMainWindow(QObject):
    def __init__(self):
        super().__init__()
        self.data_coordinator = MagicMock()
        # Backward-compatible alias
        self.load_data = self.data_coordinator.load_data


@pytest.fixture
def main_window():
    return MockMainWindow()


@pytest.fixture
def coordinator(main_window):
    return CommandCoordinator(main_window)


def history_result(payload, *, success=True):
    trace = payload["trace"]
    return CommandResult(
        success=success,
        message="Completed" if success else "No change",
        command_name=f"{trace['action'].title()}_{payload['type']}",
        data={"command_id": trace["command_id"], "operation_trace": trace.copy()},
    )


def test_initialization(coordinator, main_window):
    assert coordinator.window == main_window
    assert len(coordinator.undo_stack) == 0
    assert len(coordinator.redo_stack) == 0
    assert coordinator.max_stack_size == 100


def test_execute_command(coordinator):
    mock_command = MockCommand("Serialized")

    # Connect to the signal to verify emission
    signal_spy = MagicMock()
    coordinator.command_requested.connect(signal_spy)

    assert coordinator.begin_exclusive_mutation()
    assert coordinator.try_execute_command(mock_command) is False
    signal_spy.assert_not_called()
    coordinator.mutations_suspended = False
    assert coordinator.try_execute_command(mock_command) is True

    payload = signal_spy.call_args.args[0]
    assert payload["type"] == "MockCommand"
    assert payload["data"] == {"name": "Serialized"}
    assert payload["base"]["command_id"] == mock_command.command_id


def test_operation_trace_survives_request_and_discards_late_result(coordinator):
    command = MockCommand("Trace")
    coordinator.window.current_world = SimpleNamespace(id="world-one")
    request_spy = MagicMock()
    coordinator.command_requested.connect(request_spy)
    coordinator.execute_command(command)
    trace = request_spy.call_args.args[0]["trace"]
    assert trace["command_id"] == command.command_id
    assert trace["world_id"] == "world-one"
    assert trace["action"] == "save"
    assert trace["operation_id"]

    coordinator.clear_history()
    coordinator.on_command_result(
        CommandResult(
            success=True,
            command_name="MockCommand",
            data={"command_id": command.command_id, "operation_trace": trace},
        )
    )
    assert coordinator.undo_stack == []


def test_undo_redo_get_distinct_attempt_ids_with_stable_command_id(coordinator):
    command = MockCommand("History")
    coordinator.window.current_world = SimpleNamespace(id="world-one")
    coordinator.undo_stack.append(command)
    undo_spy = MagicMock()
    redo_spy = MagicMock()
    coordinator.undo_requested.connect(undo_spy)
    coordinator.redo_requested.connect(redo_spy)

    coordinator.undo()
    undo_trace = undo_spy.call_args.args[0]["trace"]
    coordinator.on_command_result(
        CommandResult(
            success=True,
            command_name="Undo_MockCommand",
            data={"command_id": command.command_id, "operation_trace": undo_trace},
        )
    )
    coordinator.redo()
    redo_trace = redo_spy.call_args.args[0]["trace"]

    assert undo_trace["action"] == "undo"
    assert redo_trace["action"] == "redo"
    assert undo_trace["command_id"] == redo_trace["command_id"]
    assert undo_trace["operation_id"] != redo_trace["operation_id"]
    assert undo_trace["world_id"] == redo_trace["world_id"] == "world-one"


def test_world_switch_discards_late_result_and_releases_pending_command(coordinator):
    command = MockCommand("Late")
    coordinator.window.current_world = SimpleNamespace(id="world-one")
    request_spy = MagicMock()
    coordinator.command_requested.connect(request_spy)
    coordinator.execute_command(command)
    trace = request_spy.call_args.args[0]["trace"]

    coordinator.window.current_world = SimpleNamespace(id="world-two")
    coordinator.on_command_result(
        CommandResult(
            success=True,
            command_name="MockCommand",
            data={"command_id": command.command_id, "operation_trace": trace},
        )
    )
    assert coordinator.undo_stack == []
    assert coordinator._pending_commands == {}


def test_trace_ids_exclude_authored_text_and_secret_like_values():
    assert safe_id("world-one") == "world-one"
    assert safe_id("full manuscript body with spaces") == ""
    assert safe_id("sk-synthetic-secret") == ""


def test_concurrent_command_results_keep_their_request_context(coordinator):
    coordinator.window.current_world = SimpleNamespace(id="world-one")
    requests = []
    coordinator.command_requested.connect(requests.append)
    first = MockCommand("First")
    second = MockCommand("Second")
    coordinator.execute_command(first)
    coordinator.execute_command(second)
    first_trace = requests[0]["trace"]
    second_trace = requests[1]["trace"]
    assert first_trace["operation_id"] != second_trace["operation_id"]

    for command, trace in ((second, second_trace), (first, first_trace)):
        coordinator.on_command_result(
            CommandResult(
                success=True,
                command_name="MockCommand",
                data={
                    "command_id": command.command_id,
                    "command": command,
                    "operation_trace": trace,
                },
            )
        )
    assert coordinator.undo_stack == [second, first]
    assert coordinator._pending_commands == {}


def test_on_command_result_success_adds_to_undo_stack(coordinator, main_window):
    """Test that successful command execution adds command to undo stack."""
    mock_command = MockCommand("TestCmd")
    mock_result = CommandResult(
        success=True,
        message="Success",
        command_name="TestCmd",
        data={"command": mock_command},
    )

    # Initially empty
    assert len(coordinator.undo_stack) == 0
    assert len(coordinator.redo_stack) == 0

    coordinator.on_command_result(mock_result)

    # Command should be in undo stack
    assert len(coordinator.undo_stack) == 1
    assert coordinator.undo_stack[0] == mock_command
    assert len(coordinator.redo_stack) == 0

    # Refresh ownership belongs to DataHandler.
    main_window.load_data.assert_not_called()


@pytest.mark.parametrize(
    "command_name",
    ["StrokeRasterCommand", "PaintRasterCommand"],
)
def test_raster_paint_result_does_not_reload_all_data(
    coordinator, main_window, command_name
):
    """Completing a paint stroke must not invalidate its active edit target."""
    mock_command = MockCommand(command_name)
    result = CommandResult(
        success=True,
        message="Stroke applied.",
        command_name=command_name,
        data={"command": mock_command},
    )

    coordinator.on_command_result(result)

    assert coordinator.undo_stack == [mock_command]
    main_window.data_coordinator.load_data.assert_not_called()


def test_on_command_result_clears_redo_stack(coordinator, main_window):
    """Test that new command execution clears redo stack."""
    cmd1 = MockCommand("Cmd1")
    cmd2 = MockCommand("Cmd2")

    # Add cmd1 to redo stack manually
    coordinator.redo_stack.append(cmd1)

    # Execute cmd2
    result = CommandResult(success=True, message="Success", data={"command": cmd2})
    coordinator.on_command_result(result)

    # Redo stack should be cleared
    assert len(coordinator.redo_stack) == 0
    assert len(coordinator.undo_stack) == 1


def test_stack_size_limit(coordinator, main_window):
    """Test that undo stack is limited to max_stack_size."""
    coordinator.max_stack_size = 3

    for i in range(5):
        cmd = MockCommand(f"Cmd{i}")
        result = CommandResult(success=True, message="Success", data={"command": cmd})
        coordinator.on_command_result(result)

    # Should only keep last 3
    assert len(coordinator.undo_stack) == 3
    assert coordinator.undo_stack[0].name == "Cmd2"
    assert coordinator.undo_stack[1].name == "Cmd3"
    assert coordinator.undo_stack[2].name == "Cmd4"


def test_stack_state_logging_is_one_compact_debug_record(coordinator, caplog):
    coordinator.undo_stack.extend([MockCommand("Older"), MockCommand("Undo")])
    coordinator.redo_stack.append(MockCommand("Redo"))

    with caplog.at_level(logging.DEBUG):
        coordinator.log_stack_state()

    records = [
        record
        for record in caplog.records
        if record.name == "src.app.command_coordinator"
    ]
    assert len(records) == 1
    assert records[0].getMessage() == (
        "Command stacks: undo=2 (next=Mock: Undo), redo=1 (next=Mock: Redo)"
    )


def test_undo_moves_to_redo_stack(coordinator):
    """Undo moves stacks only after the worker reports success."""
    cmd = MockCommand("TestUndo")
    coordinator.undo_stack.append(cmd)

    # Connect signal spy
    signal_spy = MagicMock()
    coordinator.undo_requested.connect(signal_spy)

    coordinator.undo()

    assert coordinator.undo_stack == [cmd]
    assert coordinator.redo_stack == []
    coordinator.on_command_result(history_result(signal_spy.call_args.args[0]))

    assert len(coordinator.undo_stack) == 0
    assert len(coordinator.redo_stack) == 1
    assert coordinator.redo_stack[0] == cmd

    # Should emit undo_requested signal
    payload = signal_spy.call_args.args[0]
    assert payload["type"] == "MockCommand"
    assert payload["base"]["command_id"] == cmd.command_id


def test_redo_moves_to_undo_stack(coordinator):
    """Redo moves stacks only after the worker reports success."""
    cmd = MockCommand("TestRedo")
    coordinator.redo_stack.append(cmd)

    # Connect signal spy
    signal_spy = MagicMock()
    coordinator.redo_requested.connect(signal_spy)

    coordinator.redo()

    assert coordinator.redo_stack == [cmd]
    assert coordinator.undo_stack == []
    coordinator.on_command_result(history_result(signal_spy.call_args.args[0]))

    assert len(coordinator.redo_stack) == 0
    assert len(coordinator.undo_stack) == 1
    assert coordinator.undo_stack[0] == cmd

    # Should emit redo_requested signal
    payload = signal_spy.call_args.args[0]
    assert payload["type"] == "MockCommand"
    assert payload["base"]["command_id"] == cmd.command_id


def test_can_undo(coordinator):
    """Test can_undo returns correct state."""
    assert not coordinator.can_undo()

    cmd = MockCommand()
    coordinator.undo_stack.append(cmd)

    assert coordinator.can_undo()


def test_can_redo(coordinator):
    """Test can_redo returns correct state."""
    assert not coordinator.can_redo()

    cmd = MockCommand()
    coordinator.redo_stack.append(cmd)

    assert coordinator.can_redo()


def test_clear_history(coordinator):
    """Test clear_history empties both stacks."""
    coordinator.undo_stack.extend([MockCommand("1"), MockCommand("2")])
    coordinator.redo_stack.extend([MockCommand("3")])

    # Connect signal spy
    signal_spy = MagicMock()
    coordinator.history_changed.connect(signal_spy)

    coordinator.clear_history()

    assert len(coordinator.undo_stack) == 0
    assert len(coordinator.redo_stack) == 0
    # Signal now carries (undo_snapshots, redo_snapshots)
    signal_spy.assert_called_once()
    args = signal_spy.call_args[0]
    assert args == ([], [])


def test_undo_on_empty_stack_does_nothing(coordinator):
    """Test that undo on empty stack doesn't crash."""
    assert not coordinator.can_undo()

    # Should not raise
    coordinator.undo()

    assert len(coordinator.undo_stack) == 0
    assert len(coordinator.redo_stack) == 0


def test_redo_on_empty_stack_does_nothing(coordinator):
    """Test that redo on empty stack doesn't crash."""
    assert not coordinator.can_redo()

    # Should not raise
    coordinator.redo()

    assert len(coordinator.undo_stack) == 0
    assert len(coordinator.redo_stack) == 0


def test_history_changed_signal_on_undo(coordinator):
    """History changes only after successful undo finalization."""
    cmd = MockCommand()
    coordinator.undo_stack.append(cmd)

    signal_spy = MagicMock()
    coordinator.history_changed.connect(signal_spy)

    requests = []
    coordinator.undo_requested.connect(requests.append)
    coordinator.undo()

    signal_spy.assert_not_called()
    coordinator.on_command_result(history_result(requests[0]))
    signal_spy.assert_called_once()
    # Signal emits (undo_snapshots, redo_snapshots)
    undo_snaps, redo_snaps = signal_spy.call_args[0]
    assert len(undo_snaps) == 0
    assert len(redo_snaps) == 1
    assert redo_snaps[0]["description"] == "Mock: MockCommand"


def test_history_changed_signal_on_redo(coordinator):
    """History changes only after successful redo finalization."""
    cmd = MockCommand()
    coordinator.redo_stack.append(cmd)

    signal_spy = MagicMock()
    coordinator.history_changed.connect(signal_spy)

    requests = []
    coordinator.redo_requested.connect(requests.append)
    coordinator.redo()

    signal_spy.assert_not_called()
    coordinator.on_command_result(history_result(requests[0]))
    signal_spy.assert_called_once()
    # Signal emits (undo_snapshots, redo_snapshots)
    undo_snaps, redo_snaps = signal_spy.call_args[0]
    assert len(undo_snaps) == 1
    assert len(redo_snaps) == 0
    assert undo_snaps[0]["description"] == "Mock: MockCommand"


@patch("PySide6.QtWidgets.QMessageBox")
def test_failed_undo_retains_stack(mock_message_box, coordinator):
    """A failed worker undo leaves the command in its original position."""
    command = MockCommand("Stable")
    coordinator.undo_stack.append(command)

    requests = []
    coordinator.undo_requested.connect(requests.append)
    coordinator.undo()
    coordinator.on_command_result(history_result(requests[0], success=False))

    assert coordinator.undo_stack == [command]
    assert coordinator.redo_stack == []
    mock_message_box.critical.assert_called_once()


@patch("PySide6.QtWidgets.QMessageBox")
def test_on_command_result_failure(mock_msg_box, coordinator, main_window):
    mock_result = CommandResult(False, "Failed", command_name="MockCommand")

    coordinator.on_command_result(mock_result)

    # Should show error message
    mock_msg_box.critical.assert_called_once()
    args = mock_msg_box.critical.call_args[0]
    assert args[0] == main_window
    assert "Command Error" in args[1]
    assert "Failed" in args[2]

    # Should NOT trigger load_data
    main_window.load_data.assert_not_called()


@pytest.mark.parametrize("action", ["undo", "redo"])
def test_serialization_failure_releases_reservation_and_allows_retry(
    coordinator, monkeypatch, action
):
    stack = getattr(coordinator, f"{action}_stack")
    command = MockCommand()
    stack.append(command)
    errors = []
    monkeypatch.setattr(coordinator, "_show_error", errors.append)
    requests = []
    getattr(coordinator, f"{action}_requested").connect(requests.append)

    def fail():
        raise ValueError("This state cannot be serialized")

    with monkeypatch.context() as injection:
        injection.setattr(command, "to_dict", fail)
        getattr(coordinator, action)()

    assert errors == [f"Could not request {action}."]
    assert requests == []
    assert stack == [command]
    assert not coordinator.history_operation_pending
    assert coordinator.begin_exclusive_mutation()
    coordinator.mutations_suspended = False
    getattr(coordinator, action)()
    coordinator.on_command_result(history_result(requests[0]))
    assert stack == []
    assert not coordinator.history_operation_pending


def test_preparation_and_dispatched_history_block_overlap_and_transfer(
    coordinator, monkeypatch
):
    coordinator.undo_stack.append(MockCommand("Undo"))
    coordinator.redo_stack.append(MockCommand("Redo"))
    undo_requests = []
    redo_requests = []
    coordinator.undo_requested.connect(undo_requests.append)
    coordinator.redo_requested.connect(redo_requests.append)

    editor = SimpleNamespace(has_unsaved_changes=lambda: False)
    window = MagicMock()
    window.command_coordinator = coordinator
    window.event_editor = window.entity_editor = editor
    factory = MagicMock()
    monkeypatch.setattr(
        "src.app.coordinators.transfer_coordinator.TransferCoordinator", factory
    )
    create_transfer_coordinator(window)
    saves_ready = factory.call_args.args[-1]
    checks = []

    def during_preparation(_command):
        checks.append((coordinator.history_operation_pending, saves_ready()))
        checks.append((coordinator.begin_exclusive_mutation(), bool(undo_requests)))
        coordinator.undo()
        coordinator.redo()

    coordinator.command_preparing.connect(during_preparation)
    assert saves_ready()
    coordinator.undo()
    coordinator.redo()
    assert checks == [(True, False), (False, False)]
    assert len(undo_requests) == 1
    assert redo_requests == []
    assert not saves_ready()
    assert not coordinator.begin_exclusive_mutation()
    coordinator.on_command_result(history_result(undo_requests[0]))
    assert saves_ready()
    assert coordinator.begin_exclusive_mutation()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("operation_id", "older-attempt"),
        ("command_id", "unrelated-command"),
        ("action", "redo"),
        ("epoch", 10),
        ("world_id", "another-world"),
        (None, None),
    ],
)
def test_unrelated_history_result_leaves_reservation_pending(coordinator, field, value):
    command = MockCommand()
    coordinator.undo_stack.append(command)
    requests = []
    coordinator.undo_requested.connect(requests.append)
    coordinator.undo()
    unrelated = history_result(requests[0])
    if field is None:
        del unrelated.data["operation_trace"]
    else:
        unrelated.data["operation_trace"][field] = value
    coordinator.on_command_result(unrelated)
    assert coordinator.history_operation_pending
    assert coordinator.undo_stack == [command]

    result = history_result(requests[0])
    coordinator.on_command_result(result)
    coordinator.on_command_result(result)
    assert not coordinator.history_operation_pending
    assert coordinator.undo_stack == []
    assert coordinator.redo_stack == [command]


def test_clear_history_during_preparation_cancels_dispatch(coordinator):
    command = MockCommand()
    coordinator.undo_stack.append(command)
    requests = []
    coordinator.undo_requested.connect(requests.append)
    coordinator.command_preparing.connect(lambda _: coordinator.clear_history())

    coordinator.undo()

    assert requests == []
    assert coordinator.undo_stack == coordinator.redo_stack == []
    assert not coordinator.history_operation_pending


@pytest.mark.parametrize("reset", ["clear", "world"])
def test_old_history_result_cannot_consume_new_reservation(coordinator, reset):
    command = MockCommand()
    coordinator.window.current_world = SimpleNamespace(id="world-one")
    coordinator.undo_stack.append(command)
    requests = []
    coordinator.undo_requested.connect(requests.append)
    coordinator.undo()
    old_result = history_result(requests[0])

    if reset == "clear":
        coordinator.clear_history()
    else:
        coordinator.window.current_world = SimpleNamespace(id="world-two")
        coordinator.load_history_payloads(
            {"world_id": "world-one", "undo": [], "redo": []}
        )
        assert coordinator.history_operation_pending
        coordinator.load_history_payloads(
            {"world_id": "world-two", "undo": [], "redo": []}
        )
    assert not coordinator.history_operation_pending

    coordinator.undo_stack.append(command)
    coordinator.undo()
    coordinator.on_command_result(old_result)
    assert coordinator.history_operation_pending
    assert coordinator.undo_stack == [command]
    coordinator.on_command_result(history_result(requests[1]))
    assert coordinator.redo_stack == [command]
    assert not coordinator.history_operation_pending


def test_matching_acknowledgement_after_world_switch_only_releases(coordinator):
    command = MockCommand()
    coordinator.window.current_world = SimpleNamespace(id="world-one")
    coordinator.undo_stack.append(command)
    requests = []
    coordinator.undo_requested.connect(requests.append)
    coordinator.undo()

    coordinator.window.current_world = SimpleNamespace(id="world-two")
    coordinator.on_command_result(history_result(requests[0]))

    assert not coordinator.history_operation_pending
    assert coordinator.undo_stack == [command]
    assert coordinator.redo_stack == []


def test_worker_result_resolves_command_by_serializable_id(coordinator):
    """The worker need not return a live command object across threads."""
    command = MockCommand("ById")
    coordinator.track_command(command)

    coordinator.on_command_result(
        CommandResult(
            success=True,
            message="Success",
            command_name="MockCommand",
            data={"command_id": command.command_id},
        )
    )

    assert coordinator.undo_stack == [command]
