"""LongformManager - Handles longform document operations for MainWindow.

This module contains all longform document-related functionality extracted from
MainWindow to reduce its size and improve maintainability.
"""

import json
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import Q_ARG, QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QDialog, QMessageBox

from src.app.qt_invocation import invoke_queued
from src.commands.longform_commands import (
    AddLongformEntryCommand,
    DemoteLongformEntryCommand,
    MoveLongformEntryCommand,
    PromoteLongformEntryCommand,
    RemoveLongformEntryCommand,
)
from src.core.logging_config import get_logger
from src.core.longform_placement import LongformPlacement
from src.gui.ui_constants import COMPLETION_FEEDBACK_TIMEOUT_MS
from src.gui.widgets.auto_closing_message_box import AutoClosingMessageBox

if TYPE_CHECKING:
    from src.app.main_window import MainWindow

logger = get_logger(__name__)


class LongformManager(QObject):
    """Manages longform document operations for the MainWindow.

    This class encapsulates all functionality related to:
    - Loading longform sequences
    - Filtering longform content
    - Promoting/demoting/moving entries
    - Exporting longform documents to Markdown
    """

    export_vault_requested = Signal(str)

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize the LongformManager.

        Args:
            main_window: Reference to the MainWindow instance.

        """
        super().__init__(main_window)
        self.window = main_window
        self._closed = False
        self._revision = 0
        self._request_revision: int | None = None
        self._snapshot_revision: int | None = None
        self._pending_sequence: list | None = None
        self._load_in_flight = False
        self._dirty = True
        self._outline_moves_paused = False
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(100)
        self._reload_timer.timeout.connect(self._request_if_needed)
        editor = getattr(main_window, "longform_editor", None)
        if editor is not None:
            editor.show_membership_requested.connect(self.show_membership)
            editor.add_requested.connect(self.add_longform_entry)
            editor.remove_requested.connect(self.remove_longform_entry)

    @Slot()
    def show_membership(self) -> None:
        """Expose cached world snapshots without selecting an inspector target."""
        data = self.window.data_coordinator
        items = [
            (table, entry.id, entry.name)
            for table, entries in (
                ("entities", data.cached_entities),
                ("events", data.cached_events),
            )
            for entry in entries
        ]
        items.sort(key=lambda item: (item[2].casefold(), item[0], item[1]))
        self.window.longform_editor.membership.show_items(items)

    @Slot(str, str)
    def add_longform_entry(self, table: str, row_id: str) -> None:
        """Append an existing entry once, using authoritative worker metadata."""
        if table not in ("entities", "events"):
            return
        command = AddLongformEntryCommand(table, row_id, {}, {})
        self.window.command_requested.emit(command)
        self.window.longform_editor._hide_membership()
        self.window.status_bar.showMessage(
            "Adding content. Clear filters if it is hidden by the current filter.", 5000
        )

    @Slot(str, str, dict)
    def remove_longform_entry(self, table: str, row_id: str, old_meta: dict) -> None:
        """Remove document membership while retaining the world object."""
        self.window.command_requested.emit(
            RemoveLongformEntryCommand(table, row_id, old_meta)
        )

    def shutdown(self) -> None:
        """Cancel pending hydration and ignore results after window shutdown."""
        self._closed = True
        self._reload_timer.stop()
        self._pending_sequence = None

    def load_longform_sequence(self) -> None:
        """Explicitly refresh the active Longform sequence."""
        self._revision += 1
        self._dirty = True
        self._request_if_needed()

    def mark_dirty(self) -> None:
        """Invalidate Longform data and refresh only when its panel is active."""
        if self._closed:
            return
        self._revision += 1
        self._dirty = True
        if self._is_active():
            self._reload_timer.start()

    @Slot(str)
    def on_panel_activated(self, panel_id: str) -> None:
        """Render or load Longform content when its panel becomes active."""
        if self._closed or panel_id != "longform":
            return
        if (
            not self._dirty
            and self._pending_sequence is not None
            and self._snapshot_revision == self._revision
        ):
            self.window.longform_editor.load_sequence(self._pending_sequence)
            return
        self._reload_timer.start(0)

    def _request_if_needed(self) -> None:
        """Submit the latest Longform revision if it still needs hydration."""
        if self._load_in_flight or not self._dirty or not self._is_active():
            return
        # PySide6 cross-thread signal/slot type issues.
        filter_json = (
            json.dumps(self.window.longform_filter_config)
            if self.window.longform_filter_config
            else ""
        )

        self._load_in_flight = True
        self._request_revision = self._revision
        invoke_queued(
            self.window.worker,
            "load_longform_sequence",
            Q_ARG(str, "default"),
            Q_ARG(str, filter_json),
        )

    @Slot(list)
    def on_longform_sequence_loaded(self, sequence: list) -> None:
        """Handler for when longform sequence is loaded."""
        if self._closed:
            return
        request_revision = self._request_revision
        self._load_in_flight = False
        self._request_revision = None
        if request_revision is None:
            request_revision = self._revision
        self._pending_sequence = sequence
        self._snapshot_revision = request_revision
        if request_revision != self._revision:
            if self._is_active():
                self._reload_timer.start(0)
            return
        self._dirty = False
        self.window.data_coordinator.cached_longform_sequence = sequence
        if self._is_active():
            self.window.longform_editor.load_sequence(sequence)
        self._pause_outline_moves(bool(self.window.longform_filter_config))

    def on_command_finished_reload_longform(self) -> None:
        """Handler to reload longform sequence after command completion."""
        self.mark_dirty()

    def _is_active(self) -> bool:
        """Return whether Longform is the visible tab in its workspace zone."""
        if self._closed:
            return False
        workspace = self.window.workspace
        if "longform" not in workspace.panel_ids():
            return False
        zone = workspace.panel_zone("longform")
        return (
            workspace.zone_visible(zone) and workspace.active_panel(zone) == "longform"
        )

    def show_longform_filter_dialog(self) -> None:
        """Shows filter dialog for the Longform editor (independent state)."""
        from src.gui.dialogs.filter_dialog import FilterDialog

        dialog = FilterDialog(
            self.window,
            available_tags=self.window.data_coordinator.cached_tags,
            current_config=self.window.longform_filter_config,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply_filter(dialog.get_filter_config())

    def _apply_filter(self, config: dict) -> None:
        if not any(config.get(key) for key in ("include", "exclude", "object_type")):
            config = {}
        self._pause_outline_moves(True)
        self.window.longform_filter_config = config
        logger.info("Applying Longform filter: %s", config)
        self.load_longform_sequence()

    def _pause_outline_moves(self, paused: bool) -> None:
        self._outline_moves_paused = paused
        self.window.longform_editor.outline.set_moves_paused(paused)

    @Slot()
    def clear_longform_filter(self) -> None:
        """Clears the longform filter and reloads the longform view."""
        self._apply_filter({})

    def promote_longform_entry(self, table: str, row_id: str, old_meta: dict) -> None:
        """Promotes a longform entry by reducing its depth.

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the item to promote.
            old_meta: Previous longform metadata for undo.

        """
        if self._outline_moves_paused:
            return
        cmd = PromoteLongformEntryCommand(table, row_id, old_meta)
        self.window.command_requested.emit(cmd)

    def demote_longform_entry(self, table: str, row_id: str, old_meta: dict) -> None:
        """Demotes a longform entry by increasing its depth.

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the item to demote.
            old_meta: Previous longform metadata for undo.

        """
        if self._outline_moves_paused:
            return
        cmd = DemoteLongformEntryCommand(table, row_id, old_meta)
        self.window.command_requested.emit(cmd)

    def move_longform_entry(
        self, table: str, row_id: str, old_meta: dict, placement: LongformPlacement
    ) -> None:
        """Submit the outline's relative placement for worker validation."""
        if self._outline_moves_paused:
            return
        command = MoveLongformEntryCommand(
            table, row_id, old_meta, {}, placement=placement
        )
        self.window.command_requested.emit(command)

    def delete_longform_item(self, table: str, row_id: str) -> None:
        """Delete an item completely (Event or Entity).

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the item to delete.

        """
        if table not in ("events", "entities"):
            logger.error(f"Unknown table type for deletion: {table}")
            return
        kind = "event" if table == "events" else "entity"
        answer = QMessageBox.warning(
            self.window,
            "Delete from world",
            f"Delete this {kind} from the entire world, including its connections "
            "and membership in all documents?\n\n"
            "To keep the world entry, choose Remove from document instead. "
            "World deletion can be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        navigation = self.window.navigation_coordinator
        if (navigation.selected_type, navigation.selected_id) == (kind, row_id):
            editor = (
                self.window.event_editor
                if kind == "event"
                else self.window.entity_editor
            )
            if not self.window.editor_coordinator.check_unsaved_changes(editor):
                return
        self.window.editor_coordinator.on_item_delete_requested(kind, row_id)

    def move_up_longform_entry(self, table: str, row_id: str, old_meta: dict) -> None:
        """Move before the previous sibling in the visible full outline."""
        self._move_relative(table, row_id, old_meta, "before")

    def move_down_longform_entry(self, table: str, row_id: str, old_meta: dict) -> None:
        """Move after the next sibling in the visible full outline."""
        self._move_relative(table, row_id, old_meta, "after")

    def _move_relative(
        self, table: str, row_id: str, old_meta: dict, mode: Literal["before", "after"]
    ) -> None:
        if self._outline_moves_paused:
            return
        parent = old_meta.get("parent_id")
        siblings = [
            (item["table"], item["id"])
            for item in self.window.data_coordinator.cached_longform_sequence
            if item["meta"].get("parent_id") == parent
        ]
        try:
            index = siblings.index((table, row_id))
        except ValueError:
            return
        target_index = index + (-1 if mode == "before" else 1)
        if 0 <= target_index < len(siblings):
            target_table, target_id = siblings[target_index]
            self.move_longform_entry(
                table,
                row_id,
                old_meta,
                {
                    "mode": mode,
                    "target_table": target_table,
                    "target_id": target_id,
                    "target_parent_id": parent,
                    "adjacent": True,
                },
            )

    def export_longform_document(self) -> None:
        """Open the shared publishing workflow with Markdown selected."""
        self.window.import_coordinator.transfer_coordinator().show(
            tab=1, format_key="markdown"
        )

    def export_as_vault(self) -> None:
        """Open the shared note export workflow."""
        self.window.import_coordinator.transfer_coordinator().show(
            tab=1, format_key="notes"
        )

    @Slot(dict)
    def on_vault_export_finished(self, result: dict[str, object]) -> None:
        """Present the result of a worker-thread vault export.

        Args:
            result: Serializable export-result snapshot from ``DatabaseWorker``.

        """
        files_created_value = result.get("files_created", 0)
        files_created = (
            int(files_created_value)
            if isinstance(files_created_value, (int, float, str))
            else 0
        )
        output_dir = str(result.get("output_dir", ""))
        errors_value = result.get("errors", [])
        errors = (
            [str(error) for error in errors_value]
            if isinstance(errors_value, list)
            else []
        )
        if bool(result.get("success", False)):
            message = f"Exported {files_created} files to {output_dir}"
            self.window.status_bar.showMessage(message, COMPLETION_FEEDBACK_TIMEOUT_MS)
            AutoClosingMessageBox.notify(self.window, "Exported", message)
            logger.info("Vault export complete: %d files", files_created)
            return
        error_summary = "; ".join(errors[:3]) or "Unknown export error"
        message = f"Export completed with errors: {error_summary}"
        self.window.status_bar.showMessage(message, 5000)
        QMessageBox.critical(
            self.window,
            "Obsidian Export Failed",
            f"Vault export failed: {error_summary}",
        )
        logger.warning("Vault export errors: %s", errors)
