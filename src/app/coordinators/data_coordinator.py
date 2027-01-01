"""Data Coordinator Module.

Manages data loading from the worker thread and signal handler dispatch
to UI widgets. Extracted from MainWindow to reduce its responsibilities.

Handles:
- Loading events, entities, and details from the worker thread
- Dispatching data-ready signals to UI widgets (list, timeline, map, graph)
- Graph data loading and debounced refresh
- Completer data updates for editor auto-completion
- Summary generation result routing
- Filter result handling
"""

import logging
from typing import TYPE_CHECKING, Optional, cast
from uuid import uuid4

from PySide6.QtCore import Q_ARG, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QMessageBox

from src.app.constants import (
    SEMANTIC_COMPLETION_DEBOUNCE_MS,
    SEMANTIC_COMPLETION_ENABLE_EMBEDDING,
    SEMANTIC_COMPLETION_MIN_SCORE,
    SEMANTIC_COMPLETION_TOP_K,
)
from src.app.coordinators.base_coordinator import BaseCoordinator
from src.app.qt_invocation import invoke_queued
from src.core.authoring_scope import AuthoringScope
from src.core.command import (
    CommandResult,
    LoreMutationEffect,
    is_graph_connection_result,
    parse_lore_mutation_effects,
)
from src.core.entities import Entity
from src.core.events import Event
from src.core.summary_data import SummaryData

if TYPE_CHECKING:
    from src.app.coordinators.editor_click_trace import EditorClickTrace
    from src.app.main_window import MainWindow
    from src.services.worker import DatabaseWorker

logger = logging.getLogger(__name__)

_DetailRequest = tuple[str, bool] | tuple[str, bool, int]


class DataCoordinator(BaseCoordinator):
    """Coordinates data loading and signal dispatch between worker and UI.

    Manages cached data (events, entities) and routes data-ready signals
    from the DataHandler to the appropriate UI widgets.
    """

    before_command_refresh = Signal(object)
    lore_mutation_applied = Signal(str, str, str)
    events_cache_changed = Signal()
    editor_hydrated = Signal(str, str)
    editor_hydration_failed = Signal(str, str)
    graph_temporal_requested = Signal(object, object, object)
    scope_catalog_changed = Signal()
    scope_relations_ready = Signal(str, str, list)
    scope_items_changed = Signal()

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize the data coordinator.

        Args:
            main_window: The main window instance.

        """
        super().__init__(main_window)
        self._cached_events: list = []
        self._cached_entities: list = []
        self._cached_longform_sequence: list = []
        self._cached_tags: list[str] = []
        self._cached_entity_types: list[str] = []
        self._graph_reload_timer: Optional[QTimer] = None
        self._graph_revision = 0
        self._graph_request_revision: int | None = None
        self._graph_snapshot_revision: int | None = None
        self._graph_snapshot: tuple[list, list] | None = None
        self._graph_load_in_flight = False
        self._graph_dirty = True
        self._graph_worker: DatabaseWorker | None = None
        self._graph_session = str(uuid4())
        self._scoped_graph = False
        self._graph_scope = AuthoringScope()
        self._scope_revision = 0
        self._graph_request: dict[str, object] | None = None
        self._render_graph_when_hidden_once = False
        self._startup_datasets_pending = {"events", "entities"}
        self._startup_completion_emitted = False
        self._event_detail_id: str | None = None
        self._entity_detail_id: str | None = None
        self._event_relation_ids: set[str] = set()
        self._entity_relation_ids: set[str] = set()
        self._event_detail_requests: list[_DetailRequest] = []
        self._entity_detail_requests: list[_DetailRequest] = []

        # Semantic completion debounce
        self._pending_semantic_prefix: str = ""
        self._semantic_debounce = QTimer(self)
        self._semantic_debounce.setSingleShot(True)
        self._semantic_debounce.setInterval(SEMANTIC_COMPLETION_DEBOUNCE_MS)
        self._semantic_debounce.timeout.connect(self._fire_semantic_query)

    # ------------------------------------------------------------------
    # Cached Data Properties
    # ------------------------------------------------------------------

    @property
    def cached_events(self) -> list:
        """Returns the cached list of events."""
        return self._cached_events

    @property
    def cached_entities(self) -> list:
        """Returns the cached list of entities."""
        return self._cached_entities

    @property
    def cached_tags(self) -> list[str]:
        """Return worker-loaded tag names for synchronous UI dialogs."""
        return list(self._cached_tags)

    @property
    def cached_entity_types(self) -> list[str]:
        """Return worker-loaded entity types for graph configuration UI."""
        return list(self._cached_entity_types)

    @property
    def cached_longform_sequence(self) -> list:
        """Returns the cached longform sequence."""
        return self._cached_longform_sequence

    @cached_longform_sequence.setter
    def cached_longform_sequence(self, value: list) -> None:
        """Sets the cached longform sequence."""
        self._cached_longform_sequence = value

    # ------------------------------------------------------------------
    # Data Loading Methods (Worker Thread Communication)
    # ------------------------------------------------------------------

    def load_data(self) -> None:
        """Refreshes all data and active editors."""
        self.load_events()
        self.load_entities()

        # Reload active editors to ensure they reflect current state
        if (
            hasattr(self.main_window.event_editor, "_current_event_id")
            and self.main_window.event_editor._current_event_id
        ):
            self.load_event_details(self.main_window.event_editor._current_event_id)

        if (
            hasattr(self.main_window.entity_editor, "_current_entity_id")
            and self.main_window.entity_editor._current_entity_id
        ):
            self.load_entity_details(self.main_window.entity_editor._current_entity_id)

        # Suggestions remain an automatic editor dependency, but hidden Graph and
        # Longform work is requested only when those panels become active.
        self.load_completer_data()

    def load_events(self) -> None:
        """Requests loading of all events from the worker thread."""
        invoke_queued(
            self.main_window.worker,
            "load_events",
        )

    def load_entities(self) -> None:
        """Requests loading of all entities from the worker thread."""
        invoke_queued(
            self.main_window.worker,
            "load_entities",
        )

    def load_event_details(
        self, event_id: str, relations_only: bool = False, *, click_token: int = 0
    ) -> None:
        """Requests loading details for a specific event.

        Args:
            event_id: The ID of the event to load.

        """
        editor = self.main_window.event_editor
        self._event_detail_requests.append(
            (
                event_id,
                editor.current_event_id == event_id
                and (editor.save_pending or relations_only),
                click_token,
            )
        )
        invoke_queued(
            self.main_window.worker,
            "load_event_details",
            Q_ARG(str, event_id),
            *((Q_ARG(int, click_token),) if click_token else ()),
        )

    def load_entity_details(
        self, entity_id: str, relations_only: bool = False, *, click_token: int = 0
    ) -> None:
        """Requests loading details for a specific entity.

        Args:
            entity_id: The ID of the entity to load.

        """
        editor = self.main_window.entity_editor
        self._entity_detail_requests.append(
            (
                entity_id,
                editor.current_entity_id == entity_id
                and (editor.save_pending or relations_only),
                click_token,
            )
        )
        invoke_queued(
            self.main_window.worker,
            "load_entity_details",
            Q_ARG(str, entity_id),
            *((Q_ARG(int, click_token),) if click_token else ()),
        )

    def load_completer_data(self) -> None:
        """Requests loading of completer data from the worker thread."""
        invoke_queued(
            self.main_window.worker,
            "load_completer_data",
        )

    def load_graph_data(self, filter_config: Optional[dict] = None) -> None:
        """Request an explicit Graph refresh, optionally filtered.

        Args:
            filter_config: Optional dictionary with 'tags' and 'rel_types'.
                           If not provided, uses current widget config.

        """
        self._graph_revision += 1
        self._graph_dirty = True
        self._request_graph_data(filter_config)

    # ------------------------------------------------------------------
    # Signal Handlers (Data Ready)
    # ------------------------------------------------------------------

    @Slot(list)
    def on_events_ready(self, events: list) -> None:
        """Handle events ready signal from DataHandler.

        Args:
            events: List of Event objects.

        """
        self._cached_events = events
        self.scope_items_changed.emit()
        self.events_cache_changed.emit()
        self.main_window.event_editor.update_chronology_events(events)
        self._publish_dated_events()
        logger.info(f"on_events_ready received {len(events)} events")
        self.main_window.unified_list.set_data(
            self._cached_events, self._cached_entities
        )
        self.main_window.timeline.set_events(events)
        self.main_window.map_widget.set_cached_items(
            self._cached_entities, self._cached_events
        )
        self._reconcile_context_tags()

        self._mark_secondary_views_dirty()
        self._mark_startup_dataset_ready("events")

    @Slot(list)
    def on_entities_ready(self, entities: list) -> None:
        """Handle entities ready signal from DataHandler.

        Args:
            entities: List of Entity objects.

        """
        self._cached_entities = entities
        self.scope_items_changed.emit()
        self.main_window.unified_list.set_data(
            self._cached_events, self._cached_entities
        )
        self.main_window.map_widget.set_cached_items(
            self._cached_entities, self._cached_events
        )
        self._reconcile_context_tags()

        self._mark_secondary_views_dirty()
        self._mark_startup_dataset_ready("entities")

    @Slot(list)
    def on_lore_mutation_ready(self, raw_effects: list) -> None:
        """Apply validated worker-confirmed lore changes without full hydration."""
        effects = parse_lore_mutation_effects(raw_effects)
        if effects is None:
            logger.error("Ignoring invalid lore mutation payload from DataHandler")
            return

        for effect in effects:
            self._patch_lore_cache(effect)
        self._merge_committed_tags(effects)
        self.scope_items_changed.emit()
        if any(effect["object_type"] == "event" for effect in effects):
            self.main_window.event_editor.update_chronology_events(self._cached_events)
            self._publish_dated_events()
            self.events_cache_changed.emit()

        self.main_window.unified_list.apply_lore_effects(effects)
        event_effects = [
            effect for effect in effects if effect["object_type"] == "event"
        ]
        if event_effects:
            self.main_window.timeline.apply_event_effects(event_effects)
        self.main_window.map_widget.set_cached_items(
            self._cached_entities, self._cached_events
        )
        self._reconcile_context_tags()
        self._mark_secondary_views_dirty()

        for effect in effects:
            self.lore_mutation_applied.emit(
                effect["object_type"],
                effect["object_id"],
                effect["operation"],
            )

    def _publish_dated_events(self) -> None:
        """Offer the current saved Events when an Entity change is dated."""
        self.main_window.entity_editor.set_dated_events(
            [(event.id, event.name, event.lore_date) for event in self._cached_events]
        )

    def _patch_lore_cache(self, effect: LoreMutationEffect) -> None:
        """Patch one effect into coordinator caches using repository ordering."""
        object_id = effect["object_id"]
        if effect["object_type"] == "event":
            self._cached_events = [
                event for event in self._cached_events if event.id != object_id
            ]
            if effect["operation"] == "upsert":
                snapshot = effect["snapshot"]
                assert snapshot is not None
                self._cached_events.append(Event.from_dict(snapshot))
                self._cached_events.sort(key=lambda event: event.date_sort_key())
            return

        self._cached_entities = [
            entity for entity in self._cached_entities if entity.id != object_id
        ]
        if effect["operation"] == "upsert":
            snapshot = effect["snapshot"]
            assert snapshot is not None
            self._cached_entities.append(Entity.from_dict(snapshot))
            self._cached_entities.sort(key=lambda entity: entity.name)

    def _merge_committed_tags(self, effects: list[LoreMutationEffect]) -> None:
        tags = set(self._cached_tags)
        for effect in effects:
            snapshot = effect["snapshot"]
            if snapshot is not None:
                raw = (snapshot.get("attributes") or {}).get("_tags")
                if isinstance(raw, list):
                    tags.update(tag for tag in raw if isinstance(tag, str))
        additions = tags.difference(self._cached_tags)
        if additions:
            self._cached_tags.extend(sorted(additions, key=str.casefold))
            self.scope_catalog_changed.emit()
            self.load_completer_data()

    @Slot(str)
    def on_dataset_load_failed(self, dataset: str) -> None:
        """Finish initial loading once if a pending primary dataset fails."""
        if (
            self._startup_completion_emitted
            or dataset not in self._startup_datasets_pending
        ):
            return
        self._startup_completion_emitted = True
        self.main_window.startup_completed.emit(False)

    def _mark_startup_dataset_ready(self, dataset: str) -> None:
        """Dismiss startup only after the primary world data reaches the UI."""
        self._startup_datasets_pending.discard(dataset)
        if not self._startup_datasets_pending and not self._startup_completion_emitted:
            self._startup_completion_emitted = True
            self.main_window.startup_completed.emit(True)

    @Slot(list)
    def on_suggestions_update(self, items: list) -> None:
        """Handle suggestions update request from DataHandler.

        Args:
            items: List of (id, name, type) tuples for completion.

        """
        self.main_window.event_editor.update_suggestions(items=items)
        self.main_window.entity_editor.update_suggestions(items=items)

    @Slot(list)
    def on_suggestion_effects(self, effects: list) -> None:
        """Patch editor WikiLink suggestions after an incremental mutation."""
        self.main_window.event_editor.apply_suggestion_effects(effects)
        self.main_window.entity_editor.apply_suggestion_effects(effects)

    @Slot(object, list, list)
    def on_event_details_ready(
        self, event: object, relations: list, incoming: list
    ) -> None:
        """Handle event details ready signal from DataHandler.

        Args:
            event: The Event object.
            relations: List of outgoing relations.
            incoming: List of incoming relations.

        """
        self._event_detail_id = event.id if isinstance(event, Event) else None
        request = (
            self._event_detail_requests.pop(0) if self._event_detail_requests else None
        )
        trace, token = self._trace_detail(
            request, event, len(relations) + len(incoming)
        )
        preserve_document = request is not None and request[:2] == (
            self._event_detail_id,
            True,
        )
        navigation = getattr(self.main_window, "navigation_coordinator", None)
        if event is None and request is not None:
            self.editor_hydration_failed.emit("event", request[0])
            if navigation is not None and (
                navigation.selected_type,
                navigation.selected_id,
            ) != ("event", request[0]):
                return
        if (
            navigation is not None
            and navigation.selected_type == "event"
            and self._event_detail_id is not None
            and navigation.selected_id != self._event_detail_id
        ):
            return
        editor = self.main_window.event_editor
        if (
            editor.current_event_id == self._event_detail_id
            and (editor.has_unsaved_changes() or editor.save_pending)
            and not preserve_document
        ):
            return
        self._event_relation_ids = self._relation_endpoint_ids(relations, incoming)
        if isinstance(event, Event):
            self.scope_relations_ready.emit("event", event.id, [*relations, *incoming])
        if preserve_document and editor.current_event_id == self._event_detail_id:
            editor._load_event_relations(relations, incoming)
            return
        map_widget = getattr(self.main_window, "map_widget", None)
        maps_data = map_widget.maps_data if map_widget is not None else []
        editor.load_event(
            cast("Event | None", event), relations, incoming, maps_data=maps_data
        )
        if isinstance(event, Event) and editor.current_event_id == event.id:
            self.editor_hydrated.emit("event", event.id)
            if trace is not None:
                trace.hydrated(token)

    @Slot(object, list, list)
    def on_entity_details_ready(
        self, entity: object, relations: list, incoming: list
    ) -> None:
        """Handle entity details ready signal from DataHandler.

        Args:
            entity: The Entity object.
            relations: List of outgoing relations.
            incoming: List of incoming relations.

        """
        self._entity_detail_id = entity.id if isinstance(entity, Entity) else None
        request = (
            self._entity_detail_requests.pop(0)
            if self._entity_detail_requests
            else None
        )
        trace, token = self._trace_detail(
            request, entity, len(relations) + len(incoming)
        )
        preserve_document = request is not None and request[:2] == (
            self._entity_detail_id,
            True,
        )
        navigation = getattr(self.main_window, "navigation_coordinator", None)
        if entity is None and request is not None:
            self.editor_hydration_failed.emit("entity", request[0])
            if navigation is not None and (
                navigation.selected_type,
                navigation.selected_id,
            ) != ("entity", request[0]):
                return
        if (
            navigation is not None
            and navigation.selected_type == "entity"
            and self._entity_detail_id is not None
            and navigation.selected_id != self._entity_detail_id
        ):
            return
        self._entity_relation_ids = self._relation_endpoint_ids(relations, incoming)
        if isinstance(entity, Entity):
            self.scope_relations_ready.emit(
                "entity", entity.id, [*relations, *incoming]
            )
        map_widget = getattr(self.main_window, "map_widget", None)
        maps_data = map_widget.maps_data if map_widget is not None else []
        editor = self.main_window.entity_editor
        if (
            editor.current_entity_id == self._entity_detail_id
            and (editor.has_unsaved_changes() or editor.save_pending)
            and not preserve_document
        ):
            return
        if preserve_document and editor.current_entity_id == self._entity_detail_id:
            editor._load_entity_relations(relations, incoming)
            time_coordinator = getattr(self.main_window, "time_coordinator", None)
            if time_coordinator is not None:
                time_coordinator.resolve_selected_entity()
            return
        editor.load_entity(
            cast("Entity | None", entity), relations, incoming, maps_data=maps_data
        )
        time_coordinator = getattr(self.main_window, "time_coordinator", None)
        if entity is not None and time_coordinator is not None:
            time_coordinator.resolve_selected_entity()
        if isinstance(entity, Entity) and editor.current_entity_id == entity.id:
            self.editor_hydrated.emit("entity", entity.id)
            if trace is not None:
                trace.hydrated(token)

    def _trace_detail(
        self, request: _DetailRequest | None, item: object, relation_count: int
    ) -> "tuple[EditorClickTrace | None, int]":
        if request is None or not request[2:]:
            return None, 0
        token = next(iter(request[2:]), 0)
        if not token:
            return None, 0
        trace = self.main_window.navigation_coordinator.click_trace
        if trace is not None:
            trace.details_received(token, item, relation_count)
            trace.gallery_requested(token)
        return trace, token

    @Slot(list, list)
    def on_graph_data_ready(self, nodes: list, edges: list) -> None:
        """Updates the graph widget with loaded data.

        Args:
            nodes: List of node dictionaries.
            edges: List of edge dictionaries.

        """
        request_revision = self._graph_request_revision
        self._graph_load_in_flight = False
        self._graph_request_revision = None
        if request_revision is None:
            request_revision = self._graph_revision
        self._graph_snapshot = (nodes, edges)
        self._graph_snapshot_revision = request_revision
        if request_revision == self._graph_revision:
            self._graph_dirty = False
            force_hidden_render = self._render_graph_when_hidden_once
            self._render_graph_when_hidden_once = False
            self._render_cached_graph(allow_hidden=force_hidden_render)
            return
        self._schedule_graph_refresh()

    def bind_scoped_graph(self) -> None:
        """Route graph requests through the same revisioned worker pipeline."""
        self._scoped_graph = True

    @Slot(object)
    def forward_command_result(self, result: CommandResult) -> None:
        """Graph actions reach refresh handlers after command world validation."""
        if not is_graph_connection_result(result):
            # Resolve transient appearances before effects replace scene items.
            self.before_command_refresh.emit(result)
            self.main_window.data_handler.on_command_finished(result)

    def apply_graph_command(self, result: CommandResult) -> None:
        """Refresh after an accepted graph command in the current world."""
        self.main_window.data_handler.on_command_finished(result)
        if "lore_effects" not in result.data:
            self._graph_revision += 1
            self._graph_dirty = True
            self._schedule_graph_refresh()

    def on_graph_scope_changed(self, scope: AuthoringScope, revision: int) -> None:
        """Invalidate Graph data without changing its local filters."""
        self._graph_scope = scope
        self._scope_revision = revision
        self._graph_revision += 1
        self._graph_dirty = True
        self.main_window.graph_widget.set_authoring_scope(scope)
        self._schedule_graph_refresh()

    def _graph_request_identity(self) -> dict[str, object]:
        return {
            "world": str(getattr(self.main_window.current_world, "id", "")),
            "database": str(self.main_window.db_path),
            "session": self._graph_session,
            "scope_revision": self._scope_revision,
            "revision": self._graph_revision,
            "request_id": str(uuid4()),
        }

    @Slot(dict)
    def on_graph_snapshot_ready(self, snapshot: dict) -> None:
        """Accept only the matching worker reply and release its request."""
        request = snapshot.get("request")
        if request is None or request != self._graph_request:
            return
        self._graph_request = None
        if request["revision"] != self._graph_revision:
            self._graph_load_in_flight = False
            self._graph_request_revision = None
            self._schedule_graph_refresh()
            return
        if request["world"] != str(
            getattr(self.main_window.current_world, "id", "")
        ) or request["database"] != str(self.main_window.db_path):
            self._graph_load_in_flight = False
            self._graph_request_revision = None
            return
        if "error" in snapshot:
            self._graph_load_in_flight = False
            self._graph_request_revision = None
            self.main_window.status_bar.showMessage(snapshot["error"])
            return
        self.on_graph_metadata_ready(snapshot["tags"], snapshot["relation_types"])
        self.on_graph_lexicon_ready(snapshot["lexicon"], snapshot["resolved_lexicon"])
        self.on_graph_data_ready(snapshot["nodes"], snapshot["edges"])

    @Slot(list, list)
    def on_graph_metadata_ready(self, tags: list, rel_types: list) -> None:
        """Updates the graph widget with available metadata.

        Args:
            tags: List of available tags.
            rel_types: List of available relation types.

        """
        if self.main_window.graph_widget:
            self.main_window.graph_widget.set_available_tags(tags)
            self.main_window.graph_widget.set_available_relation_types(rel_types)

    @Slot(dict, dict)
    def on_graph_lexicon_ready(self, raw_lexicon: dict, resolved_lexicon: dict) -> None:
        """Updates the graph widget with the visual lexicon configuration.

        Also sets the available entity types and world assets directory
        for the lexicon editor dialog.

        Args:
            raw_lexicon: Raw lexicon config with file paths.
            resolved_lexicon: Resolved lexicon config with Base64 URIs.

        """
        if self.main_window.graph_widget:
            self.main_window.graph_widget.set_lexicon_config(
                raw_lexicon, resolved_lexicon
            )
            self.main_window.graph_widget.set_available_entity_types(
                self._cached_entity_types
            )

            # Set world assets dir from DB path
            try:
                from pathlib import Path

                db_path = self.main_window.db_path
                if db_path != ":memory:":
                    world = getattr(self.main_window, "current_world", None)
                    root = world.path if world is not None else Path(db_path).parent
                    assets_dir = str(root / "assets")
                    self.main_window.graph_widget.set_world_assets_dir(assets_dir)
            except Exception:
                logger.debug(
                    "Could not resolve world assets directory",
                    exc_info=True,
                )

    @Slot(list, list)
    def on_filter_results_ready(self, events: list, entities: list) -> None:
        """Handler for filter results.

        Updates the Unified List with filtered data.

        Args:
            events: Filtered list of events.
            entities: Filtered list of entities.

        """
        self.main_window.unified_list.set_data(
            self._cached_events, self._cached_entities
        )
        count = len(events) + len(entities)
        self.main_window.status_bar.showMessage(f"Filter applied. Found {count} items.")

    @Slot(str)
    def on_panel_show_requested(self, panel_id: str) -> None:
        """Handle a semantic panel reveal request from DataHandler.

        Args:
            panel_id: Stable workspace panel identifier.

        """
        if panel_id in self.main_window.workspace.panel_ids():
            self.main_window.workspace.show_panel(panel_id)

    @Slot(str)
    def on_panel_activated(self, panel_id: str) -> None:
        """Hydrate deferred secondary views when their panel becomes active."""
        if panel_id == "graph":
            if not self._graph_dirty:
                self._render_cached_graph()
            else:
                self._schedule_graph_refresh()
        elif panel_id == "longform":
            self.main_window.longform_manager.on_panel_activated(panel_id)

    @Slot(str, str)
    def on_selection_requested(self, item_type: str, item_id: str) -> None:
        """Open a newly created item after its model update is applied.

        Args:
            item_type: Type of item ("event" or "entity").
            item_id: ID of the item to select.

        """
        navigation = self.main_window.navigation_coordinator
        navigation.set_global_selection(item_type, item_id)

    @Slot(str)
    def on_command_failed(self, message: str) -> None:
        """Handle command failure notification from DataHandler.

        Args:
            message: Error message from the failed command.

        """
        QMessageBox.warning(self.main_window, "Command Failed", message)

    @Slot()
    def on_reload_active_editor_relations(self) -> None:
        """Reload relations for whichever editor is currently active.

        This is called after relation or wiki link commands complete.
        """
        logger.debug(
            f"on_reload_active_editor_relations: "
            f"event_id={self.main_window.event_editor._current_event_id}, "
            f"entity_id={self.main_window.entity_editor._current_entity_id}, "
            f"active_type="
            f"{self.main_window.navigation_coordinator.selected_type}"
        )

        if (
            self.main_window.navigation_coordinator.selected_type == "event"
            and self.main_window.event_editor._current_event_id
        ):
            logger.debug("Reloading active event details")
            self.load_event_details(
                self.main_window.event_editor._current_event_id, relations_only=True
            )

        elif (
            self.main_window.navigation_coordinator.selected_type == "entity"
            and self.main_window.entity_editor._current_entity_id
        ):
            logger.debug("Reloading active entity details")
            self.load_entity_details(
                self.main_window.entity_editor._current_entity_id, relations_only=True
            )

    @staticmethod
    def _relation_endpoint_ids(relations: list, incoming: list) -> set[str]:
        """Return IDs represented by the active detail's relation snapshot."""
        ids: set[str] = set()
        for relation in (*relations, *incoming):
            if not isinstance(relation, dict):
                continue
            for key in ("source_id", "target_id"):
                value = relation.get(key)
                if isinstance(value, str):
                    ids.add(value)
        return ids

    @Slot(list)
    def on_reload_affected_editor_relations(self, effects: list) -> None:
        """Skip detail hydration when plain CRUD leaves the editor unchanged."""
        active_type = self.main_window.navigation_coordinator.selected_type
        if active_type == "event":
            active_id = self.main_window.event_editor._current_event_id
            snapshot_id = self._event_detail_id
            endpoints = self._event_relation_ids
        elif active_type == "entity":
            active_id = self.main_window.entity_editor._current_entity_id
            snapshot_id = self._entity_detail_id
            endpoints = self._entity_relation_ids
        else:
            return
        if not active_id:
            return
        if active_id != snapshot_id or any(
            effect["object_id"] == active_id or effect["object_id"] in endpoints
            for effect in effects
        ):
            self.on_reload_active_editor_relations()

    def on_completer_data_loaded(
        self,
        tags: list[str],
        rel_types: list[str],
        attr_keys: list[str],
        entity_types: list[str],
    ) -> None:
        """Handler for completer data loaded from worker.

        Updates suggestions in both Entity and Event editors.

        Args:
            tags: List of available tags.
            rel_types: List of available relation types.
            attr_keys: List of available attribute keys.
            entity_types: List of available entity types.

        """
        self._cached_tags = list(tags)
        self.scope_catalog_changed.emit()
        self._cached_entity_types = list(entity_types)
        self.main_window.entity_editor.update_tag_suggestions(tags)
        self.main_window.entity_editor.update_attribute_suggestions(attr_keys)
        self.main_window.entity_editor.update_relation_type_suggestions(rel_types)
        self.main_window.entity_editor.update_entity_type_suggestions(entity_types)

        self.main_window.event_editor.update_tag_suggestions(tags)
        self.main_window.event_editor.update_attribute_suggestions(attr_keys)
        self.main_window.event_editor.update_relation_type_suggestions(rel_types)
        app_coordinator = getattr(self.main_window, "app_coordinator", None)
        context_tags = getattr(app_coordinator, "context_tags", None)
        if context_tags is not None:
            context_tags.set_available_tags(tags)
        if self.main_window.graph_widget:
            self.main_window.graph_widget.set_available_entity_types(entity_types)

    def _reconcile_context_tags(self) -> None:
        """Update context recovery when the host exposes that coordinator."""
        app_coordinator = getattr(self.main_window, "app_coordinator", None)
        context_tags = getattr(app_coordinator, "context_tags", None)
        if context_tags is not None:
            context_tags.reconcile(self._cached_events, self._cached_entities)

    @Slot(str, object)
    def on_summary_generated_result(
        self, item_id: str, summary_data: SummaryData
    ) -> None:
        """Handles asynchronous summary generation result.

        Routes the generated summary to the correct editor.

        Args:
            item_id: The ID of the item the summary is for.
            summary_data: The generated SummaryData object.

        """
        if self.main_window.entity_editor._current_entity_id == item_id:
            self.main_window.entity_editor.on_summary_generated(summary_data)
            return

        if self.main_window.event_editor._current_event_id == item_id:
            self.main_window.event_editor.on_summary_generated(summary_data)
            return

        logger.warning(
            f"Summary generated for {item_id}, but item is no longer active in editor."
        )

    @Slot(str)
    def on_summary_generation_failed(self, item_id: str) -> None:
        """Handles summary generation failure.

        Routes the failure event to the correct editor to reset the UI state.

        Args:
            item_id: The ID of the item the summary generation failed for.

        """
        if self.main_window.entity_editor._current_entity_id == item_id:
            self.main_window.entity_editor.on_summary_generation_failed()
            return

        if self.main_window.event_editor._current_event_id == item_id:
            self.main_window.event_editor.on_summary_generation_failed()
            return

        logger.warning(
            f"Summary generation failed for {item_id}, but item is no longer active in editor."
        )

    # ------------------------------------------------------------------
    # Semantic Completion
    # ------------------------------------------------------------------

    def request_semantic_completions(self, prefix: str) -> None:
        """Request semantic suggestions for a wiki-link prefix (debounced).

        Restarts the debounce timer so only the last prefix typed in a
        burst is actually sent to the worker thread.

        Args:
            prefix: The typed text after ``[[``.

        """
        if not SEMANTIC_COMPLETION_ENABLE_EMBEDDING:
            return
        self._pending_semantic_prefix = prefix
        self._semantic_debounce.start()

    def _fire_semantic_query(self) -> None:
        """Send the pending prefix to the worker (called by debounce timer)."""
        if not SEMANTIC_COMPLETION_ENABLE_EMBEDDING:
            return
        prefix = self._pending_semantic_prefix
        if not prefix:
            return
        invoke_queued(
            self.main_window.worker,
            "query_semantic_suggestions",
            Q_ARG(str, prefix),
            Q_ARG(int, SEMANTIC_COMPLETION_TOP_K),
            Q_ARG(float, SEMANTIC_COMPLETION_MIN_SCORE),
        )

    @Slot(str, list)
    def on_semantic_suggestions(self, prefix: str, names: list) -> None:
        """Handle semantic suggestions from the worker and route to the active editor.

        Args:
            prefix: The original query prefix.
            names: Suggested display names filtered by similarity score.

        """
        if not names:
            return
        active = self.main_window.navigation_coordinator.selected_type
        if active == "event":
            self.main_window.event_editor.merge_wiki_completions(names)
        elif active == "entity":
            self.main_window.entity_editor.merge_wiki_completions(names)

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------

    def _schedule_graph_refresh(self) -> None:
        """Schedule one Graph refresh when the Graph panel is active."""
        if not self._is_panel_active("graph"):
            return
        if self._graph_reload_timer is None:
            self._graph_reload_timer = QTimer(self)
            self._graph_reload_timer.setSingleShot(True)
            self._graph_reload_timer.timeout.connect(self._request_graph_data)
        self._graph_reload_timer.start(100)  # 100ms debounce

    def _mark_secondary_views_dirty(self) -> None:
        """Invalidate Graph and Longform projections after primary data changes."""
        self._graph_revision += 1
        self._graph_dirty = True
        self._schedule_graph_refresh()
        self.main_window.longform_manager.mark_dirty()

    def _request_graph_data(self, filter_config: Optional[dict] = None) -> None:
        """Submit the latest Graph revision unless another request is running."""
        worker = self.main_window.worker
        if self._graph_load_in_flight and self._graph_worker is worker:
            return
        if filter_config is None and self.main_window.graph_widget:
            filter_config = self.main_window.graph_widget.get_filter_config()
        tags = filter_config.get("tags") if filter_config else None
        rel_types = filter_config.get("rel_types") if filter_config else None
        self._graph_load_in_flight = True
        self._graph_request_revision = self._graph_revision
        graph = self.main_window.graph_widget
        context = {
            "lore_time": float(self.main_window.timeline.get_playhead_time()),
            "mode": graph.temporal_mode.currentData() if graph else "at_playhead",
        }
        if self._graph_worker is not worker:
            if self._graph_worker is not None:
                self.graph_temporal_requested.disconnect()
                if self._scoped_graph:
                    self._graph_worker.graph_snapshot_ready.disconnect(
                        self.on_graph_snapshot_ready
                    )
            self.graph_temporal_requested.connect(
                worker.load_graph_data, Qt.ConnectionType.QueuedConnection
            )
            if self._scoped_graph:
                worker.graph_snapshot_ready.connect(
                    self.on_graph_snapshot_ready, Qt.ConnectionType.QueuedConnection
                )
            self._graph_worker = worker
        if self._scoped_graph:
            self._graph_request = self._graph_request_identity()
            context.update(
                request=self._graph_request, scope=self._graph_scope.to_dict()
            )
            tags = rel_types = None
        self.graph_temporal_requested.emit(tags, rel_types, context)

    def on_graph_playhead_changed(self) -> None:
        """Invalidate the temporal graph snapshot and debounce worker evaluation."""
        self._graph_revision += 1
        self._graph_dirty = True
        if self._scoped_graph:
            self.main_window.graph_widget.authoring_context_changed()
        self._schedule_graph_refresh()

    def _render_cached_graph(self, *, allow_hidden: bool = False) -> None:
        """Render only the current Graph snapshot while its panel is visible."""
        if (
            self._graph_snapshot is None
            or self._graph_snapshot_revision != self._graph_revision
            or (not allow_hidden and not self._is_panel_active("graph"))
            or not self.main_window.graph_widget
        ):
            return
        nodes, edges = self._graph_snapshot
        focus_id = self.main_window.navigation_coordinator.selected_id
        self.main_window.graph_widget.display_graph(
            nodes, edges, focus_node_id=focus_id
        )

    def _is_panel_active(self, panel_id: str) -> bool:
        """Return whether a semantic panel is the visible tab in its zone."""
        workspace = self.main_window.workspace
        if panel_id not in workspace.panel_ids():
            return False
        zone = workspace.panel_zone(panel_id)
        return workspace.zone_visible(zone) and workspace.active_panel(zone) == panel_id

    def stop_graph_reload_timer(self) -> None:
        """Stops the graph reload timer. Called during shutdown."""
        if self._graph_reload_timer is not None:
            self._graph_reload_timer.stop()

    def stop_semantic_debounce_timer(self) -> None:
        """Stops the semantic debounce timer. Called during shutdown."""
        self._semantic_debounce.stop()
