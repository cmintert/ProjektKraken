"""Editor Coordinator Module.

Manages all editor-related operations extracted from MainWindow:
- CRUD operations for events, entities, and relations
- Unsaved changes prompts and dirty state tracking
- Inline creation from map widgets
- Toast notifications for drag-drop relations
"""

import logging
from copy import deepcopy
from typing import TYPE_CHECKING, Dict, List, Optional

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox, QWidget

from src.app.coordinators.base_coordinator import BaseCoordinator
from src.commands.base_command import BaseCommand, CommandResult
from src.commands.chronology_commands import ApplyChronologyCommand
from src.commands.composite_command import CompositeCommand
from src.commands.entity_commands import (
    CreateEntityCommand,
    DeleteEntityCommand,
    UpdateEntityCommand,
)
from src.commands.event_commands import (
    CreateEventCommand,
    DeleteEventCommand,
    UpdateEventCommand,
)
from src.commands.marker_commands import CreateMarkerCommand
from src.commands.relation_commands import (
    AddRelationCommand,
    RemoveRelationCommand,
    UpdateRelationCommand,
)
from src.commands.temporal_entity_edit_command import TemporalEntityEditCommand
from src.commands.wiki_commands import ProcessWikiLinksCommand
from src.core.command import parse_lore_mutation_effects
from src.core.map import Map
from src.core.operation_trace import event as trace_event
from src.core.temporal_entity_checkpoint import parse_temporal_entity_checkpoint
from src.gui.dialogs.entity_creation_dialog import EntityCreationDialog
from src.services.marker_icon_catalog import MarkerIconCatalog

if TYPE_CHECKING:
    from src.app.main_window import MainWindow
    from src.gui.widgets.entity_editor import EntityEditorWidget
    from src.gui.widgets.event_editor import EventEditorWidget

logger = logging.getLogger(__name__)


class EditorCoordinator(BaseCoordinator):
    """Coordinates editor CRUD operations and relation management.

    Handles:
    - Creating, updating, and deleting events and entities
    - Adding, removing, and updating relations
    - Unsaved changes prompts
    - Editor dirty state tracking (panel title asterisk)
    - Inline creation from map widgets
    - Toast notifications for relation creation
    """

    command_requested = Signal(object)
    editor_save_finished = Signal(str, str, int, bool)
    # Type, ID and revision (None when nothing was sent) of a prompted save.
    prompted_save_requested = Signal(str, str, object)
    relation_authoring_finished = Signal(dict)

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize the editor coordinator.

        Args:
            main_window: The main window instance.

        """
        super().__init__(main_window)
        self.auto_create_relations = False
        self._last_drag_drop_command_id: Optional[int] = None
        self._pending_temporal_command_id: str | None = None
        self._pending_temporal_revision: int | None = None
        self._pending_temporal_generation: int | None = None
        self._pending_temporal_entity_id: str | None = None
        self._pending_temporal_time: float | None = None
        self._pending_editor_saves: dict[str, tuple[str, str, int, int, dict]] = {}
        self._pending_relation_requests: dict[str, str] = {}
        self._lifecycle_draft: tuple[tuple[str, str], str, dict] | None = None

    @Slot(list)
    def apply_chronology(self, operations: list[dict]) -> None:
        """Send an atomic chronology edit through the command pipeline."""
        self.command_requested.emit(ApplyChronologyCommand(operations))

    @Slot(dict)
    def update_temporal_entity(self, request: dict) -> None:
        """Turn an editor's field-level intent into one undoable command."""
        revision = request.get("__editor_revision")
        generation = request.get("__editor_generation")
        command = TemporalEntityEditCommand(
            request["entity_id"],
            request["lore_time"],
            request["expected"],
            request["patches"],
            request.get("metadata"),
            request.get("expected_metadata"),
            request.get("__save_origin", "unknown"),
        )
        commands: list[BaseCommand] = [command]
        for patch in request["patches"]:
            if (
                patch["field"] == "description"
                and patch.get("scope", "source") in {"source", "baseline"}
                and request["expected"]["description_source"]["kind"] == "baseline"
            ):
                self._append_wiki_cmd_if_enabled(
                    commands, request["entity_id"], patch["value"]
                )
                break
        outgoing: BaseCommand = (
            CompositeCommand(commands, description="Edit entity state")
            if len(commands) > 1
            else command
        )
        self._pending_temporal_command_id = outgoing.command_id
        self._pending_temporal_revision = revision
        self._pending_temporal_generation = generation
        self._pending_temporal_entity_id = request["entity_id"]
        self._pending_temporal_time = request["lore_time"]
        self.command_requested.emit(outgoing)

    @Slot(object)
    def on_temporal_command_result(self, result: CommandResult) -> None:
        """Acknowledge editor saves by command ID and refresh temporal state."""
        command_id = str(result.data.get("command_id", ""))
        pending = self._pending_editor_saves.pop(command_id, None)
        if pending is not None:
            item_type, item_id, save_revision, generation, snapshot = pending
            if item_type == "event":
                event_editor = self.main_window.event_editor
                if (
                    event_editor.current_event_id == item_id
                    and event_editor.draft_generation == generation
                ):
                    if result.success:
                        effects = (
                            parse_lore_mutation_effects(result.data.get("lore_effects"))
                            or []
                        )
                        accepted = next(
                            (
                                effect["snapshot"]
                                for effect in reversed(effects)
                                if effect["object_type"] == "event"
                                and effect["object_id"] == item_id
                                and effect["snapshot"] is not None
                            ),
                            snapshot,
                        )
                        event_editor.mark_temporal_saved(accepted)
                    complete = event_editor.finish_save(
                        save_revision,
                        result.success,
                        cancelled=bool(result.data.get("cancelled", False)),
                    )
                    self.editor_save_finished.emit(
                        item_type,
                        item_id,
                        save_revision,
                        result.success and complete,
                    )
            else:
                entity_editor = self.main_window.entity_editor
                if (
                    entity_editor.current_entity_id == item_id
                    and entity_editor.draft_generation == generation
                ):
                    if result.success:
                        entity_editor.acknowledge_saved_snapshot(snapshot)
                    complete = entity_editor.finish_save(save_revision, result.success)
                    self.editor_save_finished.emit(
                        item_type,
                        item_id,
                        save_revision,
                        result.success and complete,
                    )
        state = result.data.get("command_state", {})
        serialized = state.get("data", {}) if isinstance(state, dict) else {}
        children = (
            serialized.get("commands", []) if isinstance(serialized, dict) else []
        )
        is_temporal_undo_redo = result.command_name.startswith(("Undo_", "Redo_")) and (
            result.command_name.endswith("TemporalEntityEditCommand")
            or any(
                child.get("type") == "TemporalEntityEditCommand" for child in children
            )
        )
        if is_temporal_undo_redo and result.success:
            entity_id = self.main_window.entity_editor.current_entity_id
            if entity_id:
                self.main_window.data_coordinator.load_entity_details(entity_id)
            return
        if command_id != self._pending_temporal_command_id:
            if self._is_temporal_result(result):
                self._log_temporal_ack(result, "stale", "command_mismatch")
            return
        self._pending_temporal_command_id = None
        temporal_revision = self._pending_temporal_revision
        temporal_generation = self._pending_temporal_generation
        entity_id = self._pending_temporal_entity_id
        lore_time = self._pending_temporal_time
        self._pending_temporal_revision = None
        self._pending_temporal_generation = None
        self._pending_temporal_entity_id = None
        self._pending_temporal_time = None
        temporal_editor = self.main_window.entity_editor
        mismatch = next(
            (
                reason
                for reason, differs in (
                    ("entity_mismatch", temporal_editor.current_entity_id != entity_id),
                    (
                        "generation_mismatch",
                        temporal_editor.draft_generation != temporal_generation,
                    ),
                    ("time_mismatch", temporal_editor._temporal_time != lore_time),
                    (
                        "revision_mismatch",
                        temporal_editor._pending_save_revision != temporal_revision,
                    ),
                )
                if differs
            ),
            None,
        )
        if mismatch:
            self._log_temporal_ack(result, "stale", mismatch)
            return
        checkpoint = (
            parse_temporal_entity_checkpoint(
                result.data.get("temporal_entity_checkpoint"), entity_id, lore_time
            )
            if result.success and entity_id is not None and lore_time is not None
            else None
        )
        acknowledged = temporal_editor.finish_temporal_save(result.success, checkpoint)
        self._log_temporal_ack(
            result,
            "accepted"
            if acknowledged
            else "rejected"
            if not result.success
            else "invalid",
            "none"
            if acknowledged
            else "command_rejected"
            if not result.success
            else "missing_or_invalid_checkpoint",
        )
        if temporal_revision is not None and entity_id is not None:
            self.editor_save_finished.emit(
                "entity",
                entity_id,
                temporal_revision,
                acknowledged and not temporal_editor.has_unsaved_changes(),
            )
        if acknowledged:
            self.main_window.time_coordinator.on_temporal_save_completed()
        else:
            self.main_window.time_coordinator.on_temporal_save_failed()

    @staticmethod
    def _is_temporal_result(result: CommandResult) -> bool:
        """Limit stale-ack diagnostics to temporal save responses."""
        diagnostic = result.data.get("diagnostic")
        state = result.data.get("command_state")
        serialized = state.get("data") if isinstance(state, dict) else None
        children = serialized.get("commands") if isinstance(serialized, dict) else None
        return any(
            (
                (
                    isinstance(diagnostic, dict)
                    and diagnostic.get("kind") == "temporal_save"
                ),
                result.command_name == "TemporalEntityEditCommand",
                "temporal_entity_checkpoint" in result.data,
                isinstance(children, list)
                and any(
                    isinstance(child, dict)
                    and child.get("type") == "TemporalEntityEditCommand"
                    for child in children
                ),
            )
        )

    @staticmethod
    def _log_temporal_ack(result: CommandResult, outcome: str, reason: str) -> None:
        """Record acknowledgement outcome using the worker's operation ID."""
        trace = result.data.get("operation_trace")
        if isinstance(trace, dict):
            trace_event(trace, "temporal_ack", outcome=outcome, reason=reason)

    # ------------------------------------------------------------------
    # Create Operations
    # ------------------------------------------------------------------

    def _create_event_command(self, data: dict) -> CreateEventCommand:
        context = getattr(
            getattr(self.main_window, "app_coordinator", None),
            "context_tags",
            None,
        )
        return (
            context.create_event_command(data) if context else CreateEventCommand(data)
        )

    def _create_entity_command(self, data: dict) -> CreateEntityCommand:
        context = getattr(
            getattr(self.main_window, "app_coordinator", None),
            "context_tags",
            None,
        )
        return (
            context.create_entity_command(data)
            if context
            else CreateEntityCommand(data)
        )

    def create_event(self) -> None:
        """Creates a new event by prompting for a name and emitting a command."""
        if not self.check_unsaved_changes(self.main_window.event_editor):
            return

        name, ok = QInputDialog.getText(self.main_window, "New Event", "Event Name:")
        if not ok or not name.strip():
            return

        lore_date = float(self.main_window.timeline.get_playhead_time())
        cmd = self._create_event_command({"name": name.strip(), "lore_date": lore_date})
        self.command_requested.emit(cmd)

    @Slot(str, str, str)
    def create_lifecycle_event(self, entity_id: str, key: str, suggested: str) -> None:
        """Dispatch Event creation and its historical link as one command."""
        from src.commands.lifecycle_command import CreateLifecycleEventCommand
        from src.gui.dialogs.lifecycle_event_dialog import LifecycleEventDialog

        dialog = LifecycleEventDialog(
            suggested,
            getattr(self.main_window, "calendar_converter", None),
            self.main_window,
        )
        draft_key = (entity_id, key)
        if self._lifecycle_draft is not None and self._lifecycle_draft[0] == draft_key:
            dialog.restore_input(self._lifecycle_draft[2])
        if dialog.exec() != QDialog.DialogCode.Accepted:
            dialog.deleteLater()
            return
        event = self._create_event_command(dialog.event_data)
        event.select_after_create = False
        relation = AddRelationCommand(event.event.id, entity_id, key)
        command = CreateLifecycleEventCommand([event, relation], "Add historical event")
        command.command_id = event.command_id
        self._lifecycle_draft = (draft_key, command.command_id, dialog.event_data)
        dialog.deleteLater()
        self.command_requested.emit(command)

    @Slot(str, str)
    def link_lifecycle_event(self, entity_id: str, entity_type: str) -> None:
        """Choose a semantic association and then search for an existing Event."""
        from src.core.lifecycle import additional_lifecycle_options, lifecycle_options

        options = (
            ("involved", "Ordinary association"),
            *lifecycle_options(entity_type),
            *additional_lifecycle_options(entity_type),
        )
        labels = {label: key for key, label in options}
        label, accepted = QInputDialog.getItem(
            self.main_window,
            "Link existing event",
            "Association",
            list(labels),
            0,
            False,
        )
        if accepted:
            self._pick_lifecycle_event({"entity_id": entity_id, "key": labels[label]})

    @Slot(str, str, dict)
    def change_lifecycle_association(
        self, entity_id: str, operation: str, row: dict
    ) -> None:
        """Apply changes to the specific authored relation selected on the card."""
        from src.commands.lifecycle_command import ChangeLifecycleAssociationCommand

        intent = {
            "entity_id": entity_id,
            "key": row["rel_type"],
            "relation_id": row["id"],
            "expected": {
                key: row[key]
                for key in (
                    "id",
                    "source_id",
                    "target_id",
                    "rel_type",
                    "attributes",
                    "created_at",
                )
            },
        }
        if operation == "replace":
            self._pick_lifecycle_event(intent)
        else:
            self.command_requested.emit(ChangeLifecycleAssociationCommand(intent))

    def _pick_lifecycle_event(self, intent: dict) -> None:
        from src.commands.lifecycle_command import ChangeLifecycleAssociationCommand
        from src.gui.widgets.wiki_link_authoring import EntryLinkPicker

        anchor = self.main_window.entity_editor.linked_events_section.picker_anchor()
        items = [
            (event.id, event.name, "event")
            for event in self.main_window.data_coordinator.cached_events
        ]
        picker = EntryLinkPicker(anchor, items, "")
        picker.chosen.connect(
            lambda identity: self.command_requested.emit(
                ChangeLifecycleAssociationCommand({**intent, "event_id": identity})
            )
        )
        picker.chosen.connect(picker.deleteLater)
        picker.cancelled.connect(picker.deleteLater)
        picker.move(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        picker.show()
        picker.search.setFocus()

    def create_entity(self) -> None:
        """Capture a deliberate name/type choice and emit an undoable command."""
        data_coordinator = getattr(self.main_window, "data_coordinator", None)
        entity_types = data_coordinator.cached_entity_types if data_coordinator else []
        dialog = EntityCreationDialog(self.main_window, entity_types)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name, entity_type = dialog.name(), dialog.entity_type()
        if not name or not entity_type:
            return

        navigation = self.main_window.navigation_coordinator
        editors: list[EventEditorWidget | EntityEditorWidget] = []
        if navigation.selected_type == "event":
            editors.append(self.main_window.event_editor)
        editors.append(self.main_window.entity_editor)
        editors_to_discard: list[EventEditorWidget | EntityEditorWidget] = []
        for editor in editors:
            was_dirty = editor.has_unsaved_changes()
            if not self.check_unsaved_changes(editor):
                return
            if was_dirty:
                editors_to_discard.append(editor)
        for editor in editors_to_discard:
            editor.set_dirty(False)
            editor._on_discard()

        cmd = self._create_entity_command({"name": name, "type": entity_type})
        self.command_requested.emit(cmd)

    # ------------------------------------------------------------------
    # Delete Operations
    # ------------------------------------------------------------------

    def delete_event(self, event_id: str) -> None:
        """Deletes an event by emitting a delete command.

        Args:
            event_id: The ID of the event to delete.

        """
        app = getattr(self.main_window, "app_coordinator", None)
        guard = getattr(app, "map_edits", None)
        if guard is not None and guard.protects_object(event_id):
            guard.request_transition(
                "delete this event", lambda: self._delete_event_accepted(event_id)
            )
            return
        self._delete_event_accepted(event_id)

    def _delete_event_accepted(self, event_id: str) -> None:
        """Delete after resolving any map edit for the event."""
        cmd = DeleteEventCommand(event_id, review_links=True)
        self.command_requested.emit(cmd)

    def delete_entity(self, entity_id: str) -> None:
        """Delete an entity, warning if it has raster layer references.

        Checks the in-memory ``maps_data`` for any raster layer mappings
        that reference *entity_id*.  If found, shows a warning dialog with
        three options: remove references and delete, delete anyway, or cancel.

        Args:
            entity_id: The ID of the entity to delete.

        """
        app = getattr(self.main_window, "app_coordinator", None)
        guard = getattr(app, "map_edits", None)
        if guard is not None and guard.protects_object(entity_id):
            guard.request_transition(
                "delete this entity", lambda: self._delete_entity_accepted(entity_id)
            )
            return
        self._delete_entity_accepted(entity_id)

    def _delete_entity_accepted(self, entity_id: str) -> None:
        """Retain existing raster-reference decisions after map protection."""
        from src.commands.raster_commands import SetRasterMappingCommand
        from src.gui.dialogs.raster_orphan_warning_dialog import (
            RasterOrphanWarningDialog,
        )
        from src.gui.widgets.map.raster_mapping import check_entity_raster_refs

        maps_data: List[Map] = []
        try:
            maps_data = self.main_window.map_handler._map_widget.maps_data or []
        except AttributeError:
            pass

        refs = check_entity_raster_refs(entity_id, maps_data)
        commands: list[BaseCommand] = []

        if refs:
            map_names: Dict[str, str] = {
                m.id: getattr(m, "name", m.id) for m in maps_data
            }
            dlg = RasterOrphanWarningDialog(
                entity_name=entity_id,
                refs=refs,
                map_names=map_names,
                parent=self.main_window,
            )
            dlg.exec()

            if dlg.result_action == "cancel":
                return

            if dlg.result_action == "remove_and_delete":
                processed_nodes: set = set()
                for ref in refs:
                    if ref.node_id in processed_nodes:
                        continue
                    processed_nodes.add(ref.node_id)
                    map_obj = next((m for m in maps_data if m.id == ref.map_id), None)
                    if map_obj is None:
                        continue
                    raster_layers = (map_obj.attributes or {}).get("raster_layers", [])
                    layer = next(
                        (
                            la
                            for la in raster_layers
                            if la.get("node_id") == ref.node_id
                        ),
                        None,
                    )
                    if layer is None:
                        continue
                    old_vem = layer.get("value_entity_map", {})
                    new_vem = {
                        "mode": old_vem.get("mode", "exact")
                        if isinstance(old_vem, dict)
                        else "exact",
                        "mappings": [
                            m
                            for m in (
                                old_vem.get("mappings", [])
                                if isinstance(old_vem, dict)
                                else []
                            )
                            if m.get("entity_id") != entity_id
                        ],
                    }
                    raster_cmd = SetRasterMappingCommand(
                        map_id=ref.map_id,
                        node_id=ref.node_id,
                        new_mapping=new_vem,
                        old_mapping=old_vem if isinstance(old_vem, dict) else {},
                    )
                    commands.append(raster_cmd)

        delete_cmd = DeleteEntityCommand(entity_id)
        if commands:
            commands.append(delete_cmd)
            self.command_requested.emit(
                CompositeCommand(commands, "Delete entity and remove raster references")
            )
        else:
            self.command_requested.emit(delete_cmd)

    @Slot(str, str)
    def on_item_delete_requested(self, item_type: str, item_id: str) -> None:
        """Routes deletion request to the appropriate delete method.

        Args:
            item_type: Type of item ("event" or "entity").
            item_id: ID of the item to delete.

        """
        if item_type == "event":
            self.delete_event(item_id)
        elif item_type == "entity":
            self.delete_entity(item_id)

    # ------------------------------------------------------------------
    # Update Operations
    # ------------------------------------------------------------------

    def update_event(self, event_data: dict) -> None:
        """Updates an event with the provided data.

        Automatically creates a CompositeCommand with wiki link processing
        if the data includes a description field.

        Args:
            event_data: Dictionary containing event data including 'id'.

        """
        event_data = dict(event_data)
        revision = event_data.pop("__editor_revision", None)
        generation = event_data.pop("__editor_generation", None)
        event_id = event_data.get("id")
        logger.info(
            f"[EditorCoordinator] update_event: id={event_id}, "
            f"name='{event_data.get('name', '?')}'"
        )
        if not event_id:
            logger.error("[EditorCoordinator] update_event aborted - no ID")
            return

        cmds: list[BaseCommand] = []
        cmds.append(UpdateEventCommand(event_id, event_data))

        if "description" in event_data:
            self._append_wiki_cmd_if_enabled(cmds, event_id, event_data["description"])

        if len(cmds) > 1:
            desc = f"Update Event '{event_data.get('name', '?')}'"
            command: BaseCommand = CompositeCommand(cmds, description=desc)
            logger.debug("[EditorCoordinator] Emitting CompositeCommand (Update+Wiki)")
        else:
            command = cmds[0]
            logger.debug(f"[EditorCoordinator] Emitting {command.__class__.__name__}")

        if revision is not None and generation is not None:
            self._pending_editor_saves[command.command_id] = (
                "event",
                event_id,
                revision,
                generation,
                deepcopy(event_data),
            )
        self.command_requested.emit(command)

    def update_entity(self, entity_data: dict) -> None:
        """Updates an entity with the provided data.

        Automatically creates a CompositeCommand with wiki link processing
        if the data includes a description field.

        Args:
            entity_data: Dictionary containing entity data including 'id'.

        """
        entity_data = dict(entity_data)
        revision = entity_data.pop("__editor_revision", None)
        generation = entity_data.pop("__editor_generation", None)
        entity_id = entity_data.get("id")
        logger.info(
            f"[EditorCoordinator] update_entity: id={entity_id}, "
            f"name='{entity_data.get('name', '?')}'"
        )
        if not entity_id:
            logger.error("[EditorCoordinator] update_entity aborted - no ID")
            return

        cmds: list[BaseCommand] = []
        cmds.append(UpdateEntityCommand(entity_id, entity_data))

        if "description" in entity_data:
            self._append_wiki_cmd_if_enabled(
                cmds, entity_id, entity_data["description"]
            )

        if len(cmds) > 1:
            desc = f"Update Entity '{entity_data.get('name', '?')}'"
            command: BaseCommand = CompositeCommand(cmds, description=desc)
            logger.debug("[EditorCoordinator] Emitting CompositeCommand (Update+Wiki)")
        else:
            command = cmds[0]
            logger.debug(f"[EditorCoordinator] Emitting {command.__class__.__name__}")

        if revision is not None and generation is not None:
            self._pending_editor_saves[command.command_id] = (
                "entity",
                entity_id,
                revision,
                generation,
                deepcopy(entity_data),
            )
        self.command_requested.emit(command)

    def _append_wiki_cmd_if_enabled(
        self, cmds: list[BaseCommand], source_id: str, description: str
    ) -> None:
        """Appends ProcessWikiLinksCommand to cmds if auto-relation is enabled."""
        if getattr(self, "auto_create_relations", False):
            cmds.append(ProcessWikiLinksCommand(source_id, description or ""))

    # ------------------------------------------------------------------
    # Relation Operations
    # ------------------------------------------------------------------

    def add_relation(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        attributes: Optional[dict] = None,
        bidirectional: bool = False,
    ) -> None:
        """Adds a relation between entities.

        Args:
            source_id: The ID of the source entity.
            target_id: The ID of the target entity.
            rel_type: The type of relation.
            attributes: Optional attributes for the relation.
            bidirectional: Whether the relation is bidirectional.

        """
        cmd = AddRelationCommand(
            source_id,
            target_id,
            rel_type,
            attributes=attributes,
            bidirectional=bidirectional,
        )

        # Track for toast notification
        self._last_drag_drop_command_id = id(cmd)

        self.command_requested.emit(cmd)

    def remove_relation(self, rel_id: str) -> None:
        """Removes a relation by its ID.

        Args:
            rel_id: The ID of the relation to remove.

        """
        cmd = RemoveRelationCommand(rel_id)
        self.command_requested.emit(cmd)

    def update_relation(
        self,
        rel_id: str,
        target_id: str,
        rel_type: str,
        attributes: Optional[dict] = None,
    ) -> None:
        """Updates an existing relation.

        Args:
            rel_id: The ID of the relation to update.
            target_id: The new target entity ID.
            rel_type: The new relation type.
            attributes: Optional new attributes.

        """
        cmd = UpdateRelationCommand(rel_id, target_id, rel_type, attributes=attributes)
        self.command_requested.emit(cmd)

    # ------------------------------------------------------------------
    # Editor State Management
    # ------------------------------------------------------------------

    def check_unsaved_changes(self, editor: QWidget) -> bool:
        """Checks if the editor has unsaved changes and prompts the user.

        Args:
            editor: The editor widget to check.

        Returns:
            True if safe to proceed (Discarded or Clean). False if the
            user cancelled or an asynchronous save has not been acknowledged.

        """
        authoring = getattr(editor, "relation_authoring", None)
        if authoring is not None and not authoring.prepare_to_leave():
            return False
        if (
            not hasattr(editor, "has_unsaved_changes")
            or not editor.has_unsaved_changes()
        ):
            return True

        # Determine readable name
        editor_name = "Item"
        if editor == self.main_window.event_editor:
            editor_name = "Event"
        elif editor == self.main_window.entity_editor:
            editor_name = "Entity"

        reply = QMessageBox.warning(
            self.main_window,
            "Unsaved Changes",
            f"You have unsaved changes in the {editor_name} Editor.\n"
            "Do you want to save them before proceeding?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )

        if reply == QMessageBox.StandardButton.Save:
            temporal = getattr(editor, "temporal_widget", None)
            if temporal is not None and not temporal.commit_drafts():
                return False
            if hasattr(editor, "_on_save"):
                editor._on_save()
                self._announce_prompted_save(editor)
            return False
        elif reply == QMessageBox.StandardButton.Discard:
            return True
        else:  # Cancel
            return False

    def _announce_prompted_save(self, editor: QWidget) -> None:
        """Identify the save so a waiting transition can match its result."""
        if editor is self.main_window.event_editor:
            item_type, item_id = "event", self.main_window.event_editor.current_event_id
        else:
            item_type = "entity"
            item_id = self.main_window.entity_editor.current_entity_id
        revision = getattr(editor, "_pending_save_revision", None)
        self.prompted_save_requested.emit(item_type, item_id or "", revision)

    def on_editor_dirty_changed(self, editor: QWidget, dirty: bool) -> None:
        """Update the editor panel title with an asterisk if dirty.

        Args:
            editor: The editor widget that changed state.
            dirty: True if editor has unsaved changes.

        """
        panel_id = None
        base_title = ""

        if editor == self.main_window.event_editor:
            panel_id = "event"
            base_title = "Event"
        elif editor == self.main_window.entity_editor:
            panel_id = "entity"
            base_title = "Entity"

        if panel_id:
            new_title = base_title + (" *" if dirty else "")
            self.main_window.workspace.set_panel_title(panel_id, new_title)

    # ------------------------------------------------------------------
    # Timeline / Map Integration
    # ------------------------------------------------------------------

    @Slot(str, float)
    def on_event_date_changed(self, event_id: str, new_lore_date: float) -> None:
        """Handles event date changes from timeline dragging.

        Args:
            event_id: The ID of the event that was dragged.
            new_lore_date: The new lore_date value.

        """
        logger.debug(f"Event {event_id} date changed to {new_lore_date}")
        cmd = UpdateEventCommand(event_id, {"lore_date": new_lore_date})
        self.command_requested.emit(cmd)

    @Slot(str, str, str)
    def on_map_create_entity(self, new_id: str, name: str, entity_type: str) -> None:
        """Handle inline entity creation from the map.

        Args:
            new_id: Pre-generated UUID for the new entity.
            name: Name of the new entity.

        """
        cmd = self._create_entity_command(
            {"id": new_id, "name": name, "type": entity_type}
        )
        cmd.select_after_create = False
        self.command_requested.emit(cmd)

    @Slot(str, str)
    def on_map_create_event(self, new_id: str, name: str) -> None:
        """Handle inline event creation from the map.

        Args:
            new_id: Pre-generated UUID for the new event.
            name: Name of the new event.

        """
        lore_date = float(self.main_window.timeline.get_playhead_time())
        cmd = self._create_event_command(
            {"id": new_id, "name": name, "lore_date": lore_date}
        )
        cmd.select_after_create = False
        self.command_requested.emit(cmd)

    @Slot(str, str, str, str, str, float, float)
    def on_map_create_marker_object(
        self,
        map_id: str,
        new_id: str,
        object_type: str,
        name: str,
        entity_type: str,
        x: float,
        y: float,
    ) -> None:
        """Create a lore object and its point marker as one undoable action."""
        if object_type == "event":
            lore_date = float(self.main_window.timeline.get_playhead_time())
            create_object: CreateEntityCommand | CreateEventCommand = (
                self._create_event_command(
                    {"id": new_id, "name": name, "lore_date": lore_date}
                )
            )
        else:
            create_object = self._create_entity_command(
                {
                    "id": new_id,
                    "name": name,
                    "type": entity_type or "Location",
                }
            )

        create_object.select_after_create = False
        create_marker = CreateMarkerCommand(
            {
                "map_id": map_id,
                "object_id": new_id,
                "object_type": object_type,
                "x": x,
                "y": y,
                "label": name,
                "attributes": self._new_marker_attributes(),
            }
        )
        command = CompositeCommand(
            [create_object, create_marker],
            description=f"Create {name} and Place Marker",
        )
        self.command_requested.emit(command)

    def _new_marker_attributes(self) -> dict[str, object]:
        """Build persistent default appearance attributes for a new map marker."""
        map_widget = getattr(self.main_window, "map_widget", None)
        view = getattr(map_widget, "view", None)
        pixmap_item = getattr(view, "pixmap_item", None)
        image_width = (
            pixmap_item.boundingRect().width() if pixmap_item is not None else 0.0
        )
        return MarkerIconCatalog.load().new_marker_attributes(image_width)

    # ------------------------------------------------------------------
    # Toast Notifications
    # ------------------------------------------------------------------

    @Slot(object)
    def on_command_finished_check_toast(self, result: CommandResult) -> None:
        """Check if completed command was a drag-drop relation and show toast.

        Args:
            result: CommandResult object from worker.

        """
        if (
            result.success
            and self._lifecycle_draft is not None
            and self._lifecycle_draft[1] == result.data.get("command_id")
        ):
            self._lifecycle_draft = None
        request_id = self._pending_relation_requests.pop(
            str(result.data.get("command_id", "")), None
        )
        if request_id is not None:
            self.relation_authoring_finished.emit(
                {
                    "request_id": request_id,
                    "success": result.success,
                    "message": result.message,
                    "relation_id": result.data.get("relation_id", ""),
                }
            )
        if not result.success:
            return

        command = result.data.get("command")
        if command is None:
            return

        if id(command) == self._last_drag_drop_command_id:
            self._show_relation_created_toast()
            self._last_drag_drop_command_id = None

    def _show_relation_created_toast(self) -> None:
        """Show toast notification for successful relation creation."""
        from src.gui.widgets.auto_closing_message_box import AutoClosingMessageBox

        msg = "Relation created.\n\nUndo with Ctrl+Z."
        AutoClosingMessageBox.notify(self.main_window, "Created", msg)

        logger.debug("Drag-drop relation toast displayed")

    @Slot(dict)
    def author_relation(self, request: dict) -> None:
        """Dispatch one inline relation edit through the existing worker pipeline."""
        if request["operation"] == "capture":
            command: BaseCommand = AddRelationCommand(
                request["source_id"], request["target_id"], request["rel_type"], {}
            )
        else:
            command = UpdateRelationCommand(
                request["id"],
                request["target_id"],
                request["rel_type"],
                request["attributes"],
                source_id=request["source_id"],
                expected=request["expected"],
            )
        self._pending_relation_requests[command.command_id] = request["request_id"]
        self.command_requested.emit(command)
