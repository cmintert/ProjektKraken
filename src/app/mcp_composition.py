"""Compose optional MCP through narrow feature seams, outside shell facades."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QMenu

from src.app.coordinators.mcp_access_controller import AccessController
from src.app.coordinators.mcp_client_setup import ClientSetupController
from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.commands.mcp_authoring import ANY_MAP
from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.utils.settings_navigation import request_settings
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.standard_buttons import LabelSizedToolButton

if TYPE_CHECKING:
    from src.app.coordinators.settings_coordinator import SettingsCoordinator
    from src.app.main_window import MainWindow
    from src.gui.widgets.settings_center import SettingsCenter


def map_draft_blocks(window: Any, keys: list[str]) -> bool:
    """Report whether unsaved work on the map may overlap a change.

    Work that does not name its map counts as overlapping.
    """
    maps = {key.removeprefix("map:") for key in keys if key.startswith("map:")}
    if not maps:
        return False
    if (
        window.map_handler.has_pending_raster_strokes()
        or window.map_widget.view.has_active_raster_gesture()
        or window.map_widget.view.has_active_marker_drag()
    ):
        return True
    drafts = window.app_coordinator.map_edits.drafts()
    return any(draft.get("map_id") in (None, "", *maps) for draft in drafts)


def _connect_map_drafts(window: Any, coordinator: McpCoordinator) -> None:
    """Tell the final admission check about map work that starts after dispatch."""
    drafts = coordinator.author_task.drafts

    def started(map_id: str) -> None:
        drafts.changed(f"map:{map_id}" if map_id else ANY_MAP)

    def painted(_node_id: str, state: str, _message: str) -> None:
        if state == "saving":
            drafts.changed(ANY_MAP)

    window.app_coordinator.map_edits.draft_started.connect(started)
    window.map_widget.view.raster_edit_started.connect(lambda: started(""))
    window.map_widget.view.marker_drag_started.connect(lambda: started(""))
    window.map_handler.raster_save_state_changed.connect(painted)


def compose_mcp(window: MainWindow, settings: SettingsCoordinator) -> McpCoordinator:
    """Supply only world snapshots, DB providers and existing Qt thread ownership."""
    worker = window.worker
    shutdown = window._shutdown_coordinator
    backup = window.backup_coordinator

    def closing() -> bool:
        return (
            shutdown.pending
            or shutdown.complete
            or backup.restore_in_progress
            or backup.restart_required
        )

    def context() -> dict[str, str]:
        world = window.current_world
        return {
            "world_id": str(world.id) if world else "",
            "world_name": world.name if world else "No world loaded",
            "database": (
                str(window.db_path)
                if world
                and window.worker_manager.database_initialized is True
                and not closing()
                else ""
            ),
        }

    thread = window.worker_thread
    assert thread is not None

    def local_model() -> str:
        value = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP).value(
            "ai_st_model", ""
        )
        return str(value) or "sentence-transformers/all-MiniLM-L6-v2"

    coordinator = McpCoordinator(
        context,
        lambda: worker.db_service,
        thread,
        window,
        local_model=local_model,
        view_context=lambda: {
            "world_now": window.timeline.get_current_time(),
            "playhead": window.timeline.get_playhead_time(),
        },
    )

    _connect_media(window, coordinator)
    _connect_map_drafts(window, coordinator)

    def submit(command: Any, keys: list[str]) -> bool:
        for kind in ("entity", "event"):
            editor = getattr(window, kind + "_editor", None)
            if (
                editor
                and getattr(editor, "current_" + kind + "_id", None) in keys
                and editor.has_unsaved_changes()
            ):
                return False
        if map_draft_blocks(window, keys):
            return False
        commands = window.command_coordinator
        return not commands.history_operation_pending and commands.try_execute_command(
            command
        )

    def unique_world(world_id: str) -> bool:
        from src.core.paths import get_worlds_dir
        from src.core.world import WorldManager
        from src.services.world_storage_settings import WorldStorageSettings

        manager = WorldManager(
            get_worlds_dir(), WorldStorageSettings().registered_world_paths()
        )
        return sum(world.id == world_id for world in manager.inspect_worlds()) == 1

    coordinator.author_task.unique_world = unique_world
    for kind in ("entity", "event"):
        panel = getattr(window, kind + "_editor", None)
        if panel:
            panel.dirty_changed.connect(
                lambda dirty, p=panel, k=kind: coordinator.author_task.drafts.changed(
                    getattr(p, "current_" + k + "_id", "")
                )
                if dirty
                else None
            )
    coordinator.creation_tags = lambda: list(
        window.app_coordinator.scope.scope.creation_tags
    )
    coordinator.submit_command = submit
    worker.command_finished.connect(
        coordinator.command_finished, Qt.ConnectionType.QueuedConnection
    )
    _connect_map_refresh(window)
    window.timeline.playhead_time_changed.connect(coordinator.view_changed)
    window.timeline.current_time_changed.connect(coordinator.view_changed)
    window.data_coordinator.lore_mutation_applied.connect(coordinator.invalidate)
    worker.initialized.connect(
        lambda _success: coordinator.stop(), Qt.ConnectionType.QueuedConnection
    )
    thread.finished.connect(coordinator.stop, Qt.ConnectionType.QueuedConnection)
    # Both run once closing is certain, so a cancelled close keeps access on.
    backup.cleanup_requested.connect(coordinator.stop)
    shutdown.cleanup_requested.connect(coordinator.stop)
    application = QApplication.instance()
    if application is not None:
        application.aboutToQuit.connect(coordinator.stop)

    access = AccessController(coordinator, window)
    indicator = LabelSizedToolButton(window.status_bar)
    indicator.setText("AI access on")
    indicator.setAccessibleName("AI access status and controls")
    menu = QMenu(indicator)
    menu.addAction("Turn off AI access", access.turn_off)
    menu.addAction("AI access settings", lambda: request_settings("integrations.mcp"))
    indicator.setMenu(menu)
    indicator.setPopupMode(LabelSizedToolButton.ToolButtonPopupMode.InstantPopup)
    indicator.hide()
    window.status_bar.addPermanentWidget(indicator)

    def theme() -> None:
        indicator.setStyleSheet(
            StyleHelper.get_action_role_style("quiet", "QToolButton")
        )

    connect_theme(indicator, theme)
    theme()

    def show_access(state: dict[str, Any]) -> None:
        indicator.setVisible(state["state"] in {"Starting", "Active"})

    access.changed.connect(show_access)
    show_access(access.snapshot())

    def attach(view: SettingsCenter) -> None:
        form = McpAccessWidget(view)
        clients = ClientSetupController(form.clients, access.snapshot)
        access.changed.connect(clients.render)
        access.changed.connect(form.render_state)
        view.add_page("kraken", "Integrations", form)
        form.policy_changed.connect(access.update)
        form.policy_changed.connect(lambda _policy: form.review.recheck())
        form.folder_chosen.connect(access.folder.choose)
        form.prepare_requested.connect(coordinator.prepare_semantic)
        form.review.requested.connect(coordinator.review)
        coordinator.review_result.connect(form.review.render_result)
        coordinator.proposal_added.connect(form.review.notify)
        form.render_state(access.snapshot())
        form.review.reload()

    settings.view_created.connect(attach)
    return coordinator


def _connect_map_refresh(window: Any) -> None:
    def show_map_changes(result: Any) -> None:
        # One batch may change shapes, layers and maps, also through undo.
        if result.success and result.data.get("changed_maps"):
            window.data_handler.reload_maps.emit()

    window.worker.command_finished.connect(
        show_map_changes, Qt.ConnectionType.QueuedConnection
    )


def _connect_media(window: Any, coordinator: McpCoordinator) -> None:
    def pick_images(payload: dict[str, Any]) -> None:
        from PySide6.QtWidgets import QFileDialog

        what = (
            "Select a map background, kept unchanged,"
            if payload.get("purpose") == "map_background"
            else "Select images"
        )
        dialog = QFileDialog(window, f"{what} for MCP client {payload['client']}")
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialog.setNameFilter("Images (*.png *.jpg *.jpeg *.webp)")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(
            lambda accepted: payload["queue"].start(
                payload["import_id"],
                [Path(p) for p in dialog.selectedFiles()] if accepted else [],
            )
        )
        dialog.open()

    coordinator.select_images.connect(pick_images)
