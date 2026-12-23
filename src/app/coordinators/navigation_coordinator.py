"""Coordinate selection and navigation between world objects."""

import logging
from typing import TYPE_CHECKING, Any, Optional

import shiboken6
from PySide6.QtCore import QSettings, Signal, Slot
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from src.app.constants import (
    NAVIGATION_SELECTION_DELAY_MS,
    SETTINGS_LAST_ITEM_ID_KEY,
    SETTINGS_LAST_ITEM_TYPE_KEY,
    WINDOW_SETTINGS_APP,
    WINDOW_SETTINGS_KEY,
)
from src.app.coordinators.base_coordinator import BaseCoordinator
from src.commands.entity_commands import CreateEntityCommand
from src.commands.event_commands import CreateEventCommand

if TYPE_CHECKING:
    from src.app.coordinators.editor_click_trace import EditorClickTrace
    from src.app.main_window import MainWindow

logger = logging.getLogger(__name__)


class NavigationCoordinator(BaseCoordinator):
    """Coordinator for Navigation and Selection state.

    Handles:
    - Global selection synchronization (Editors, List, Graph, Timeline).
    - Navigation requests (via ID or Name).
    - State persistence (restoring last selection).
    - Missing target creation workflows.
    """

    navigation_result = Signal(str, str, str)
    peek_started = Signal()
    peek_closed = Signal()

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize navigation state for the main window."""
        super().__init__(main_window)
        self.click_trace: EditorClickTrace | None = None

        # State
        self._last_selected_id: Optional[str] = None
        self._last_selected_type: Optional[str] = None
        self._pending_navigation: tuple[str, str, str, str, int] | None = None
        self._pending_navigation_context: tuple[str | None, bool] = (None, True)
        self._request_context: tuple[str | None, bool] = (None, True)
        self._save_signal_connected = False
        self._peek_origin: QWidget | None = None
        self._peek_current_target: str | None = None
        self._peek_previous_right_panel: str | None = None
        self._peek_right_was_visible = False

        # Delayed Selection State
        self._pending_selection: Optional[tuple[str, str]] = None
        from PySide6.QtCore import QTimer

        self._selection_timer = QTimer()
        self._selection_timer.setSingleShot(True)
        self._selection_timer.setInterval(NAVIGATION_SELECTION_DELAY_MS)
        self._selection_timer.timeout.connect(self._perform_delayed_selection)

    def bind_peek_panel(self, panel: Any) -> None:
        """Wire reference lookup without changing global selection."""
        self.main_window.event_editor.peek_requested.connect(self.peek_target)
        self.main_window.entity_editor.peek_requested.connect(self.peek_target)
        panel.open_requested.connect(self._open_peek_target)
        panel.create_requested.connect(self._materialize_provisional)
        panel.close_requested.connect(self.close_peek)
        self.main_window.data_coordinator.lore_mutation_applied.connect(
            self._refresh_peek_after_lore_mutation
        )

    @Slot(str)
    def peek_target(self, target: str) -> None:
        """Show a read-only reference beside the current draft."""
        workspace = self.main_window.workspace
        panel = self.main_window.wiki_peek_panel
        if self._peek_current_target is None:
            self.peek_started.emit()
            self._peek_origin = QApplication.focusWidget()
            self._peek_previous_right_panel = workspace.active_panel("right")
            self._peek_right_was_visible = workspace.zone_visible("right")
        self._peek_current_target = target

        normalized = target[3:] if target.lower().startswith("id:") else target
        entities = self.main_window.data_coordinator.cached_entities
        events = self.main_window.data_coordinator.cached_events
        matches: list[tuple[str, Any]] = []
        for item_type, collection in (("entity", entities), ("event", events)):
            for item in collection:
                if item.id == normalized or (
                    item.name.casefold() == normalized.casefold()
                    and not target.lower().startswith("id:")
                ):
                    matches.append((item_type, item))

        if len(matches) == 1:
            item_type, item = matches[0]
            panel.show_object(item_type, item.id, item.name, item.description)
        elif matches:
            panel.show_ambiguous(
                target,
                [(kind, item.id, item.name) for kind, item in matches],
            )
        elif target.lower().startswith("id:"):
            panel.show_broken_id(normalized)
        else:
            panel.show_provisional(target)
        workspace.show_panel("wiki_peek")

    @Slot(str, str, str)
    def _refresh_peek_after_lore_mutation(
        self, _item_type: str, _item_id: str, _operation: str
    ) -> None:
        """Resolve a provisional or changed target after cache reconciliation."""
        target = self._peek_current_target
        if (
            target is not None
            and self.main_window.workspace.active_panel("right") == "wiki_peek"
        ):
            self.peek_target(target)

    @Slot()
    def close_peek(self) -> None:
        """Return to the prior side pane and source editor focus."""
        workspace = self.main_window.workspace
        if (
            self._peek_previous_right_panel
            and self._peek_previous_right_panel != "wiki_peek"
        ):
            workspace.show_panel(self._peek_previous_right_panel)
        if not self._peek_right_was_visible or not self._peek_previous_right_panel:
            workspace.hide_zone("right")
        origin = self._peek_origin
        self._peek_origin = None
        self._peek_current_target = None
        self._peek_previous_right_panel = None
        if origin is not None and shiboken6.isValid(origin):
            origin.setFocus()
        self.peek_closed.emit()

    @Slot(str, str)
    def _open_peek_target(self, item_type: str, item_id: str) -> None:
        """Escalate deliberately from read-only lookup to guarded editing."""
        self.navigate_writing_link(f"id:{item_id}")

    @Slot(str)
    def navigate_writing_link(self, target: str) -> None:
        """Delegate description links to session-only return navigation."""
        controller = getattr(self.main_window.app_coordinator, "wiki_links", None)
        if controller is not None:
            controller.open_link(target)
        else:
            self.navigate_to_entity(target)

    @Slot(str, str)
    def _materialize_provisional(self, item_type: str, name: str) -> None:
        """Create a referenced object as one undoable command in place."""
        command: CreateEntityCommand | CreateEventCommand
        if item_type == "entity":
            command = self.main_window.editor_coordinator._create_entity_command(
                {"name": name, "type": "Concept"}
            )
        else:
            command = self.main_window.editor_coordinator._create_event_command(
                {
                    "name": name,
                    "lore_date": float(self.main_window.timeline.get_playhead_time()),
                }
            )
        command.select_after_create = False
        self.main_window.command_requested.emit(command)

    @Slot(str, str)
    def set_global_selection(
        self,
        item_type: str,
        item_id: str,
        *,
        source_panel: str | None = None,
        reveal: bool = True,
    ) -> None:
        """Centralized method to handle global item selection.

        Synchronizes all UI components:
        - Editors
        - Unified List (Project Explorer)
        - Graph Focus
        - Timeline Selection
        - Last Selected State
        """
        # 1. Normalize type
        if item_type == "events":
            item_type = "event"
        elif item_type == "entities":
            item_type = "entity"

        trace = self.click_trace
        if trace is not None:
            trace.navigation_started(item_type, item_id)
        if not reveal and not self._can_inspect_in_place(source_panel, item_type):
            return
        self._request_context = (source_panel, reveal)

        # 2. Avoid redundant updates if already selected
        if item_id == self._last_selected_id and item_type == self._last_selected_type:
            if trace is not None:
                trace.no_change(item_type, item_id)
            self._selection_timer.stop()
            self._pending_selection = None
            self.main_window.unified_list.set_active_item(item_type, item_id)
            if source_panel is not None and reveal:
                self.main_window.workspace.show_panel(item_type)
            return

        if self._pending_navigation is not None:
            self._restore_selection()
            self.navigation_result.emit(item_type, item_id, "cancelled")
            return

        if not self._guard_navigation(item_type, item_id):
            self.navigation_result.emit(
                item_type,
                item_id,
                "deferred" if self._pending_navigation is not None else "cancelled",
            )
            return

        logger.debug(f"[NavigationCoordinator] Global selection: {item_type}/{item_id}")

        self._last_selected_id = item_id
        self._last_selected_type = item_type
        self._selection_timer.stop()
        self._pending_selection = None
        if trace is not None:
            trace.navigation_phase(item_type, item_id, "active_item_started")
        self.main_window.unified_list.set_active_item(item_type, item_id)
        self.navigation_result.emit(item_type, item_id, "selected")

        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        settings.setValue(SETTINGS_LAST_ITEM_ID_KEY, item_id)
        settings.setValue(SETTINGS_LAST_ITEM_TYPE_KEY, item_type)

        if item_type == "event":
            if reveal:
                self.main_window.workspace.show_panel("event")
            self._load_selected_details(item_type, item_id)
            self.main_window.timeline.focus_event(item_id)
        elif item_type == "entity":
            if reveal:
                self.main_window.workspace.show_panel("entity")
            self._load_selected_details(item_type, item_id)

    def _load_selected_details(self, kind: str, item_id: str) -> None:
        data = self.main_window.data_coordinator
        load = data.load_event_details if kind == "event" else data.load_entity_details
        trace = self.click_trace
        token = trace.claim(kind, item_id) if trace is not None else 0
        if token:
            load(item_id, click_token=token)
        else:
            load(item_id)

    def _can_inspect_in_place(self, source: str | None, target: str) -> bool:
        """Require a visible destination outside the source's current zone."""
        if source is None or target not in {"entity", "event"}:
            return False
        workspace = self.main_window.workspace
        target_zone = workspace.panel_zone(target)
        return bool(
            workspace.panel_zone(source) != target_zone
            and workspace.panel(source).isVisible()
            and workspace.active_panel(target_zone) == target
            and workspace.panel(target).isVisible()
        )

    def cancel_source_navigation(self, source_panel: str) -> None:
        """Cancel continuation intent without cancelling the underlying save."""
        self._selection_timer.stop()
        self._pending_selection = None
        if self._pending_navigation_context[0] == source_panel:
            self._pending_navigation = None
            self._pending_navigation_context = (None, True)

    def _guard_navigation(self, item_type: str, item_id: str) -> bool:
        """Protect every draft that a destination selection would abandon."""
        candidates: list[tuple[str, Any]] = []
        if self._last_selected_type in {"event", "entity"}:
            source = self._editor_for(self._last_selected_type)
            candidates.append((self._last_selected_type, source))
        if item_type in {"event", "entity"}:
            target = self._editor_for(item_type)
            current_id = (
                target.current_event_id
                if item_type == "event"
                else target.current_entity_id
            )
            if current_id != item_id and all(target is not e for _, e in candidates):
                candidates.append((item_type, target))
        for editor_type, editor in candidates:
            authoring = getattr(editor, "relation_authoring", None)
            if authoring is not None and not authoring.prepare_to_leave():
                self._restore_selection()
                return False
            if not editor.has_unsaved_changes():
                continue
            reply = QMessageBox.warning(
                self.main_window,
                "Unsaved Changes",
                f"You have unsaved changes in the {editor_type.title()} Editor.\n"
                "Do you want to save them before proceeding?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Cancel:
                self._restore_selection()
                return False
            if reply == QMessageBox.StandardButton.Discard:
                editor.set_dirty(False)
                if editor_type != item_type:
                    editor._on_discard()
                continue
            if reply != QMessageBox.StandardButton.Save:
                self._restore_selection()
                return False
            if not self._save_signal_connected:
                self.main_window.editor_coordinator.editor_save_finished.connect(
                    self._on_navigation_save_finished
                )
                self._save_signal_connected = True
            editor._on_save()
            revision = getattr(editor, "_pending_save_revision", None)
            current_id = (
                editor.current_event_id
                if editor_type == "event"
                else editor.current_entity_id
            )
            if revision is None or current_id is None:
                self._restore_selection()
                return False
            self._pending_navigation = (
                item_type,
                item_id,
                editor_type,
                current_id,
                revision,
            )
            self._pending_navigation_context = self._request_context
            self._restore_selection()
            return False
        return True

    def _editor_for(self, item_type: str) -> Any:
        """Return the editor that owns one authoring context."""
        return (
            self.main_window.event_editor
            if item_type == "event"
            else self.main_window.entity_editor
        )

    def _restore_selection(self) -> None:
        """Undo a visual selection made before navigation was approved."""
        if self._last_selected_type and self._last_selected_id:
            self.main_window.unified_list.select_item(
                self._last_selected_type, self._last_selected_id
            )
            if self._last_selected_type == "event":
                self.main_window.timeline.focus_event(self._last_selected_id)
            else:
                self.main_window.timeline.clear_event_selection()

    @Slot(str)
    def on_timeline_event_selected(self, event_id: str) -> None:
        """Route timeline clicks through guarded global selection."""
        self.set_global_selection("event", event_id)

    @Slot(str, str, int, bool)
    def _on_navigation_save_finished(
        self, item_type: str, item_id: str, revision: int, complete: bool
    ) -> None:
        """Continue only after the exact source draft was persisted."""
        pending = self._pending_navigation
        if pending is None or pending[2:] != (item_type, item_id, revision):
            return
        self._pending_navigation = None
        source_panel, reveal = self._pending_navigation_context
        self._pending_navigation_context = (None, True)
        if complete:
            self.set_global_selection(
                pending[0], pending[1], source_panel=source_panel, reveal=reveal
            )
        else:
            self._restore_selection()
            self.navigation_result.emit(pending[0], pending[1], "cancelled")

    @Slot(str)
    def navigate_to_entity(
        self, target: str, *, source_panel: str | None = None
    ) -> None:
        """Navigates to the entity or event with the given name or ID.

        Handles both ID-based links (UUIDs) and legacy name-based links.
        Uses cached entities and events for quick lookup.
        """
        logger.info(f"Navigating to target: {target}")

        # Strip "id:" prefix if present
        if target.lower().startswith("id:"):
            target = target[3:]

        # Check if target is a valid UUID format
        import re

        uuid_pattern = re.compile(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
            re.IGNORECASE,
        )
        is_uuid = uuid_pattern.match(target) is not None

        if is_uuid:
            # ID-based navigation - direct lookup
            if entity := next(
                (
                    e
                    for e in self.main_window.data_coordinator.cached_entities
                    if e.id == target
                ),
                None,
            ):
                self.set_global_selection(
                    "entity", entity.id, source_panel=source_panel
                )
                return

            if event := next(
                (
                    e
                    for e in self.main_window.data_coordinator.cached_events
                    if e.id == target
                ),
                None,
            ):
                self.set_global_selection("event", event.id, source_panel=source_panel)
                return

            self.peek_target(f"id:{target}")
        else:
            matches = [
                (kind, item)
                for kind, collection in (
                    ("entity", self.main_window.data_coordinator.cached_entities),
                    ("event", self.main_window.data_coordinator.cached_events),
                )
                for item in collection
                if item.name.casefold() == target.casefold()
            ]
            if len(matches) == 1:
                kind, item = matches[0]
                self.set_global_selection(kind, item.id, source_panel=source_panel)
            else:
                self.peek_target(target)

    @property
    def selected_id(self) -> Optional[str]:
        """Returns the currently selected item ID."""
        return self._last_selected_id

    @selected_id.setter
    def selected_id(self, value: Optional[str]) -> None:
        """Sets the selected item ID."""
        self._last_selected_id = value

    @property
    def selected_type(self) -> Optional[str]:
        """Returns the currently selected item type."""
        return self._last_selected_type

    @selected_type.setter
    def selected_type(self, value: Optional[str]) -> None:
        """Sets the selected item type."""
        self._last_selected_type = value

    @Slot(str, str)
    def on_item_selected(self, item_type: str, item_id: str) -> None:
        """Keep the existing coalesced route for non-pointer selection."""
        self._pending_selection = (item_type, item_id)
        self._selection_timer.start()

    @Slot(str, str)
    def on_explorer_item_selected(self, item_type: str, item_id: str) -> None:
        """Keep a pressed Explorer row local until the gesture completes."""
        if self.click_trace is not None:
            self.click_trace.selection_requested(item_type, item_id)
        if self.main_window.unified_list.list_widget.pointer_selection_pending:
            self._selection_timer.stop()
            self._pending_selection = (item_type, item_id)
        else:
            self.on_item_selected(item_type, item_id)

    @Slot(bool)
    def on_explorer_pointer_finished(self, accepted: bool) -> None:
        """Open a completed click or restore the accepted Explorer selection."""
        if accepted:
            self._perform_delayed_selection()
        elif self._pending_selection is not None:
            kind, item_id = self._pending_selection
            self._selection_timer.stop()
            self._pending_selection = None
            self._restore_selection()
            if self.click_trace is not None:
                self.click_trace.pointer_cancelled(kind, item_id)

    @Slot()
    def on_drag_started(self) -> None:
        """Handles drag start event to cancel pending selection."""
        # Stop timer to prevent new selection from taking effect
        if self._pending_selection is not None:
            self._selection_timer.stop()
            self._pending_selection = None
            logger.debug(
                "[NavigationCoordinator] Selection cancelled due to drag start"
            )

        # Revert list selection to the currently active global selection
        # This ensures the dragged item doesn't appear selected in the UI
        selected_id = self._last_selected_id
        selected_type = self._last_selected_type
        if selected_id and selected_type:
            # We must use a slight delay or QMetaObject.invokeMethod because
            # dragging might still be processing mouse events
            from PySide6.QtCore import QTimer

            QTimer.singleShot(
                0,
                lambda: self.main_window.unified_list.select_item(
                    selected_type, selected_id
                ),
            )
        else:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(
                0, self.main_window.unified_list.list_widget.clearSelection
            )

    def _perform_delayed_selection(self) -> None:
        """Executes the pending selection."""
        if self._pending_selection:
            item_type, item_id = self._pending_selection
            self._pending_selection = None
            self.set_global_selection(item_type, item_id)

    @Slot(bool)
    def restore_startup_selection(self, success: bool) -> None:
        """Hydrate a surviving selection without switching restored panels."""
        if not success or self.selected_id is not None:
            return
        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        kind = settings.value(SETTINGS_LAST_ITEM_TYPE_KEY)
        item_id = settings.value(SETTINGS_LAST_ITEM_ID_KEY)
        if kind not in ("event", "entity") or not item_id:
            return
        data = self.main_window.data_coordinator
        records = data.cached_events if kind == "event" else data.cached_entities
        if not any(record.id == item_id for record in records):
            return
        self._last_selected_type = kind
        self._last_selected_id = item_id
        self.main_window.unified_list.set_active_item(kind, item_id)
        self.navigation_result.emit(kind, item_id, "selected")
        self._load_selected_details(kind, item_id)
        if kind == "event":
            self.main_window.timeline.focus_event(item_id)

    def restore_last_selection(self) -> None:
        """Restores the last selected item from settings."""
        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        last_id = settings.value(SETTINGS_LAST_ITEM_ID_KEY)
        last_type = settings.value(SETTINGS_LAST_ITEM_TYPE_KEY)

        if last_id and last_type:
            logger.debug(f"Restoring last selection: {last_type}/{last_id}")
            self.set_global_selection(last_type, last_id)
