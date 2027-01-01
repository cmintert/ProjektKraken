"""Coordinate calendar configuration and current lore time."""

import logging
import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Q_ARG, Signal, Slot
from PySide6.QtWidgets import QDialog, QMessageBox

from src.app.coordinators.base_coordinator import BaseCoordinator
from src.app.qt_invocation import invoke_queued
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.event_timing.presentation import event_navigation_context
from src.core.events import Event

if TYPE_CHECKING:
    from src.app.main_window import MainWindow

logger = logging.getLogger(__name__)

# Far below one second; absorbs only scene-coordinate rounding.
PLAYHEAD_TOLERANCE_DAYS = 1e-6


class TimeCoordinator(BaseCoordinator):
    """Coordinator for Time and Playhead management.

    Handles:
    - Playhead state and time synchronization.
    - Time labels updates.
    - Return to Present logic.
    - Resolving temporal entity states.
    """

    viewing_time_changed = Signal(float)

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize lore-time and playhead coordination."""
        super().__init__(main_window)
        self._current_playhead_time: Optional[float] = None
        self._follow_after_save: float | None = None
        self._pending_go_to_date: float | None = None
        self._resolve_request_id = 0
        self._viewed_event: tuple[str, float] | None = None
        self._pending_viewed_event: tuple[str, float] | None = None
        self.playhead_guard: Callable[[float], bool] | None = None

    def _accepts_navigation(self, time: float) -> bool:
        """Allow disclosure only after the existing dirty-draft guard accepts."""
        return self._current_playhead_time == time and self._follow_after_save != time

    def _bind_navigation_guard(self) -> None:
        """Bind after UI construction; coordinators are created before widgets."""
        setter = getattr(self.main_window.timeline, "set_navigation_acceptor", None)
        if callable(setter):
            setter(self._accepts_navigation)

    @property
    def current_playhead_time(self) -> Optional[float]:
        """Return the latest timeline playhead value, when available."""
        return self._current_playhead_time

    @Slot(float)
    def on_current_time_changed(self, time: float) -> None:
        """Handler for when current time is changed in the timeline. Saves the new value
        to the database.

        Args:
            time (float): The new current time in lore_date units.

        """
        invoke_queued(
            self.main_window.worker,
            "save_current_time",
            Q_ARG(float, time),
        )
        logger.debug(f"Current time changed to: {time}")

        # Update entity editor's timeline display with NOW marker
        if hasattr(self.main_window, "entity_editor"):
            self.main_window.entity_editor.timeline_display.set_current_time(time)

        self.update_world_time_label(time)

    @Slot(float)
    def update_playhead_time_label(self, time_val: float) -> None:
        """Updates the red playhead time label."""
        text = self._format_time_string(time_val)
        label = getattr(self.main_window, "lbl_playhead_time", None)
        if label is not None:
            label.setText(f"Playhead: {text}")

    @Slot(float)
    def update_world_time_label(self, time_val: float) -> None:
        """Updates the blue world time label."""
        text = self._format_time_string(time_val)
        label = getattr(self.main_window, "lbl_world_time", None)
        if label is not None:
            label.setText(f"World: {text}")

    @Slot()
    def on_return_to_present(self) -> None:
        """Move the playhead to world current time without changing edit ownership."""
        current_time = self.main_window.timeline.get_current_time()
        old_time = self._current_playhead_time
        self.main_window.timeline.set_playhead_time(current_time)
        if old_time == current_time:
            self.on_playhead_changed(current_time)

    @Slot()
    def open_go_to_date(self) -> None:
        """Collect an exact calendar date and navigate through normal fanout."""
        converter = self.main_window.calendar_converter
        if converter is None:
            return
        from src.gui.dialogs.go_to_date_dialog import GoToDateDialog

        dialog = GoToDateDialog(
            converter,
            self.main_window.timeline.get_playhead_time(),
            self.main_window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.target_time is not None:
                self.go_to_date(dialog.target_time)

    @Slot(str)
    def show_world_at_event(self, event_id: str) -> None:
        """Inspect the open event's saved date through guarded time navigation."""
        if self.main_window.event_editor.current_event_id != event_id:
            return
        self._navigate_to_saved_event(event_id)

    def bind_date_navigation(self) -> None:
        """Connect the timeline menu after widgets and selection owners exist."""
        timeline = self.main_window.timeline
        timeline.date_navigation_menu_requested.connect(
            self.refresh_selected_event_navigation
        )
        timeline.selected_event_date_requested.connect(self.go_to_selected_event)
        self.main_window.navigation_coordinator.navigation_result.connect(
            self._on_navigation_result
        )
        self.main_window.data_coordinator.lore_mutation_applied.connect(
            self._on_navigation_result
        )
        self.main_window.data_coordinator.events_cache_changed.connect(
            self.refresh_selected_event_navigation
        )
        self.main_window.data_coordinator.events_cache_changed.connect(
            self._drop_moved_viewed_event
        )
        self.refresh_selected_event_navigation()

    @Slot(str, str, str)
    def _on_navigation_result(
        self, _item_type: str, _item_id: str, _result: str
    ) -> None:
        """Refresh from accepted selection, never from pending requests."""
        self.refresh_selected_event_navigation()

    def _saved_event(self, event_id: str | None) -> Event | None:
        """Resolve only worker-confirmed cached events."""
        return next(
            (
                e
                for e in self.main_window.data_coordinator.cached_events
                if e.id == event_id
            ),
            None,
        )

    @Slot()
    def refresh_selected_event_navigation(self) -> None:
        """Publish the accepted global event and its saved temporal meaning."""
        navigation = self.main_window.navigation_coordinator
        event = (
            self._saved_event(navigation.selected_id)
            if navigation.selected_type == "event"
            else None
        )
        caption = "Select an event to use its saved date"
        if event is not None:
            context = event_navigation_context(
                event, self.main_window.calendar_converter
            )
            qualifier = "Representative date" if context["uncertain"] else "Saved date"
            caption = f"{event.name} — {qualifier}: {context['caption']}"
        self.main_window.timeline.set_selected_event_navigation(
            event.id if event is not None else None, caption
        )

    @Slot(str)
    def go_to_selected_event(self, event_id: str) -> None:
        """Reject stale menu targets without depending on inspector hydration."""
        navigation = self.main_window.navigation_coordinator
        if navigation.selected_type != "event" or navigation.selected_id != event_id:
            return
        self._navigate_to_saved_event(event_id)

    def _navigate_to_saved_event(self, event_id: str) -> None:
        """Share saved-date navigation across inspector and toolbar routes."""
        event = self._saved_event(event_id)
        if event is not None and event.lore_date is not None:
            self._pending_viewed_event = (event.id, event.lore_date)
            self.go_to_date(
                event.lore_date,
                event_navigation_context(event, self.main_window.calendar_converter),
            )
            if self._follow_after_save != event.lore_date:
                self._pending_viewed_event = None

    def _settle_viewed_event(self, time: float) -> None:
        """Adopt the requested Event once its date is accepted, or leave the old."""
        pending, self._pending_viewed_event = self._pending_viewed_event, None
        if pending is not None and pending[1] == time:
            self._viewed_event = pending
        elif self._viewed_event is not None and self._viewed_event[1] != time:
            self._viewed_event = None

    @Slot()
    def _drop_moved_viewed_event(self) -> None:
        """Stop viewing at an Event that was deleted or no longer has this date."""
        if self._viewed_event is None:
            return
        event = self._saved_event(self._viewed_event[0])
        if event is None or event.lore_date != self._viewed_event[1]:
            self._viewed_event = None
            self.resolve_selected_entity()

    def go_to_date(
        self, target: float, navigation_context: dict[str, Any] | None = None
    ) -> None:
        """Move the playhead and center after its dirty-draft guard accepts."""
        self._bind_navigation_guard()
        self._pending_go_to_date = target
        if navigation_context is None:
            self.main_window.timeline.set_playhead_time(target)
        else:
            self.main_window.timeline.queue_navigation_context(navigation_context)
            self.main_window.timeline.set_playhead_time(target)
        self._center_accepted_go_to_date()

    def _center_accepted_go_to_date(self) -> None:
        target = self._pending_go_to_date
        if target is None:
            return
        if self._follow_after_save == target:
            return
        if self._current_playhead_time == target:
            self.main_window.timeline.center_on_date(target)
            self._pending_go_to_date = None
        else:
            self._pending_go_to_date = None

    def resolve_selected_entity(
        self, *, after_save: bool = False, refresh_evidence: bool = False
    ) -> None:
        """Resolve the selected entity at the actual playhead, including today."""
        editor = self.main_window.entity_editor
        entity_id = editor.current_entity_id
        if entity_id is None or (
            editor.has_unsaved_changes() and not (after_save or refresh_evidence)
        ):
            return
        time = float(self.main_window.timeline.get_playhead_time())
        viewed_id = ""
        if self._viewed_event is not None and math.isclose(
            time, self._viewed_event[1], rel_tol=0.0, abs_tol=PLAYHEAD_TOLERANCE_DAYS
        ):
            # The playhead is stored in scene pixels, so zoom can round its date.
            viewed_id, time = self._viewed_event
        self._current_playhead_time = time
        self._resolve_request_id += 1
        invoke_queued(
            self.main_window.worker,
            "resolve_entity_state",
            Q_ARG(str, entity_id),
            Q_ARG(float, time),
            Q_ARG(int, self._resolve_request_id),
            Q_ARG(str, viewed_id),
        )
        navigation = getattr(self.main_window, "navigation_coordinator", None)
        trace = getattr(navigation, "click_trace", None)
        if trace is not None:
            trace.temporal_state_requested(entity_id)

    @Slot()
    def refresh_selected_living_evidence(self) -> None:
        """Refresh historical evidence after relation changes without rebasing prose."""
        if self.main_window.navigation_coordinator.selected_type == "entity":
            self.resolve_selected_entity(refresh_evidence=True)

    def on_temporal_save_completed(self) -> None:
        """Follow a deferred scrub or refresh the saved state."""
        target = self._follow_after_save
        self._follow_after_save = None
        editor = self.main_window.entity_editor
        self._adopt_saved_event()
        if editor.has_unsaved_changes() and editor._temporal_time is not None:
            self._pending_viewed_event = None
            self.main_window.timeline.set_playhead_time(editor._temporal_time)
            self._current_playhead_time = editor._temporal_time
            self.resolve_selected_entity(after_save=True)
            self._center_accepted_go_to_date()
            return
        if target is not None:
            self._current_playhead_time = target
            self._settle_viewed_event(target)
        self.resolve_selected_entity(after_save=True)
        self._center_accepted_go_to_date()
        self.main_window.timeline.accept_navigation_context()
        if self._current_playhead_time is not None:
            self.viewing_time_changed.emit(self._current_playhead_time)

    def _adopt_saved_event(self) -> None:
        """Keep viewing at the Event that the accepted save was dated to."""
        editor = self.main_window.entity_editor
        event_id = (editor._temporal_state or {}).get("viewed_event_id")
        if isinstance(event_id, str) and editor._temporal_time is not None:
            self._viewed_event = (event_id, editor._temporal_time)

    def on_temporal_save_failed(self) -> None:
        """Restore a pending exact-date jump when its draft save fails."""
        self._pending_viewed_event = None
        if self._pending_go_to_date is None:
            return
        self._pending_go_to_date = None
        self._follow_after_save = None
        previous_time = self.main_window.entity_editor._temporal_time
        if previous_time is not None:
            self.main_window.timeline.set_playhead_time(previous_time)

    def _format_time_string(self, time_val: float) -> str:
        """Formats time using calendar converter if available."""
        # Access calendar_converter from main_window if it exists
        converter = getattr(self.main_window, "calendar_converter", None)
        if converter:
            return converter.format_datetime(time_val)
        return f"{time_val:.2f}"

    @Slot(float)
    def on_playhead_changed(self, time: float) -> None:
        """Refreshes entity inspector based on playhead time."""
        if self.playhead_guard is not None and not self.playhead_guard(time):
            return
        self._bind_navigation_guard()
        if self._pending_go_to_date is not None and time != self._pending_go_to_date:
            self._pending_go_to_date = None
        entity_editor = self.main_window.entity_editor
        old_time = entity_editor._temporal_time
        if (
            entity_editor.has_unsaved_changes()
            and old_time is not None
            and time != old_time
        ):
            prompt = QMessageBox(self.main_window)
            prompt.setWindowTitle("Unsaved entity state")
            prompt.setText(
                "This draft belongs to the previous playhead time. "
                "Save or discard it before following the new time."
            )
            save = prompt.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
            discard = prompt.addButton(
                "Discard", QMessageBox.ButtonRole.DestructiveRole
            )
            prompt.addButton(QMessageBox.StandardButton.Cancel)
            prompt.exec()
            if prompt.clickedButton() == save:
                entity_editor._on_save()
                if entity_editor._temporal_save_pending:
                    self._follow_after_save = time
                    entity_editor.temporal_snapshot_label.setText(
                        f"Saving draft from time {old_time}; following the playhead "
                        "after the save."
                    )
                    return
                self.main_window.timeline.set_playhead_time(old_time)
                return
            elif prompt.clickedButton() == discard:
                entity_editor.set_dirty(False)
            else:
                self.main_window.timeline.set_playhead_time(old_time)
                return
        self._current_playhead_time = time
        self._settle_viewed_event(time)
        self._refresh_relation_time_context()
        self.resolve_selected_entity()
        self.main_window.data_coordinator.on_graph_playhead_changed()
        self.viewing_time_changed.emit(time)

    def _refresh_relation_time_context(self) -> None:
        """Publish timeline context to relation authoring surfaces."""
        time = float(self.main_window.timeline.get_playhead_time())
        converter = getattr(self.main_window, "calendar_converter", None)
        for editor in (self.main_window.entity_editor, self.main_window.event_editor):
            editor.set_relation_time_context(time, converter)

    @Slot(str, dict)
    def on_entity_state_resolved(self, entity_id: str, state: dict) -> None:
        """Updates entity editor with resolved state."""
        if (
            state.get("lore_time") != self._current_playhead_time
            or state.get("resolve_request_id") != self._resolve_request_id
        ):
            return
        self.main_window.entity_editor.display_temporal_state(
            entity_id, state, state["lore_time"]
        )
        navigation = getattr(self.main_window, "navigation_coordinator", None)
        trace = getattr(navigation, "click_trace", None)
        if trace is not None:
            trace.temporal_state_applied(entity_id)

    # ------------------------------------------------------------------
    # Calendar Configuration
    # ------------------------------------------------------------------

    def request_calendar_config(self) -> None:
        """Requests loading of the active calendar config from the worker."""
        invoke_queued(
            self.main_window.worker,
            "load_calendar_config",
        )

    def request_current_time(self) -> None:
        """Requests loading of the current time from the worker."""
        invoke_queued(
            self.main_window.worker,
            "load_current_time",
        )

    @Slot(object)
    def on_calendar_config_loaded(self, config: CalendarConfig | None) -> None:
        """Handler for calendar config loaded from worker.

        Creates a CalendarConverter and distributes it to all widgets
        that need calendar formatting.

        Args:
            config: CalendarConfig or None.

        """
        try:
            if config is None:
                logger.warning(
                    "World calendar unavailable; no temporary calendar created"
                )
                self.main_window.ui_manager.show_calendar_dialog(None)
                return
            converter = CalendarConverter(config)

            self.main_window.event_editor.set_calendar_converter(converter)
            self.main_window.timeline.set_calendar_converter(converter)
            self.main_window.map_widget.set_calendar_converter(converter)
            self.main_window.unified_list.set_calendar_converter(converter)
            self.main_window.longform_editor.content.set_calendar_converter(converter)

            # Set calendar converter for timeline display in entity editor
            from src.gui.widgets.timeline_display_widget import (
                TimelineDisplayWidget,
            )

            TimelineDisplayWidget.set_calendar_converter(converter)

            # Check if UIManager has a pending calendar dialog
            ui_manager = getattr(self.main_window, "ui_manager")
            ui_manager.show_calendar_dialog(config)

            # Save converter for status bar formatting
            setattr(self.main_window, "calendar_converter", converter)
            self._refresh_relation_time_context()

            # Refresh status bar labels now that we have a converter
            if hasattr(self.main_window, "timeline") and hasattr(
                self.main_window, "time_coordinator"
            ):
                self.update_world_time_label(
                    self.main_window.timeline.get_current_time()
                )
                self.update_playhead_time_label(
                    self.main_window.timeline.get_playhead_time()
                )

        except Exception as e:
            logger.warning(f"Failed to initialize calendar converter: {e}")

    @Slot(float)
    def on_current_time_loaded(self, time: float) -> None:
        """Handler for current time loaded from worker.

        Args:
            time: The current time in lore_date units.

        """
        self.main_window.timeline.set_current_time(time)
        logger.debug(f"Current time loaded: {time}")
