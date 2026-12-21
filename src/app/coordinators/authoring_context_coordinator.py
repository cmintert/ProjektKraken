"""Application orchestration for Event and Entity authoring context."""

from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

from PySide6.QtCore import Q_ARG, QEvent, QObject, Qt, QTimer, Signal, Slot

from src.app.qt_invocation import invoke_queued
from src.core.authoring_context import EntityAuthoringContext, EventAuthoringContext
from src.core.entity_context_mode import EntityContextMode

if TYPE_CHECKING:
    from src.app.main_window import MainWindow

logger = logging.getLogger(__name__)

_REFRESH_DEBOUNCE_MS = 250


class AuthoringContextCoordinator(QObject):
    """Request and validate Event context snapshots across thread boundaries."""

    entity_context_invalidated = Signal()
    entity_context_presented = Signal()
    click_context_started = Signal(str, str)
    click_context_finished = Signal(str, str)

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize request identity and debounce state."""
        super().__init__(parent=main_window)
        self.main_window = main_window
        self._active_request_id = ""
        self._active_entity_request_id = ""
        self._entity_refresh_deferred = False
        self.entity_mode = EntityContextMode.AT_PLAYHEAD
        self._entity_world = ""
        self._entity_inputs: tuple[str, str, float | None, str] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_REFRESH_DEBOUNCE_MS)
        self._timer.timeout.connect(self.refresh_now)
        self._entity_timer = QTimer(self)
        self._entity_timer.setSingleShot(True)
        self._entity_timer.setInterval(_REFRESH_DEBOUNCE_MS)
        self._entity_timer.timeout.connect(self.refresh_entity_now)

    def bind_session(self) -> None:
        """Bind after widget creation without extending shell signal registries."""
        window = self.main_window
        editor = window.entity_editor
        editor.authoring_context.installEventFilter(self)
        for selector in (
            editor.authoring_context.mode_selector,
            editor.llm_generator.entity_context_mode,
        ):
            selector.mode_changed.connect(self.set_entity_mode)
        window.time_coordinator.viewing_time_changed.connect(
            self.on_viewing_time_changed
        )
        window.data_coordinator.lore_mutation_applied.connect(
            self.schedule_entity_refresh
        )
        window.worker.calendar_config_loaded.connect(
            self.on_calendar_config_loaded, Qt.ConnectionType.QueuedConnection
        )
        window.map_widget.map_selected.connect(self.schedule_entity_refresh)
        self._bind_connection_browsing()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Resume a deferred Entity read when its World Context pane reappears."""
        if event.type() == QEvent.Type.Show and self._entity_refresh_deferred:
            self._entity_refresh_deferred = False
            self._entity_timer.start()
        return False

    @Slot(object)
    def on_calendar_config_loaded(self, _config: object) -> None:
        """Refresh UI-owned timers on this coordinator's GUI thread."""
        self.schedule_entity_refresh()

    @Slot(str, str, list)
    def on_attachments_loaded(
        self, owner_type: str, _owner_id: str, _items: list
    ) -> None:
        """Filter worker attachment snapshots on the GUI-affine receiver."""
        if owner_type == "entity":
            self.schedule_entity_refresh()

    def _bind_connection_browsing(self) -> None:
        from src.app.coordinators.entity_connection_browse_coordinator import (
            EntityConnectionBrowseCoordinator,
        )
        from src.services.entity_connection_browse_task import (
            EntityConnectionBrowseTask,
        )

        window = self.main_window
        worker = window.worker
        view = window.entity_editor.authoring_context
        view.enable_connection_browsing()

        def query() -> dict:
            world, mode, date, _map = self._entity_query()
            return {
                "world": world,
                "entity_id": window.entity_editor.current_entity_id or "",
                "mode": mode,
                "date": date,
            }

        self._connection_browse = EntityConnectionBrowseCoordinator(view, query, self)
        self._connection_task = EntityConnectionBrowseTask(lambda: worker.db_service)
        self._connection_task.moveToThread(window.worker_thread)
        queued = Qt.ConnectionType.QueuedConnection
        self._connection_browse.requested.connect(self._connection_task.run, queued)
        self._connection_task.finished.connect(self._connection_browse.accept, queued)
        window.worker_thread.finished.connect(self._connection_task.deleteLater)
        self.entity_context_invalidated.connect(
            self._connection_browse.wait_for_context
        )
        self.entity_context_presented.connect(self._connection_browse.restart)
        self._connection_browse.revision_changed.connect(self.schedule_entity_refresh)
        self._connection_browse.page_presented.connect(self._entity_page_presented)
        worker.command_finished.connect(self._connection_browse.invalidate, queued)
        worker.cleanup_finished.connect(self._connection_browse.stop, queued)

    @Slot(str)
    def _entity_page_presented(self, entity_id: str) -> None:
        self.click_context_finished.emit("entity", entity_id)

    @Slot(float)
    def on_viewing_time_changed(self, _date: float) -> None:
        """Refresh only after accepted navigation and its draft guards."""
        self.schedule_entity_refresh()

    @Slot(str)
    def set_entity_mode(self, mode: str) -> None:
        """Synchronize both read-only selectors without changing authored state."""
        self.entity_mode = EntityContextMode(mode)
        editor = self.main_window.entity_editor
        for selector in (
            editor.authoring_context.mode_selector,
            editor.llm_generator.entity_context_mode,
        ):
            selector.set_mode(mode)
        self.schedule_entity_refresh()

    def _entity_query(self) -> tuple[str, str, float | None, str]:
        window = self.main_window
        world = str(getattr(window, "db_path", ""))
        if self._entity_world and world != self._entity_world:
            self._entity_world = world
            self.entity_mode = EntityContextMode.AT_PLAYHEAD
            self._active_entity_request_id = ""
            self._entity_inputs = None
            self.set_entity_mode(self.entity_mode.value)
        self._entity_world = world
        date = None
        if self.entity_mode != EntityContextMode.ALL_HISTORY:
            time = getattr(window, "time_coordinator", None)
            date = getattr(time, "current_playhead_time", None)
        return world, self.entity_mode.value, date, self._active_map_id()

    @Slot()
    @Slot(str)
    def schedule_refresh(self, _unused: str = "") -> None:
        """Debounce a refresh after an Event, date, or map change."""
        editor = self.main_window.event_editor
        if not editor.current_event_id:
            self._timer.stop()
            self._active_request_id = ""
            editor.clear_authoring_context()
            return
        editor.set_authoring_context_loading()
        self.click_context_started.emit("event", editor.current_event_id)
        self._timer.start()

    @Slot()
    def refresh_now(self) -> None:
        """Capture current inputs and queue a database-worker lookup."""
        editor = self.main_window.event_editor
        event_id = editor.current_event_id or ""
        if not event_id:
            editor.clear_authoring_context()
            return
        context_date = float(editor.temporal_widget.get_start())
        map_id = self._active_map_id()
        request_id = str(uuid.uuid4())
        self._active_request_id = request_id
        invoke_queued(
            self.main_window.worker,
            "load_event_authoring_context",
            Q_ARG(str, request_id),
            Q_ARG(str, event_id),
            Q_ARG(float, context_date),
            Q_ARG(str, map_id),
            Q_ARG(str, editor.authoring_timing()),
        )

    @Slot()
    @Slot(str)
    def schedule_entity_refresh(self, _unused: str = "") -> None:
        """Debounce a fresh saved-facts projection and invalidate older results."""
        self._entity_refresh_deferred = False
        self._active_entity_request_id = ""
        self.entity_context_invalidated.emit()
        self._entity_inputs = None
        self._entity_query()
        generator = self.main_window.entity_editor.llm_generator
        generator.invalidate_context_preview()
        editor = self.main_window.entity_editor
        if not editor.current_entity_id:
            self._entity_timer.stop()
            self._active_entity_request_id = ""
            editor.clear_authoring_context()
            return
        editor.set_authoring_context_loading()
        self.click_context_started.emit("entity", editor.current_entity_id)
        self._entity_timer.start()

    @Slot()
    def refresh_entity_now(self) -> None:
        """Capture the current Entity and queue a database-worker lookup."""
        editor = self.main_window.entity_editor
        # A hidden projection can hold the shared worker through the next click.
        # Check after debounce so a panel switch also suppresses a pending read.
        if not editor.authoring_context.isVisible():
            self._entity_refresh_deferred = True
            return
        entity_id = editor.current_entity_id or ""
        if not entity_id:
            editor.clear_authoring_context()
            return
        self._entity_inputs = self._entity_query()
        _world, mode, date, _map_id = self._entity_inputs
        if mode != "all_history" and date is None:
            editor.set_authoring_context_unavailable()
            self.click_context_finished.emit("entity", entity_id)
            return
        request_id = str(uuid.uuid4())
        self._active_entity_request_id = request_id
        invoke_queued(
            self.main_window.worker,
            "load_entity_authoring_context",
            Q_ARG(str, request_id),
            Q_ARG(str, entity_id),
            Q_ARG(str, mode),
            Q_ARG(float, date if date is not None else 0.0),
        )

    @Slot(str, str, float, str, dict)
    def on_context_loaded(
        self,
        request_id: str,
        event_id: str,
        context_date: float,
        map_id: str,
        snapshot: dict,
    ) -> None:
        """Accept only the result matching the current editor inputs."""
        editor = self.main_window.event_editor
        if (
            request_id != self._active_request_id
            or event_id != (editor.current_event_id or "")
            or context_date != float(editor.temporal_widget.get_start())
            or map_id != self._active_map_id()
        ):
            logger.debug("Discarded stale Event authoring context %s", request_id)
            return
        if not snapshot:
            editor.set_authoring_context_unavailable()
            self.click_context_finished.emit("event", event_id)
            return
        try:
            context = EventAuthoringContext.from_dict(snapshot)
        except (KeyError, TypeError, ValueError):
            logger.error("Invalid Event authoring-context snapshot", exc_info=True)
            editor.set_authoring_context_unavailable()
            self.click_context_finished.emit("event", event_id)
            return
        editor.set_authoring_context(context)
        self.click_context_finished.emit("event", event_id)

    @Slot(str, str, dict)
    def on_entity_context_loaded(
        self, request_id: str, entity_id: str, snapshot: dict
    ) -> None:
        """Accept only the result matching the current Entity selection."""
        editor = self.main_window.entity_editor
        if (
            request_id != self._active_entity_request_id
            or entity_id != (editor.current_entity_id or "")
            or self._entity_inputs != self._entity_query()
        ):
            logger.debug("Discarded stale Entity authoring context %s", request_id)
            return
        if not snapshot:
            editor.set_authoring_context_unavailable()
            self.click_context_finished.emit("entity", entity_id)
            return
        try:
            context = EntityAuthoringContext.from_dict(snapshot)
        except (KeyError, TypeError, ValueError):
            logger.error("Invalid Entity authoring-context snapshot", exc_info=True)
            editor.set_authoring_context_unavailable()
            self.click_context_finished.emit("entity", entity_id)
            return
        if (context.mode, context.context_date) != (
            self.entity_mode.value,
            self._entity_query()[2],
        ):
            editor.set_authoring_context_unavailable()
            self.click_context_finished.emit("entity", entity_id)
            return
        editor.authoring_context.set_description_changes(
            snapshot.get("human_description_changes", {})
        )
        editor.set_authoring_context(context)
        self.entity_context_presented.emit()

    def _active_map_id(self) -> str:
        map_widget = getattr(self.main_window, "map_widget", None)
        if map_widget is None:
            return ""
        return str(map_widget.get_selected_map_id() or "")
