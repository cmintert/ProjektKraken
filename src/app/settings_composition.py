"""Compose Settings Center adapters against existing feature boundaries."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

from src.app.coordinators.relation_dictionary_coordinator import (
    DictionaryCommand,
    RelationDictionaryCoordinator,
)
from src.app.coordinators.settings_coordinator import SettingsCoordinator
from src.core.calendar import CalendarConfig
from src.core.paths import get_backup_directory
from src.core.settings_registry import (
    DEFAULT_FOCUS_WRITING_WIDTH,
    DESCRIPTION_FONT_KEY,
    FOCUS_FULLSCREEN_KEY,
    FOCUS_WRITING_WIDTH_KEY,
)
from src.core.theme_manager import ThemeManager
from src.core.timeline_visibility import DEPENDENCY_VISIBILITY_KEY
from src.gui.utils.settings_navigation import settings_navigation
from src.gui.widgets.settings_center import SettingsCenter
from src.gui.widgets.wiki_text_edit import refresh_open_spell_check_settings
from src.services.relation_dictionary import RelationDictionaryReader
from src.services.settings_snapshot import SettingsSnapshotWorker

if TYPE_CHECKING:
    from src.app.main_window import MainWindow

logger = logging.getLogger(__name__)


def compose_settings(window: MainWindow) -> SettingsCoordinator:
    """Bind narrow endpoints; no new DatabaseWorker or ConnectionManager feature slots."""

    def context() -> dict[str, Any]:
        world = window.current_world
        return {
            "database": str(window.db_path),
            "name": world.name if world else "World",
            "created_at": world.manifest.created_at if world else 0,
            "assets_dir": str(world.assets_path) if world else None,
        }

    coordinator = SettingsCoordinator(
        context, window.command_coordinator.try_execute_command, window
    )
    _attach_relation_dictionary(window, coordinator, context)
    database_worker = window.worker
    endpoint = SettingsSnapshotWorker(lambda: database_worker.db_service)
    endpoint.moveToThread(window.worker_thread)
    window.worker_thread.finished.connect(endpoint.deleteLater)
    coordinator.snapshot_requested.connect(
        endpoint.load, Qt.ConnectionType.QueuedConnection
    )
    endpoint.loaded.connect(coordinator.on_snapshot, Qt.ConnectionType.QueuedConnection)
    coordinator.index_rebuilt.connect(
        endpoint.mark_index_rebuilt, Qt.ConnectionType.QueuedConnection
    )
    endpoint.index_state_changed.connect(
        coordinator.refresh_world, Qt.ConnectionType.QueuedConnection
    )
    # Retain the worker-side QObject; its database provider is only called in load().
    coordinator._snapshot_worker = endpoint
    window.worker.initialized.connect(
        lambda success: coordinator.refresh_world() if success else None,
        Qt.ConnectionType.QueuedConnection,
    )
    window.worker.command_finished.connect(
        coordinator.on_command_finished, Qt.ConnectionType.QueuedConnection
    )
    ai_search = window.ai_search_manager
    ai_search.submit_ai_preferences = coordinator.submit_ai_preferences
    ai_search.refresh_ai_preferences = coordinator.refresh_world
    coordinator.world_context_changed.connect(ai_search.reset_world_preferences)
    coordinator.ai_preferences_loaded.connect(ai_search.on_ai_preferences_loaded)
    coordinator.ai_preferences_unavailable.connect(
        ai_search.on_ai_preferences_unavailable
    )
    window.worker.command_finished.connect(
        ai_search.on_ai_preference_command_finished, Qt.ConnectionType.QueuedConnection
    )
    settings_navigation().requested.connect(coordinator.open_settings)
    settings_navigation().contextual_changed.connect(coordinator.set_contextual)

    def local_changed(values: dict[str, Any]) -> None:
        _refresh_local_consumers(
            window,
            values,
            coordinator.draft.baseline.get(
                "ai_embedding_provider", "sentence-transformers"
            ),
        )
        _apply_effective_theme(coordinator)

    def world_changed(values: dict[str, Any]) -> None:
        window.editor_coordinator.auto_create_relations = values["world.auto_relations"]
        excluded = list(values["world.excluded_attributes"])
        window.worker_manager.index_excluded_attributes = excluded
        window.ai_search_manager.index_excluded_attributes = excluded
        _apply_effective_theme(coordinator)
        _refresh_world_consumers(window, values)

    coordinator.preferences_changed.connect(local_changed)
    coordinator.world_changed.connect(world_changed)
    _apply_description_font(
        window, str(coordinator.local.settings.value(DESCRIPTION_FONT_KEY, ""))
    )
    window.ui_manager.focus_writing.fullscreen = bool(
        coordinator.local.settings.value(FOCUS_FULLSCREEN_KEY, False, type=bool)
    )
    window.ui_manager.focus_writing.set_width(
        str(
            coordinator.local.settings.value(
                FOCUS_WRITING_WIDTH_KEY, DEFAULT_FOCUS_WRITING_WIDTH
            )
        )
    )

    def relation_vocabulary_changed(vocabulary: dict[str, Any]) -> None:
        for editor in (window.entity_editor, window.event_editor):
            editor.connections.set_relation_vocabulary(vocabulary)
            editor.relation_authoring.refresh_wording()
        window.graph_widget.set_relation_vocabulary(vocabulary)

    coordinator.relation_vocabulary_changed.connect(relation_vocabulary_changed)
    coordinator.world_form_created.connect(
        window.app_coordinator.icon_library.attach_draft
    )
    coordinator.icon_picker_created.connect(
        window.app_coordinator.icon_library.attach_picker
    )
    coordinator.operation_requested.connect(
        lambda operation: _operation(window, coordinator, operation)
    )

    window.worker.index_job_state.connect(
        coordinator.on_rebuild_state, Qt.ConnectionType.QueuedConnection
    )
    coordinator.connection_requested.connect(
        lambda request: _probe(coordinator, request)
    )
    coordinator.credential_warnings = coordinator.local.migrate_credentials()
    if window.worker_manager.database_initialized is True:
        coordinator.refresh_world()
    return coordinator


def _attach_relation_dictionary(
    window: MainWindow,
    coordinator: SettingsCoordinator,
    context: Callable[[], dict[str, Any]],
) -> None:
    commands = window.command_coordinator

    def execute(command: DictionaryCommand) -> bool:
        if commands.mutations_suspended:
            return False
        commands.execute_command(command)
        return True

    worker = window.worker

    def invalidate_temporal_cache() -> None:
        if worker.temporal_manager is not None:
            worker.temporal_manager.clear_all_cache()

    ports = _RelationMigrationPorts(window, coordinator)
    endpoint = RelationDictionaryReader(
        lambda: worker.db_service,
        lambda: worker.history_service.world_id if worker.history_service else "",
        invalidate_temporal_cache,
    )
    ports.requested.connect(endpoint.migrate, Qt.ConnectionType.QueuedConnection)
    endpoint.migration_finished.connect(
        ports.finished, Qt.ConnectionType.QueuedConnection
    )
    controller = RelationDictionaryCoordinator(
        context, execute, endpoint, coordinator, ports.migrate
    )
    ports.completed.connect(controller.on_migration_finished)
    endpoint.moveToThread(window.worker_thread)
    window.worker_thread.finished.connect(endpoint.deleteLater)
    controller.requested.connect(endpoint.load, Qt.ConnectionType.QueuedConnection)
    endpoint.finished.connect(
        controller.on_snapshot, Qt.ConnectionType.QueuedConnection
    )
    worker.command_finished.connect(
        controller.on_command_finished, Qt.ConnectionType.QueuedConnection
    )

    def bind(view: SettingsCenter) -> None:
        view.relation_dictionary_created.connect(controller.bind)
        view.relation_dictionary_selected.connect(controller.open)

    def activate_available_dictionary(_writable: bool, _message: str) -> None:
        if coordinator.view is not None and coordinator.view.isVisible():
            coordinator.view.activate_dictionary()

    coordinator.view_created.connect(bind)
    coordinator.world_context_changed.connect(controller.release)
    coordinator.world_availability_changed.connect(activate_available_dictionary)
    coordinator.dictionary_transition = controller.allow_transition
    coordinator.dictionary_release = controller.release
    coordinator.dictionary_has_pending = controller.has_pending_changes


class _RelationMigrationPorts(QObject):
    """Hold dispatch while the worker checkpoints and migrates one world."""

    requested = Signal(dict)
    completed = Signal(dict)

    def __init__(self, window: MainWindow, settings: SettingsCoordinator) -> None:
        super().__init__(settings)
        self._window = window
        self._settings = settings
        self._token = ""

    def migrate(self, review: dict[str, Any]) -> bool:
        """Queue an exclusive operation against the configured backup directory."""
        window = self._window
        if self._settings.has_pending_world_settings():
            self.completed.emit(
                {
                    "token": review["token"],
                    "error": "Apply or discard pending world settings first.",
                }
            )
            return True
        try:
            service = window.backup_service
            directory = (
                service.config.backup_dir if service is not None else None
            ) or get_backup_directory()
        except OSError:
            logger.exception("Could not open the migration backup directory")
            self.completed.emit(
                {
                    "token": review["token"],
                    "error": "The backup directory is unavailable.",
                }
            )
            return True
        if not window.command_coordinator.begin_exclusive_mutation():
            return False
        self._token = review["token"]
        self.requested.emit(review | {"backup_directory": str(directory)})
        return True

    @Slot(dict)
    def finished(self, result: dict[str, Any]) -> None:
        """Restore dispatch and refresh affected views after commit."""
        if result["token"] != self._token:
            return
        self._token = ""
        window = self._window
        commands = window.command_coordinator
        commands.mutations_suspended = False
        try:
            if "checkpoint" in result:
                self._refresh(result)
        except Exception:
            logger.exception("Could not refresh views after relation migration")
        finally:
            self._settings.refresh_world()
            self.completed.emit(result)

    def _refresh(self, result: dict[str, Any]) -> None:
        window = self._window
        commands = window.command_coordinator
        commands.load_history_payloads(
            {"world_id": result["world_id"], "undo": [], "redo": []}
        )
        window.graph_widget.remap_relation_filter(result["old"], result["new"])
        data = window.data_coordinator
        data.on_reload_active_editor_relations()
        data.load_completer_data()
        data.load_graph_data()
        context = window.app_coordinator.authoring_context
        context.schedule_refresh()
        context.schedule_entity_refresh()


def _apply_effective_theme(coordinator: SettingsCoordinator) -> None:
    local = coordinator.local.snapshot(include_secrets=False)
    effective = coordinator.world_values.get("world.theme") or local["appearance.theme"]
    manager = ThemeManager()
    if effective != manager.current_theme_name:
        manager.set_theme(str(effective), persist=False)


def _embedding_settings_changed(values: dict[str, Any], provider: str) -> bool:
    """Consider only acknowledged changes used by the active embedding backend."""
    if "ai_embedding_provider" in values:
        return True
    if provider == "lmstudio":
        return not values.keys().isdisjoint(
            {
                "ai_lmstudio_base_url",
                "ai_lmstudio_url",
                "ai_lmstudio_model",
                "ai_lmstudio_timeout",
                "secret.lmstudio",
            }
        )
    return "ai_st_model" in values


def _refresh_local_consumers(
    window: MainWindow, values: dict[str, Any], provider: str = "sentence-transformers"
) -> None:
    if "writing/subdue" in values or "writing/highlight" in values:
        for editor in (window.entity_editor, window.event_editor):
            if prose := editor.desc_edit.editor.prose:
                prose._theme_changed()
    if DESCRIPTION_FONT_KEY in values:
        _apply_description_font(window, str(values[DESCRIPTION_FONT_KEY]))
    if FOCUS_FULLSCREEN_KEY in values:
        window.ui_manager.focus_writing.fullscreen = bool(values[FOCUS_FULLSCREEN_KEY])
    if FOCUS_WRITING_WIDTH_KEY in values:
        window.ui_manager.focus_writing.set_width(str(values[FOCUS_WRITING_WIDTH_KEY]))
    if "longform_auto_refresh" in values:
        window.longform_editor.set_refresh_button_visible(
            not values["longform_auto_refresh"]
        )
    if "timeline/snap_playhead_to_events" in values:
        window.timeline.apply_playhead_event_snapping(
            values["timeline/snap_playhead_to_events"]
        )
    if DEPENDENCY_VISIBILITY_KEY in values:
        window.timeline.set_dependency_visibility(
            values[DEPENDENCY_VISIBILITY_KEY], persist=False
        )
    panel = window.analysis_panel
    if panel is not None and "analysis/editorial_checks" in values:
        panel.apply_editorial_checks(values["analysis/editorial_checks"])
    if any(key.startswith(("SpellCheck/", "secret.languagetool.")) for key in values):
        refresh_open_spell_check_settings()
    if any(
        key.startswith("ai_")
        or key
        in {"secret.lmstudio", "secret.openai", "secret.google", "secret.anthropic"}
        for key in values
    ):
        window.ai_search_manager.refresh_local_ai_settings(
            reset_embeddings=_embedding_settings_changed(values, provider)
        )
    if any(key.startswith("backup_") for key in values):
        window.backup_coordinator.apply_backup_settings()


def _apply_description_font(window: MainWindow, choice: str) -> None:
    for editor in (window.entity_editor, window.event_editor):
        editor.desc_edit.apply_description_font(choice)


def _refresh_world_consumers(window: MainWindow, values: dict[str, Any]) -> None:
    # Only committed snapshots reach runtime caches and feature views.
    grouping = values.get("world.grouping")
    window.grouping_manager.on_grouping_config_loaded(grouping)
    if not grouping:
        window.timeline.clear_grouping()
    if values.get("world.calendar"):
        config = CalendarConfig.from_dict(values["world.calendar"])
        current = getattr(window, "calendar_converter", None)
        if current is None or current._config.to_dict() != config.to_dict():
            window.time_coordinator.on_calendar_config_loaded(config)
    window.data_coordinator.load_graph_data()


def _operation(
    window: MainWindow, coordinator: SettingsCoordinator, operation: str
) -> None:
    if operation == "index-status":
        window.ai_search_manager.refresh_search_index_status()
    else:
        request = coordinator.begin_rebuild(operation)
        if request and not window.ai_search_manager.rebuild_search_index(
            operation, request
        ):
            coordinator.rebuild_request = None


def _probe(coordinator: SettingsCoordinator, request: dict[str, Any]) -> None:
    """Run model discovery off the GUI thread, without persisting draft inputs."""
    from src.gui.dialogs.ai_settings_dialog import LMStudioDiscoveryWorker

    view = coordinator.view
    if view is None or getattr(coordinator, "_probe_worker", None) is not None:
        return
    try:
        url = normalize_probe_url(request)
    except ValueError as exc:
        view.message.setText(str(exc))
        return
    worker = LMStudioDiscoveryWorker(
        url, request["key"], min(request["timeout"], 10), coordinator
    )
    coordinator._probe_worker = worker
    worker.models_discovered.connect(
        view.ai._on_models_discovered, Qt.ConnectionType.QueuedConnection
    )
    worker.discovery_failed.connect(
        view.message.setText, Qt.ConnectionType.QueuedConnection
    )

    def finished() -> None:
        coordinator._probe_worker = None
        worker.deleteLater()

    worker.finished.connect(finished)
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(worker.wait)
    worker.start()


def normalize_probe_url(request: dict[str, Any]) -> str:
    """Validate draft connection input before starting a network worker."""
    from src.services.lmstudio_config import normalize_lmstudio_base_url

    return normalize_lmstudio_base_url(str(request["url"]))
