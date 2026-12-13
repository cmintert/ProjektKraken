"""Tests for Event authoring-context request orchestration."""

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, Signal, Slot

from src.app.coordinators.authoring_context_coordinator import (
    AuthoringContextCoordinator,
)
from src.core.authoring_context import EntityAuthoringContext, EventAuthoringContext
from src.services.worker import DatabaseWorker


class _TemporalWidget:
    def __init__(self, date: float) -> None:
        self.date = date

    def get_start(self) -> float:
        return self.date


class _Editor:
    def authoring_timing(self) -> str:
        return "captured timing"

    def __init__(self) -> None:
        self.current_event_id = "event-id"
        self.temporal_widget = _TemporalWidget(10.0)
        self.set_authoring_context_loading = MagicMock()
        self.clear_authoring_context = MagicMock()
        self.set_authoring_context_unavailable = MagicMock()
        self.set_authoring_context = MagicMock()


class _Window(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.event_editor = _Editor()
        self.entity_editor = MagicMock()
        self.entity_editor.current_entity_id = "entity-id"
        self.time_coordinator = MagicMock()
        self.time_coordinator.current_playhead_time = 10.0
        self.worker = QObject()
        self.map_widget = MagicMock()
        self.map_widget.get_selected_map_id.return_value = "map-id"


class _CalendarEmitter(QObject):
    calendar_config_loaded = Signal(object)
    attachments_loaded = Signal(str, str, list)

    @Slot()
    def load(self):
        self.calendar_config_loaded.emit(None)
        self.attachments_loaded.emit("event", "event-id", [])
        self.attachments_loaded.emit("entity", "entity-id", [])


def test_date_refresh_is_debounced_and_captures_draft_inputs(qtbot) -> None:
    window = _Window()
    coordinator = AuthoringContextCoordinator(window)  # type: ignore[arg-type]

    with (
        patch(
            "src.app.coordinators.authoring_context_coordinator.invoke_queued"
        ) as invoke,
        patch(
            "src.app.coordinators.authoring_context_coordinator.Q_ARG",
            side_effect=lambda _type, value: value,
        ),
    ):
        coordinator.schedule_refresh()
        coordinator.schedule_refresh()
        window.event_editor.temporal_widget.date = 12.0
        coordinator.schedule_refresh()
        qtbot.wait(300)

    assert invoke.call_count == 1
    args = invoke.call_args.args
    assert args[0] is window.worker
    assert args[1] == "load_event_authoring_context"
    assert args[3] == "event-id"
    assert args[4] == 12.0
    assert args[5] == "map-id"
    assert args[6] == "captured timing"


def test_stale_result_cannot_replace_newer_context(qapp) -> None:
    window = _Window()
    coordinator = AuthoringContextCoordinator(window)  # type: ignore[arg-type]
    coordinator._active_request_id = "new-request"
    snapshot = EventAuthoringContext("event-id", 10.0).to_dict()

    coordinator.on_context_loaded("old-request", "event-id", 10.0, "map-id", snapshot)

    window.event_editor.set_authoring_context.assert_not_called()


def test_matching_serialized_snapshot_is_rendered(qapp) -> None:
    window = _Window()
    coordinator = AuthoringContextCoordinator(window)  # type: ignore[arg-type]
    coordinator._active_request_id = "request-id"
    snapshot = EventAuthoringContext("event-id", 10.0).to_dict()

    coordinator.on_context_loaded("request-id", "event-id", 10.0, "map-id", snapshot)

    rendered = window.event_editor.set_authoring_context.call_args.args[0]
    assert isinstance(rendered, EventAuthoringContext)
    assert rendered.event_id == "event-id"


@pytest.mark.real_qt_invoke
def test_database_worker_emits_only_serialized_snapshot(qtbot) -> None:
    worker = DatabaseWorker("C:/world/world.kraken")
    worker.db_service = MagicMock()
    context = EventAuthoringContext("event-id", 10.0)

    with patch(
        "src.services.authoring_context_builder.AuthoringContextBuilder"
    ) as builder_type:
        builder_type.return_value.build_event_context.return_value = context
        with qtbot.waitSignal(worker.authoring_context_loaded) as signal:
            window = _Window()
            window.worker = worker
            coordinator = AuthoringContextCoordinator(window)
            coordinator.refresh_now()

    assert (
        builder_type.return_value.build_event_context.call_args.kwargs["draft_timing"]
        == "captured timing"
    )
    assert signal.args[:4] == [
        coordinator._active_request_id,
        "event-id",
        10.0,
        "map-id",
    ]
    assert signal.args[4] == context.to_dict()
    assert isinstance(signal.args[4], dict)


def test_entity_refresh_is_debounced_and_serialized(qtbot) -> None:
    window = _Window()
    coordinator = AuthoringContextCoordinator(window)  # type: ignore[arg-type]

    with (
        patch(
            "src.app.coordinators.authoring_context_coordinator.invoke_queued"
        ) as invoke,
        patch(
            "src.app.coordinators.authoring_context_coordinator.Q_ARG",
            side_effect=lambda _type, value: value,
        ),
    ):
        coordinator.schedule_entity_refresh()
        coordinator.schedule_entity_refresh()
        qtbot.wait(300)

    assert invoke.call_count == 1
    assert invoke.call_args.args[1:] == (
        "load_entity_authoring_context",
        invoke.call_args.args[2],
        "entity-id",
        "at_playhead",
        10.0,
    )


def test_stale_entity_result_cannot_replace_newer_context(qapp) -> None:
    window = _Window()
    coordinator = AuthoringContextCoordinator(window)  # type: ignore[arg-type]
    coordinator._active_entity_request_id = "new-request"
    snapshot = EntityAuthoringContext("entity-id").to_dict()

    coordinator.on_entity_context_loaded("old-request", "entity-id", snapshot)

    window.entity_editor.set_authoring_context.assert_not_called()


def test_database_worker_emits_serialized_entity_snapshot(qtbot) -> None:
    worker = DatabaseWorker("C:/world/world.kraken")
    worker.db_service = MagicMock()
    context = EntityAuthoringContext("entity-id")

    with patch(
        "src.services.authoring_context_builder.AuthoringContextBuilder"
    ) as builder_type:
        builder_type.return_value.build_entity_context.return_value = context
        builder_type.return_value.description_changes_for_display.return_value = {
            "rows": [],
            "omitted": 0,
        }
        with qtbot.waitSignal(worker.entity_authoring_context_loaded) as signal:
            worker.load_entity_authoring_context("request-id", "entity-id")

    assert signal.args == [
        "request-id",
        "entity-id",
        context.to_dict() | {"human_description_changes": {"rows": [], "omitted": 0}},
    ]
    assert isinstance(signal.args[2], dict)


def test_entity_inputs_change_before_debounce_rejects_old_response(qapp):
    window = _Window()
    coordinator = AuthoringContextCoordinator(window)
    coordinator._active_entity_request_id = "old"
    coordinator._entity_inputs = coordinator._entity_query()
    window.time_coordinator.current_playhead_time = 135.0
    coordinator.schedule_entity_refresh()
    coordinator.on_entity_context_loaded(
        "old", "entity-id", EntityAuthoringContext("entity-id").to_dict()
    )
    window.entity_editor.set_authoring_context.assert_not_called()


def test_mode_selection_is_shared_and_world_change_resets_it(qapp):
    window = _Window()
    window.db_path = "one.kraken"
    coordinator = AuthoringContextCoordinator(window)
    coordinator.set_entity_mode("history_to_playhead")
    for selector in (
        window.entity_editor.authoring_context.mode_selector,
        window.entity_editor.llm_generator.entity_context_mode,
    ):
        selector.set_mode.assert_called_with("history_to_playhead")
    window.db_path = "two.kraken"
    query = coordinator._entity_query()
    assert query[:3] == ("two.kraken", "at_playhead", 10.0)
    assert coordinator._active_entity_request_id == ""


@pytest.mark.ci_fast
@pytest.mark.real_qt_invoke
def test_calendar_refresh_reaches_the_gui_thread(qtbot, qapp, monkeypatch):
    window = _Window()
    window.data_coordinator = MagicMock()
    worker = _CalendarEmitter()
    window.worker = worker
    coordinator = AuthoringContextCoordinator(window)
    monkeypatch.setattr(coordinator, "_bind_connection_browsing", lambda: None)
    deliveries = []
    monkeypatch.setattr(
        coordinator,
        "schedule_entity_refresh",
        lambda: deliveries.append(QThread.currentThread()),
    )
    coordinator.bind_session()
    worker.attachments_loaded.connect(
        coordinator.on_attachments_loaded, Qt.ConnectionType.QueuedConnection
    )
    thread = QThread()
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    try:
        assert QMetaObject.invokeMethod(
            worker, "load", Qt.ConnectionType.QueuedConnection
        )
        qtbot.waitUntil(lambda: len(deliveries) == 2)
        assert deliveries == [qapp.thread(), qapp.thread()]
    finally:
        thread.quit()
        assert thread.wait(3000)
