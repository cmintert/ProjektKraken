"""Compose optional MCP through narrow feature seams, outside shell facades."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEvent, QObject, QSettings, Qt
from PySide6.QtWidgets import QApplication, QMenu

from src.app.coordinators.mcp_client_setup import ClientSetupController
from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.app.coordinators.mcp_preferences import SharingPreferences
from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.utils.settings_navigation import request_settings
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.standard_buttons import LabelSizedToolButton
from src.services.mcp_media import discard_abandoned_uploads

if TYPE_CHECKING:
    from src.app.coordinators.settings_coordinator import SettingsCoordinator
    from src.app.main_window import MainWindow
    from src.gui.widgets.settings_center import SettingsCenter


class _CloseAccess(QObject):
    """Revoke on a close attempt before database shutdown can begin."""

    def __init__(self, coordinator: McpCoordinator) -> None:
        super().__init__(coordinator)
        self.coordinator = coordinator

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Never intercept or change the ordinary draft/close decisions."""
        if event.type() == QEvent.Type.Close:
            self.coordinator.stop()
        return False


def compose_mcp(window: MainWindow, settings: SettingsCoordinator) -> McpCoordinator:
    """Supply only world snapshots, DB providers and existing Qt thread ownership."""
    worker = window.worker

    def context() -> dict[str, str]:
        world = window.current_world
        return {
            "world_id": str(world.id) if world else "",
            "world_name": world.name if world else "No world loaded",
            "database": (
                str(window.db_path)
                if world and window.worker_manager.database_initialized is True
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
    discard_abandoned_uploads()

    def submit(command: Any, keys: list[str]) -> bool:
        for kind in ("entity", "event"):
            editor = getattr(window, kind + "_editor", None)
            if (
                editor
                and getattr(editor, "current_" + kind + "_id", None) in keys
                and editor.has_unsaved_changes()
            ):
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
    window.timeline.playhead_time_changed.connect(coordinator.view_changed)
    window.timeline.current_time_changed.connect(coordinator.view_changed)
    window.data_coordinator.lore_mutation_applied.connect(coordinator.invalidate)
    close_filter = _CloseAccess(coordinator)
    window.installEventFilter(close_filter)
    worker.initialized.connect(
        lambda _success: coordinator.stop(), Qt.ConnectionType.QueuedConnection
    )
    thread.finished.connect(coordinator.stop, Qt.ConnectionType.QueuedConnection)
    window.backup_coordinator.cleanup_requested.connect(coordinator.stop)
    application = QApplication.instance()
    if application is not None:
        application.aboutToQuit.connect(coordinator.stop)

    indicator = LabelSizedToolButton(window.status_bar)
    indicator.setText("MCP sharing on")
    indicator.setAccessibleName("Local MCP sharing status and stop control")
    menu = QMenu(indicator)
    menu.addAction("Stop sharing", coordinator.stop_sharing)
    menu.addAction(
        "Local AI access settings", lambda: request_settings("integrations.mcp")
    )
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
        authors = state["authors"].values()
        pending = sum(bool(grant["pending"]) for grant in authors)
        direct = sum(grant["mode"] == "direct" for grant in authors)
        label = "MCP sharing on"
        if pending:
            label += f" · {pending} permission request(s)"
        if direct:
            label += f" · {direct} direct"
        indicator.setText(label)
        indicator.setVisible(state["state"] in {"Starting", "Active"})

    coordinator.changed.connect(show_access)

    def attach(view: SettingsCenter) -> None:
        form = McpAccessWidget(view)
        clients = ClientSetupController(form.clients, coordinator.snapshot)
        coordinator.changed.connect(clients.render)
        view.add_page("kraken", "Integrations", form)
        preferences = SharingPreferences(form)
        form.decision.connect(coordinator.authorize)
        form.inbox_requested.connect(coordinator.inboxes.choose)
        form.review.requested.connect(coordinator.review)
        coordinator.review_result.connect(form.review.render_result)
        coordinator.proposal_added.connect(form.review.notify)
        form.enable_requested.connect(coordinator.enable)
        form.scopes_requested.connect(coordinator.set_scopes)
        form.prepare_requested.connect(coordinator.prepare_semantic)
        form.stop_requested.connect(coordinator.stop_sharing)
        coordinator.changed.connect(preferences.render)
        preferences.render(coordinator.snapshot())
        form.review.reload()

    settings.view_created.connect(attach)
    return coordinator


def _connect_media(window: Any, coordinator: McpCoordinator) -> None:
    def pick_images(payload: dict[str, Any]) -> None:
        from PySide6.QtWidgets import QFileDialog

        dialog = QFileDialog(
            window, "Select images for MCP client " + payload["client"]
        )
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
