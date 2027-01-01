"""Unit tests for DataCoordinator.

Tests data loading, signal handler dispatch, graph refresh, and
summary result routing extracted from MainWindow into a focused coordinator.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication


class FakeMainWindow(QObject):
    """Minimal fake MainWindow for testing DataCoordinator."""

    command_requested = Signal(object)
    load_graph_data_requested = Signal(object, object)
    startup_completed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.worker = MagicMock()
        self.event_editor = MagicMock()
        self.entity_editor = MagicMock()
        self.entity_editor._current_entity_id = None
        self.event_editor._current_event_id = None
        self.entity_editor.save_pending = False
        self.event_editor.save_pending = False
        self.unified_list = MagicMock()
        self.timeline = MagicMock()
        self.map_widget = MagicMock()
        self.graph_widget = MagicMock()
        self.longform_editor = MagicMock()
        self.longform_manager = MagicMock()
        self.status_bar = MagicMock()
        self.workspace = MagicMock()
        self.workspace.panel_ids.return_value = [
            "project",
            "event",
            "entity",
            "timeline",
            "graph",
            "longform",
        ]
        self.workspace.panel_zone.return_value = "center"
        self.workspace.zone_visible.return_value = True
        self.workspace.active_panel.return_value = "entity"
        self.navigation_coordinator = MagicMock()
        self.navigation_coordinator.selected_type = None
        self.navigation_coordinator.selected_id = None


@pytest.fixture
def qapp():
    """Fixture to provide QApplication instance."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def fake_window(qapp):
    """Create a FakeMainWindow for testing."""
    return FakeMainWindow()


@pytest.fixture
def coordinator(fake_window):
    """Create a DataCoordinator with a fake MainWindow."""
    from src.app.coordinators.data_coordinator import DataCoordinator

    return DataCoordinator(fake_window)


def test_event_detail_refresh_cannot_replace_pending_draft(coordinator, fake_window):
    """A save response may refresh metadata without hydrating live prose."""
    from src.core.events import Event

    event = Event(id="event-1", name="Event", lore_date=0.0)
    editor = fake_window.event_editor
    editor.current_event_id = event.id
    editor.has_unsaved_changes.return_value = True
    editor.save_pending = True

    coordinator.on_event_details_ready(event, [], [])

    editor.load_event.assert_not_called()


def test_stale_event_detail_response_cannot_change_selected_item(
    coordinator, fake_window
):
    from src.core.events import Event

    fake_window.navigation_coordinator.selected_type = "event"
    fake_window.navigation_coordinator.selected_id = "event-2"
    coordinator.on_event_details_ready(
        Event(id="event-1", name="Old", lore_date=0.0), [], []
    )

    fake_window.event_editor.load_event.assert_not_called()


def test_save_started_refresh_preserves_event_document_after_ack(
    coordinator, fake_window
):
    """A queued refresh keeps its preserve intent after the save completes."""
    from src.core.events import Event

    event = Event(id="event-1", name="Event", lore_date=0.0)
    editor = fake_window.event_editor
    editor.current_event_id = event.id
    editor.save_pending = True
    with patch("src.app.coordinators.data_coordinator.invoke_queued"):
        coordinator.load_event_details(event.id)
    editor.save_pending = False
    editor.has_unsaved_changes.return_value = False

    coordinator.on_event_details_ready(event, [], [])

    editor.load_event.assert_not_called()
    editor._load_event_relations.assert_called_once_with([], [])


def test_save_started_refresh_preserves_temporal_entity_after_ack(
    coordinator, fake_window
):
    """Temporal save refreshes relations without loading baseline prose."""
    from src.core.entities import Entity

    entity = Entity(id="entity-1", name="Entity", type="Character")
    editor = fake_window.entity_editor
    editor.current_entity_id = entity.id
    editor.save_pending = True
    fake_window.time_coordinator = MagicMock()
    with patch("src.app.coordinators.data_coordinator.invoke_queued"):
        coordinator.load_entity_details(entity.id)
    editor.save_pending = False
    editor.has_unsaved_changes.return_value = False

    coordinator.on_entity_details_ready(entity, [], [])

    editor.load_entity.assert_not_called()
    editor._load_entity_relations.assert_called_once_with([], [])
    fake_window.time_coordinator.resolve_selected_entity.assert_called_once()


class TestDataLoading:
    """Tests for data loading methods."""

    def test_load_events_invokes_worker(self, coordinator, fake_window):
        """load_events should queue worker.load_events."""
        with patch(
            "src.app.coordinators.data_coordinator.invoke_queued"
        ) as mock_invoke:
            coordinator.load_events()
            mock_invoke.assert_called_once()
            assert mock_invoke.call_args.args[:2] == (
                fake_window.worker,
                "load_events",
            )

    def test_load_entities_invokes_worker(self, coordinator, fake_window):
        """load_entities should queue worker.load_entities."""
        with patch(
            "src.app.coordinators.data_coordinator.invoke_queued"
        ) as mock_invoke:
            coordinator.load_entities()
            mock_invoke.assert_called_once()
            assert mock_invoke.call_args.args[:2] == (
                fake_window.worker,
                "load_entities",
            )

    def test_incremental_event_effect_updates_primary_consumers(
        self, coordinator, fake_window
    ) -> None:
        """A lore effect patches caches and avoids the full data setters."""
        from src.core.events import Event

        existing = Event(id="event-1", name="Old", lore_date=10.0)
        coordinator._cached_events = [existing]
        applied: list[tuple[str, str, str]] = []
        coordinator.lore_mutation_applied.connect(lambda *args: applied.append(args))
        updated = Event(id="event-1", name="New", lore_date=20.0)

        coordinator.on_lore_mutation_ready(
            [
                {
                    "object_type": "event",
                    "operation": "upsert",
                    "object_id": "event-1",
                    "snapshot": updated.to_dict(),
                    "relations_changed": True,
                }
            ]
        )

        assert coordinator.cached_events[0].name == "New"
        fake_window.unified_list.apply_lore_effects.assert_called_once()
        fake_window.unified_list.set_data.assert_not_called()
        fake_window.timeline.apply_event_effects.assert_called_once()
        fake_window.timeline.set_events.assert_not_called()
        assert applied == [("event", "event-1", "upsert")]

    def test_dated_event_choices_follow_every_event_change(
        self, coordinator, fake_window
    ) -> None:
        """Entity dating offers new and edited Events without a restart."""
        from src.core.events import Event

        offered = fake_window.entity_editor.set_dated_events

        def apply(event, operation="upsert"):
            offered.reset_mock()
            coordinator.on_lore_mutation_ready(
                [
                    {
                        "object_type": "event",
                        "operation": operation,
                        "object_id": event.id,
                        "snapshot": event.to_dict() if operation == "upsert" else None,
                        "relations_changed": False,
                    }
                ]
            )
            offered.assert_called_once()
            return offered.call_args.args[0]

        event = Event(id="event-1", name="Fire", lore_date=10.0)
        assert apply(event) == [("event-1", "Fire", 10.0)]
        event.name = "Great fire"
        assert apply(event) == [("event-1", "Great fire", 10.0)]
        event.lore_date = 20.0
        assert apply(event) == [("event-1", "Great fire", 20.0)]
        assert apply(event, "delete") == []

    def test_incremental_entity_effect_does_not_touch_timeline(
        self, coordinator, fake_window
    ) -> None:
        from src.core.entities import Entity

        entity = Entity(id="entity-1", name="Updated", type="Person")
        coordinator.on_lore_mutation_ready(
            [
                {
                    "object_type": "entity",
                    "operation": "upsert",
                    "object_id": entity.id,
                    "snapshot": entity.to_dict(),
                    "relations_changed": False,
                }
            ]
        )

        fake_window.timeline.apply_event_effects.assert_not_called()
        fake_window.timeline.set_events.assert_not_called()

    def test_load_event_details_invokes_worker(self, coordinator, fake_window):
        """load_event_details should invoke worker with event_id."""
        with patch(
            "src.app.coordinators.data_coordinator.invoke_queued"
        ) as mock_invoke:
            coordinator.load_event_details("evt-123")
            mock_invoke.assert_called_once()
            assert mock_invoke.call_args.args[:2] == (
                fake_window.worker,
                "load_event_details",
            )

    def test_load_entity_details_invokes_worker(self, coordinator, fake_window):
        """load_entity_details should invoke worker with entity_id."""
        with patch(
            "src.app.coordinators.data_coordinator.invoke_queued"
        ) as mock_invoke:
            coordinator.load_entity_details("ent-456")
            mock_invoke.assert_called_once()
            assert mock_invoke.call_args.args[:2] == (
                fake_window.worker,
                "load_entity_details",
            )

    def test_load_completer_data_invokes_worker(self, coordinator, fake_window):
        """load_completer_data should invoke worker.load_completer_data."""
        with patch(
            "src.app.coordinators.data_coordinator.invoke_queued"
        ) as mock_invoke:
            coordinator.load_completer_data()
            mock_invoke.assert_called_once()
            assert mock_invoke.call_args.args[:2] == (
                fake_window.worker,
                "load_completer_data",
            )

    def test_load_data_defers_hidden_secondary_views(self, coordinator, fake_window):
        """load_data should not queue hidden Graph or Longform hydration."""
        with (
            patch.object(coordinator, "load_events") as m_events,
            patch.object(coordinator, "load_entities") as m_entities,
            patch.object(coordinator, "load_completer_data") as m_completer,
            patch.object(coordinator, "load_graph_data") as m_graph,
        ):
            coordinator.load_data()
            m_events.assert_called_once()
            m_entities.assert_called_once()
            m_completer.assert_called_once()
            m_graph.assert_not_called()
            fake_window.longform_manager.load_longform_sequence.assert_not_called()

    def test_load_data_reloads_active_event_editor(self, coordinator, fake_window):
        """load_data should reload the active event editor."""
        fake_window.event_editor._current_event_id = "evt-123"
        with (
            patch.object(coordinator, "load_events"),
            patch.object(coordinator, "load_entities"),
            patch.object(coordinator, "load_completer_data"),
            patch.object(coordinator, "load_graph_data"),
            patch.object(coordinator, "load_event_details") as m_details,
        ):
            coordinator.load_data()
            m_details.assert_called_once_with("evt-123")

    def test_load_data_reloads_active_entity_editor(self, coordinator, fake_window):
        """load_data should reload the active entity editor."""
        fake_window.entity_editor._current_entity_id = "ent-456"
        with (
            patch.object(coordinator, "load_events"),
            patch.object(coordinator, "load_entities"),
            patch.object(coordinator, "load_completer_data"),
            patch.object(coordinator, "load_graph_data"),
            patch.object(coordinator, "load_entity_details") as m_details,
        ):
            coordinator.load_data()
            m_details.assert_called_once_with("ent-456")


class TestSignalHandlers:
    """Tests for data-ready signal handlers."""

    def test_on_events_ready_updates_widgets(self, coordinator, fake_window):
        """on_events_ready should update unified_list, timeline, and map."""
        events = [MagicMock(id="e1"), MagicMock(id="e2")]
        coordinator.on_events_ready(events)

        assert coordinator.cached_events == events
        fake_window.unified_list.set_data.assert_called_once()
        fake_window.timeline.set_events.assert_called_once_with(events)
        fake_window.map_widget.set_cached_items.assert_called_once()

    def test_on_entities_ready_updates_widgets(self, coordinator, fake_window):
        """on_entities_ready should update unified_list and map."""
        entities = [MagicMock(id="n1")]
        coordinator.on_entities_ready(entities)

        assert coordinator.cached_entities == entities
        fake_window.unified_list.set_data.assert_called_once()
        fake_window.map_widget.set_cached_items.assert_called_once()

    @pytest.mark.ci_fast
    def test_startup_completes_after_primary_datasets(self, coordinator, fake_window):
        """Startup completes only when events and entities both reach the UI."""
        completions = []
        fake_window.startup_completed.connect(completions.append)

        coordinator.on_events_ready([])
        assert completions == []

        coordinator.on_entities_ready([])
        assert completions == [True]

        coordinator.on_events_ready([])
        assert completions == [True]

    def test_on_event_details_ready_loads_editor(self, coordinator, fake_window):
        """on_event_details_ready should load event into editor."""
        event = MagicMock()
        relations = [MagicMock()]
        incoming = [MagicMock()]
        coordinator.on_event_details_ready(event, relations, incoming)
        fake_window.event_editor.load_event.assert_called_once_with(
            event, relations, incoming, maps_data=fake_window.map_widget.maps_data
        )

    def test_on_entity_details_ready_loads_editor(self, coordinator, fake_window):
        """on_entity_details_ready should load entity into editor."""
        entity = MagicMock()
        relations = [MagicMock()]
        incoming = [MagicMock()]
        coordinator.on_entity_details_ready(entity, relations, incoming)
        fake_window.entity_editor.load_entity.assert_called_once_with(
            entity, relations, incoming, maps_data=fake_window.map_widget.maps_data
        )

    def test_on_suggestions_update(self, coordinator, fake_window):
        """on_suggestions_update should update both editors."""
        items = [("id1", "Name1", "entity")]
        coordinator.on_suggestions_update(items)
        fake_window.event_editor.update_suggestions.assert_called_once_with(items=items)
        fake_window.entity_editor.update_suggestions.assert_called_once_with(
            items=items
        )

    def test_on_panel_show_requested(self, coordinator, fake_window):
        """A semantic request reveals the requested panel."""
        coordinator.on_panel_show_requested("event")
        fake_window.workspace.show_panel.assert_called_once_with("event")

    def test_on_panel_show_requested_unknown_panel(self, coordinator, fake_window):
        """An unknown panel request is ignored safely."""
        coordinator.on_panel_show_requested("unknown_panel")
        fake_window.workspace.show_panel.assert_not_called()

    def test_on_selection_requested(self, coordinator, fake_window):
        """Creation selection opens the item through global navigation."""
        navigation = fake_window.navigation_coordinator
        navigation.selected_type = "event"
        navigation.selected_id = "evt-123"
        coordinator.on_selection_requested("event", "evt-123")
        navigation.set_global_selection.assert_called_once_with("event", "evt-123")
        fake_window.unified_list.select_item.assert_not_called()
        fake_window.unified_list.set_active_item.assert_not_called()

    def test_on_command_failed_shows_warning(self, coordinator, fake_window):
        """on_command_failed should show a warning message box."""
        with patch("src.app.coordinators.data_coordinator.QMessageBox") as mock_box:
            coordinator.on_command_failed("Something failed")
            mock_box.warning.assert_called_once()

    def test_on_filter_results_ready(self, coordinator, fake_window):
        """Legacy filtered results cannot replace the complete Explorer cache."""
        events = [MagicMock()]
        entities = [MagicMock(), MagicMock()]
        complete_entities = [*entities, MagicMock()]
        coordinator._cached_events = events
        coordinator._cached_entities = complete_entities
        coordinator.on_filter_results_ready(events, entities)
        fake_window.unified_list.set_data.assert_called_once_with(
            events, complete_entities
        )
        fake_window.status_bar.showMessage.assert_called_once()


class TestGraphData:
    """Tests for graph data loading and refresh."""

    def test_on_graph_data_ready_updates_widget(self, coordinator, fake_window):
        """on_graph_data_ready should display graph data."""
        fake_window.workspace.active_panel.return_value = "graph"
        coordinator._graph_revision = 1
        coordinator._graph_request_revision = 1
        coordinator._graph_load_in_flight = True
        nodes = [{"id": "n1"}]
        edges = [{"source": "n1", "target": "n2"}]
        coordinator.on_graph_data_ready(nodes, edges)
        fake_window.graph_widget.display_graph.assert_called_once()

    @pytest.mark.ci_fast
    def test_scoped_reply_checks_world_revision_and_releases_failure(
        self, coordinator, fake_window
    ):
        from src.core.authoring_scope import AuthoringScope

        fake_window.current_world = SimpleNamespace(id="world-a")
        fake_window.db_path = "world-a.kraken"
        fake_window.workspace.active_panel.return_value = "graph"
        coordinator.bind_scoped_graph()
        coordinator.load_graph_data()
        first = coordinator._graph_request
        coordinator.on_graph_scope_changed(AuthoringScope(("Adventure",)), 1)
        coordinator.on_graph_snapshot_ready({"request": first, "error": "old"})
        assert not coordinator._graph_load_in_flight
        fake_window.status_bar.showMessage.assert_not_called()

        coordinator.load_graph_data()
        second = coordinator._graph_request
        assert second["scope_revision"] == 1
        coordinator.on_graph_snapshot_ready({"request": first, "error": "duplicate"})
        assert coordinator._graph_load_in_flight
        fake_window.current_world = SimpleNamespace(id="world-b")
        fake_window.db_path = "world-b.kraken"
        coordinator.on_graph_snapshot_ready({"request": second, "error": "wrong world"})
        assert not coordinator._graph_load_in_flight
        fake_window.status_bar.showMessage.assert_not_called()

        coordinator.load_graph_data()
        current = coordinator._graph_request
        coordinator.on_graph_snapshot_ready({"request": current, "error": "current"})
        assert not coordinator._graph_load_in_flight
        fake_window.status_bar.showMessage.assert_called_once_with("current")
        fake_window.graph_widget.display_graph.assert_not_called()

    def test_hidden_graph_changes_do_not_request_or_render(
        self, coordinator, fake_window, qapp
    ):
        """Hidden Graph invalidation should remain demand-driven."""
        emitted = []
        coordinator.graph_temporal_requested.connect(
            lambda tags, relations, context: emitted.append((tags, relations))
        )

        coordinator.on_events_ready([])
        coordinator.on_entities_ready([])
        qapp.processEvents()

        assert emitted == []
        fake_window.graph_widget.display_graph.assert_not_called()
        assert fake_window.longform_manager.mark_dirty.call_count == 2

    def test_repeated_active_graph_changes_coalesce(
        self, coordinator, fake_window, qtbot
    ):
        """Closely spaced dataset changes should submit one Graph request."""
        fake_window.workspace.active_panel.return_value = "graph"
        emitted = []
        coordinator.graph_temporal_requested.connect(
            lambda tags, relations, context: emitted.append((tags, relations))
        )

        coordinator.on_events_ready([])
        coordinator.on_entities_ready([])
        qtbot.wait(120)

        assert len(emitted) == 1

    def test_graph_result_received_while_hidden_renders_on_activation(
        self, coordinator, fake_window
    ):
        """A fresh hidden result should be cached until Graph becomes active."""
        coordinator._graph_revision = 2
        coordinator._graph_request_revision = 2
        coordinator._graph_load_in_flight = True
        nodes = [{"id": "n1"}]
        edges = [{"source": "n1", "target": "n2"}]

        coordinator.on_graph_data_ready(nodes, edges)
        fake_window.graph_widget.display_graph.assert_not_called()

        fake_window.workspace.active_panel.return_value = "graph"
        coordinator.on_panel_activated("graph")
        fake_window.graph_widget.display_graph.assert_called_once_with(
            nodes, edges, focus_node_id=None
        )

    def test_longform_activation_is_forwarded(self, coordinator, fake_window):
        """Longform activation should enter its demand-loading coordinator."""
        coordinator.on_panel_activated("longform")
        fake_window.longform_manager.on_panel_activated.assert_called_once_with(
            "longform"
        )

    def test_on_graph_metadata_ready_updates_widget(self, coordinator, fake_window):
        """on_graph_metadata_ready should set available tags and types."""
        tags = ["tag1", "tag2"]
        rel_types = ["relates_to"]
        coordinator.on_graph_metadata_ready(tags, rel_types)
        fake_window.graph_widget.set_available_tags.assert_called_once_with(tags)
        fake_window.graph_widget.set_available_relation_types.assert_called_once_with(
            rel_types
        )

    def test_load_graph_data_emits_signal(self, coordinator, fake_window):
        """load_graph_data should emit load_graph_data_requested signal."""
        fake_window.graph_widget.get_filter_config.return_value = {
            "tags": ["tag1"],
            "rel_types": ["type1"],
        }
        signals = []
        coordinator.graph_temporal_requested.connect(
            lambda t, r, context: signals.append((t, r))
        )
        coordinator.load_graph_data()
        assert len(signals) == 1


@pytest.mark.ci_fast
class TestReloadActiveEditorRelations:
    """Tests for reloading active editor relations."""

    def test_reload_event_relations(self, coordinator, fake_window):
        """Should reload event details when event editor is active."""
        fake_window.navigation_coordinator.selected_type = "event"
        fake_window.event_editor._current_event_id = "evt-123"
        with patch.object(coordinator, "load_event_details") as m:
            coordinator.on_reload_active_editor_relations()
            m.assert_called_once_with("evt-123", relations_only=True)

    def test_reload_entity_relations(self, coordinator, fake_window):
        """Should reload entity details when entity editor is active."""
        fake_window.navigation_coordinator.selected_type = "entity"
        fake_window.entity_editor._current_entity_id = "ent-456"
        with patch.object(coordinator, "load_entity_details") as m:
            coordinator.on_reload_active_editor_relations()
            m.assert_called_once_with("ent-456", relations_only=True)

    def test_no_reload_when_no_active_editor(self, coordinator, fake_window):
        """Should not crash when no editor is active."""
        fake_window.navigation_coordinator.selected_type = None
        with (
            patch.object(coordinator, "load_event_details") as m_evt,
            patch.object(coordinator, "load_entity_details") as m_ent,
        ):
            coordinator.on_reload_active_editor_relations()
            m_evt.assert_not_called()
            m_ent.assert_not_called()

    def test_plain_update_reloads_only_if_active_detail_is_affected(
        self, coordinator, fake_window
    ):
        fake_window.navigation_coordinator.selected_type = "event"
        fake_window.event_editor._current_event_id = "active"
        coordinator._event_detail_id = "active"
        coordinator._event_relation_ids = {"linked"}

        def effect(object_id):
            return [{"object_id": object_id}]

        with patch.object(coordinator, "load_event_details") as load:
            coordinator.on_reload_affected_editor_relations(effect("unrelated"))
            load.assert_not_called()
            coordinator.on_reload_affected_editor_relations(effect("linked"))
            load.assert_called_once_with("active", relations_only=True)

        with patch.object(coordinator, "load_event_details") as load:
            coordinator.on_reload_affected_editor_relations(effect("active"))
            load.assert_called_once_with("active", relations_only=True)

        coordinator._event_detail_id = "stale"
        with patch.object(coordinator, "load_event_details") as load:
            coordinator.on_reload_affected_editor_relations(effect("unrelated"))
            load.assert_called_once_with("active", relations_only=True)


@pytest.mark.ci_fast
@pytest.mark.parametrize("failed_dataset", ["events", "entities"])
@pytest.mark.parametrize("other_ready_first", [False, True])
def test_startup_failure_completes_once(
    coordinator, fake_window, failed_dataset, other_ready_first
):
    """Either pending primary load can fail before or after the other succeeds."""
    completions = []
    fake_window.startup_completed.connect(completions.append)
    other_dataset = "entities" if failed_dataset == "events" else "events"
    ready = {
        "events": coordinator.on_events_ready,
        "entities": coordinator.on_entities_ready,
    }
    if other_ready_first:
        ready[other_dataset]([])
    assert completions == []
    coordinator.on_dataset_load_failed(failed_dataset)
    assert completions == [False]
    coordinator.on_dataset_load_failed(failed_dataset)
    coordinator.on_dataset_load_failed(other_dataset)
    ready["events"]([])
    ready["entities"]([])
    assert completions == [False]


@pytest.mark.ci_fast
def test_unrelated_and_completed_load_failures_do_not_change_startup(
    coordinator, fake_window
):
    """Maps, completed datasets and later reload failures do not fail startup."""
    completions = []
    fake_window.startup_completed.connect(completions.append)
    coordinator.on_dataset_load_failed("maps")
    coordinator.on_dataset_load_failed("unrelated")
    coordinator.on_events_ready([])
    coordinator.on_dataset_load_failed("events")
    assert completions == []
    coordinator.on_entities_ready([])
    assert completions == [True]
    coordinator.on_dataset_load_failed("events")
    coordinator.on_dataset_load_failed("entities")
    assert completions == [True]


class TestCompleterData:
    """Tests for completer data handling."""

    def test_on_completer_data_loaded(self, coordinator, fake_window):
        """Should update tag, attr, rel_type, and entity_type suggestions."""
        coordinator.on_completer_data_loaded(
            tags=["tag1"],
            rel_types=["relates_to"],
            attr_keys=["key1"],
            entity_types=["Person"],
        )
        fake_window.entity_editor.update_tag_suggestions.assert_called_once_with(
            ["tag1"]
        )
        fake_window.entity_editor.update_attribute_suggestions.assert_called_once_with(
            ["key1"]
        )
        fake_window.entity_editor.update_relation_type_suggestions.assert_called_once_with(
            ["relates_to"]
        )
        fake_window.entity_editor.update_entity_type_suggestions.assert_called_once_with(
            ["Person"]
        )
        fake_window.event_editor.update_tag_suggestions.assert_called_once_with(
            ["tag1"]
        )
        fake_window.event_editor.update_attribute_suggestions.assert_called_once_with(
            ["key1"]
        )
        fake_window.event_editor.update_relation_type_suggestions.assert_called_once_with(
            ["relates_to"]
        )


class TestSummaryResult:
    """Tests for summary generation result routing."""

    def test_summary_routed_to_entity_editor(self, coordinator, fake_window):
        """Summary should be routed to entity editor when it holds the ID."""
        fake_window.entity_editor._current_entity_id = "ent-123"
        fake_window.event_editor._current_event_id = None
        summary_data = MagicMock()

        coordinator.on_summary_generated_result("ent-123", summary_data)
        fake_window.entity_editor.on_summary_generated.assert_called_once_with(
            summary_data
        )

    def test_summary_routed_to_event_editor(self, coordinator, fake_window):
        """Summary should be routed to event editor when it holds the ID."""
        fake_window.entity_editor._current_entity_id = None
        fake_window.event_editor._current_event_id = "evt-456"
        summary_data = MagicMock()

        coordinator.on_summary_generated_result("evt-456", summary_data)
        fake_window.event_editor.on_summary_generated.assert_called_once_with(
            summary_data
        )

    def test_summary_no_matching_editor(self, coordinator, fake_window):
        """When no editor holds the ID, should show error."""
        fake_window.entity_editor._current_entity_id = None
        fake_window.event_editor._current_event_id = None
        summary_data = MagicMock()

        # Should not raise
        coordinator.on_summary_generated_result("unknown-id", summary_data)
