"""Longform Commands Module.

Provides command classes for manipulating longform document structure:
- MoveLongformEntryCommand: Move an entry to a new position
- PromoteLongformEntryCommand: Reduce depth and change parent
- DemoteLongformEntryCommand: Increase depth and reparent to sibling
- RemoveLongformEntryCommand: Remove from longform document

All commands support undo/redo operations and return CommandResult objects.
"""

import logging
from copy import deepcopy
from sqlite3 import Connection
from typing import Any, Dict, TypedDict, cast

from src.commands.base_command import BaseCommand, CommandResult
from src.core.longform_placement import LongformPlacement
from src.services import longform_builder
from src.services.db_service import DatabaseService

logger = logging.getLogger(__name__)


class _MetadataChange(TypedDict):
    table: str
    row_id: str
    before: longform_builder.LongformMetadataSnapshot
    after: longform_builder.LongformMetadataSnapshot


class _LongformMetadataCommand(BaseCommand):
    """Share exact, worker-captured metadata restoration across outline edits."""

    table: str
    row_id: str
    doc_id: str
    old_meta: dict[str, Any]

    def __init__(self) -> None:
        """Initialize snapshot state without retaining a database service."""
        super().__init__()
        self._metadata_before: longform_builder.LongformMetadataSnapshot | None = None
        self._changes: list[_MetadataChange] | None = None

    def _apply_updates(
        self, db_service: DatabaseService, updates: list[longform_builder.OutlineUpdate]
    ) -> list[_MetadataChange]:
        conn = db_service.require_connection()
        changes: list[_MetadataChange] = []
        for item, patch in updates:
            table, row_id = item["table"], item["id"]
            before = longform_builder.capture_longform_metadata(
                conn, table, row_id, self.doc_id
            )
            longform_builder.apply_outline_updates(conn, self.doc_id, [(item, patch)])
            after = longform_builder.capture_longform_metadata(
                conn, table, row_id, self.doc_id
            )
            if before != after:
                changes.append(
                    {"table": table, "row_id": row_id, "before": before, "after": after}
                )
        return changes

    def _restore_changes(
        self, db_service: DatabaseService, *, undo: bool = False
    ) -> None:
        conn = db_service.require_connection()
        changes = self._changes or []
        for change in reversed(changes) if undo else changes:
            longform_builder.restore_longform_metadata(
                conn,
                change["table"],
                change["row_id"],
                change["before"] if undo else change["after"],
                self.doc_id,
            )

    def _replay(self, db_service: DatabaseService) -> bool:
        if self._changes is None:
            return False
        self._restore_changes(db_service)
        self._is_executed = True
        return True

    def _snapshot_before_execute(
        self, db_service: DatabaseService
    ) -> longform_builder.LongformMetadataSnapshot:
        """Capture once on the worker; redo retains the original undo target."""
        if self._metadata_before is not None:
            return self._metadata_before
        return longform_builder.capture_longform_metadata(
            db_service.require_connection(), self.table, self.row_id, self.doc_id
        )

    def _snapshot_payload(self) -> dict[str, Any]:
        """Include captured snapshots while leaving unexecuted requests unchanged."""
        if self._metadata_before is None:
            return {}
        payload: dict[str, Any] = {"metadata_before": deepcopy(self._metadata_before)}
        if self._changes is not None:
            payload["metadata_changes"] = deepcopy(self._changes)
        return payload

    def _load_metadata_snapshot(self, data: dict[str, Any]) -> None:
        """Load a validated snapshot; old history retains its supplied metadata."""
        if "metadata_before" not in data:
            return
        self._metadata_before = self._validate_snapshot(data["metadata_before"])
        if "metadata_changes" in data:
            changes = data["metadata_changes"]
            if not isinstance(changes, list):
                raise ValueError("Invalid Longform metadata changes")
            self._changes = [self._validate_change(change) for change in changes]

    @staticmethod
    def _validate_snapshot(
        snapshot: object,
    ) -> longform_builder.LongformMetadataSnapshot:
        if not isinstance(snapshot, dict):
            raise ValueError("Invalid longform metadata snapshot")
        metadata = snapshot.get("metadata")
        present = snapshot.get("container_present")
        if (
            "metadata" not in snapshot
            or (metadata is not None and not isinstance(metadata, dict))
            or not isinstance(present, bool)
            or (metadata is not None and not present)
        ):
            raise ValueError("Invalid longform metadata snapshot")
        return {"metadata": deepcopy(metadata), "container_present": present}

    @classmethod
    def _validate_change(cls, change: object) -> _MetadataChange:
        if (
            not isinstance(change, dict)
            or change.get("table") not in longform_builder.VALID_TABLES
            or not isinstance(change.get("row_id"), str)
        ):
            raise ValueError("Invalid Longform metadata change")
        return {
            "table": change["table"],
            "row_id": change["row_id"],
            "before": cls._validate_snapshot(change.get("before")),
            "after": cls._validate_snapshot(change.get("after")),
        }

    def undo(self, db_service: DatabaseService) -> None:
        """Restore the entire saved metadata, preserving absence and extra fields.

        Args:
            db_service: Worker-owned service inside the command transaction.
        """
        if not self._is_executed:
            return
        if self._changes is not None:
            self._restore_changes(db_service, undo=True)
            self._is_executed = False
            return
        snapshot = self._metadata_before
        if snapshot is None:
            # Legacy history cannot reconstruct fields it never recorded.
            snapshot = {
                "metadata": deepcopy(self.old_meta),
                "container_present": True,
            }
        longform_builder.restore_longform_metadata(
            db_service.require_connection(),
            self.table,
            self.row_id,
            snapshot,
            self.doc_id,
        )
        self._is_executed = False


class MoveLongformEntryCommand(_LongformMetadataCommand):
    """Command to move a longform entry to a new position.

    Stores old and new metadata for undo/redo support.
    """

    def __init__(
        self,
        table: str,
        row_id: str,
        old_meta: Dict[str, Any],
        new_meta: Dict[str, Any],
        doc_id: str = longform_builder.DOC_ID_DEFAULT,
        *,
        placement: LongformPlacement | None = None,
    ) -> None:
        """Initialize the MoveLongformEntryCommand.

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the row to move.
            old_meta: Previous longform metadata.
            new_meta: New longform metadata.
            doc_id: Document ID.
            placement: Optional relative move resolved against saved siblings.

        """
        super().__init__()
        self.table = table
        self.row_id = row_id
        self.old_meta = old_meta.copy()
        self.new_meta = new_meta.copy()
        self.doc_id = doc_id
        self.placement = placement.copy() if placement is not None else None

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Execute the move by applying new metadata.

        Args:
            db_service: The database service to operate on.

        Returns:
            CommandResult: Result object indicating success or failure.

        """
        try:
            if not self._replay(db_service):
                self._apply_move(db_service)
            return CommandResult(
                success=True,
                message=f"Moved longform entry {self.row_id}",
                command_name="MoveLongformEntryCommand",
            )
        except Exception as e:
            logger.error(f"Failed to move longform entry: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to move longform entry: {e}",
                command_name="MoveLongformEntryCommand",
            )

    def _apply_move(self, db_service: DatabaseService) -> None:
        conn = db_service.require_connection()
        before = self._snapshot_before_execute(db_service)
        if self.placement is None:
            updates = self._absolute_move_updates(conn, before["metadata"] or {})
        else:
            updates = longform_builder.placement_updates(
                conn,
                self.table,
                self.row_id,
                self.doc_id,
                self.old_meta.get("parent_id"),
                self.placement,
            )
        self._changes = self._apply_updates(db_service, updates)
        self._metadata_before = before
        self._is_executed = True

    def _absolute_move_updates(
        self, conn: Connection, metadata: dict
    ) -> list[longform_builder.OutlineUpdate]:
        parent_id = metadata.get("parent_id")
        patch = {
            key: self.new_meta[key]
            for key in ("position", "parent_id", "title_override")
            if key in self.new_meta
        }
        next_parent = patch.get("parent_id", parent_id)
        if next_parent != parent_id:
            updates = longform_builder.reparent_updates(
                conn, self.table, self.row_id, next_parent, self.doc_id
            )
            updates[0][1].update(patch)
            return updates
        if next_parent is None:
            patch["depth"] = 0
        return [({"table": self.table, "id": self.row_id}, patch)]

    def to_dict(self) -> dict:
        """Serialize command to dictionary."""
        return {
            "table": self.table,
            "row_id": self.row_id,
            "old_meta": self.old_meta,
            "new_meta": self.new_meta,
            "doc_id": self.doc_id,
            "is_executed": self._is_executed,
            **(
                {"placement": self.placement.copy()}
                if self.placement is not None
                else {}
            ),
            **self._snapshot_payload(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MoveLongformEntryCommand":
        """Deserialize command from dictionary."""
        cmd = cls(
            table=data["table"],
            row_id=data["row_id"],
            old_meta=data["old_meta"],
            new_meta=data["new_meta"],
            doc_id=data.get("doc_id", longform_builder.DOC_ID_DEFAULT),
            placement=cls._load_placement(data["placement"])
            if "placement" in data
            else None,
        )
        cmd._load_metadata_snapshot(data)
        cmd._is_executed = data.get("is_executed", False)
        return cmd

    @staticmethod
    def _load_placement(value: object) -> LongformPlacement:
        if (
            not isinstance(value, dict)
            or value.get("mode") not in ("before", "after", "inside", "root")
            or not isinstance(value.get("adjacent"), bool)
            or not all(
                key in value and (value[key] is None or isinstance(value[key], str))
                for key in ("target_id", "target_table", "target_parent_id")
            )
        ):
            raise ValueError("Invalid Longform placement")
        return cast(LongformPlacement, value)


class AddLongformEntryCommand(MoveLongformEntryCommand):
    """Append existing world content once without changing existing membership."""

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Determine the append position on the worker and retain exact undo."""
        try:
            conn = db_service.require_connection()
            snapshot = self._snapshot_before_execute(db_service)
            metadata = snapshot["metadata"]
            if metadata is not None and not metadata.get("excluded", False):
                self._metadata_before = snapshot
                self._is_executed = True
                return CommandResult(
                    success=True,
                    message="Entry is already in this document",
                    command_name="AddLongformEntryCommand",
                )
            if self._metadata_before is None:
                items = longform_builder.read_all_longform_items(conn, self.doc_id)
                position = (
                    max(
                        (item["meta"].get("position", 0.0) for item in items),
                        default=0.0,
                    )
                    + longform_builder.DEFAULT_POSITION_GAP
                )
                self.new_meta = {"position": position, "parent_id": None, "depth": 0}
            result = super().execute(db_service)
            result.command_name = "AddLongformEntryCommand"
            if result.success:
                result.message = "Added content to document"
            return result
        except Exception as exc:
            return CommandResult(
                success=False, message=str(exc), command_name="AddLongformEntryCommand"
            )


class PromoteLongformEntryCommand(_LongformMetadataCommand):
    """Command to promote a longform entry (reduce depth).

    Stores old metadata for undo support.
    """

    def __init__(
        self,
        table: str,
        row_id: str,
        old_meta: Dict[str, Any],
        doc_id: str = longform_builder.DOC_ID_DEFAULT,
    ) -> None:
        """Initialize the PromoteLongformEntryCommand.

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the row to promote.
            old_meta: Previous longform metadata for undo.
            doc_id: Document ID.

        """
        super().__init__()
        self.table = table
        self.row_id = row_id
        self.old_meta = old_meta.copy()
        self.doc_id = doc_id

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Execute the promote operation.

        Args:
            db_service: The database service to operate on.

        Returns:
            CommandResult: Result object indicating success or failure.

        """
        try:
            if not self._replay(db_service):
                before = self._snapshot_before_execute(db_service)
                updates = longform_builder.promote_updates(
                    db_service.require_connection(),
                    self.table,
                    self.row_id,
                    self.doc_id,
                )
                self._changes = self._apply_updates(db_service, updates)
                self._metadata_before = before
                self._is_executed = True
            return CommandResult(
                success=True,
                message=f"Promoted longform entry {self.row_id}",
                command_name="PromoteLongformEntryCommand",
            )
        except Exception as e:
            logger.error(f"Failed to promote longform entry: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to promote longform entry: {e}",
                command_name="PromoteLongformEntryCommand",
            )

    def to_dict(self) -> dict:
        """Serialize command to dictionary."""
        return {
            "table": self.table,
            "row_id": self.row_id,
            "old_meta": self.old_meta,
            "doc_id": self.doc_id,
            "is_executed": self._is_executed,
            **self._snapshot_payload(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PromoteLongformEntryCommand":
        """Deserialize command from dictionary."""
        cmd = cls(
            table=data["table"],
            row_id=data["row_id"],
            old_meta=data["old_meta"],
            doc_id=data.get("doc_id", longform_builder.DOC_ID_DEFAULT),
        )
        cmd._load_metadata_snapshot(data)
        cmd._is_executed = data.get("is_executed", False)
        return cmd


class DemoteLongformEntryCommand(_LongformMetadataCommand):
    """Command to demote a longform entry (increase depth).

    Stores old metadata for undo support.
    """

    def __init__(
        self,
        table: str,
        row_id: str,
        old_meta: Dict[str, Any],
        doc_id: str = longform_builder.DOC_ID_DEFAULT,
    ) -> None:
        """Initialize the DemoteLongformEntryCommand.

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the row to demote.
            old_meta: Previous longform metadata for undo.
            doc_id: Document ID.

        """
        super().__init__()
        self.table = table
        self.row_id = row_id
        self.old_meta = old_meta.copy()
        self.doc_id = doc_id

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Execute the demote operation.

        Args:
            db_service: The database service to operate on.

        Returns:
            CommandResult: Result object indicating success or failure.

        """
        try:
            if not self._replay(db_service):
                before = self._snapshot_before_execute(db_service)
                updates = longform_builder.demote_updates(
                    db_service.require_connection(),
                    self.table,
                    self.row_id,
                    self.doc_id,
                )
                self._changes = self._apply_updates(db_service, updates)
                self._metadata_before = before
                self._is_executed = True
            return CommandResult(
                success=True,
                message=f"Demoted longform entry {self.row_id}",
                command_name="DemoteLongformEntryCommand",
            )
        except Exception as e:
            logger.error(f"Failed to demote longform entry: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to demote longform entry: {e}",
                command_name="DemoteLongformEntryCommand",
            )

    def to_dict(self) -> dict:
        """Serialize command to dictionary."""
        return {
            "table": self.table,
            "row_id": self.row_id,
            "old_meta": self.old_meta,
            "doc_id": self.doc_id,
            "is_executed": self._is_executed,
            **self._snapshot_payload(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DemoteLongformEntryCommand":
        """Deserialize command from dictionary."""
        cmd = cls(
            table=data["table"],
            row_id=data["row_id"],
            old_meta=data["old_meta"],
            doc_id=data.get("doc_id", longform_builder.DOC_ID_DEFAULT),
        )
        cmd._load_metadata_snapshot(data)
        cmd._is_executed = data.get("is_executed", False)
        return cmd


class RemoveLongformEntryCommand(_LongformMetadataCommand):
    """Command to remove an entry from the longform document.

    Stores old metadata for undo support.
    """

    def __init__(
        self,
        table: str,
        row_id: str,
        old_meta: Dict[str, Any],
        doc_id: str = longform_builder.DOC_ID_DEFAULT,
    ) -> None:
        """Initialize the RemoveLongformEntryCommand.

        Args:
            table: Table name ("events" or "entities").
            row_id: ID of the row to remove from longform.
            old_meta: Previous longform metadata for undo.
            doc_id: Document ID.

        """
        super().__init__()
        self.table = table
        self.row_id = row_id
        self.old_meta = old_meta.copy()
        self.doc_id = doc_id
        self._child_moves: list[MoveLongformEntryCommand] | None = None

    def undo(self, db_service: DatabaseService) -> None:
        """Restore the section and exact descendant metadata as one undo step."""
        if not self._is_executed:
            return
        super().undo(db_service)
        for move in reversed(self._child_moves or []):
            move.undo(db_service)

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Execute the removal operation.

        Args:
            db_service: The database service to operate on.

        Returns:
            CommandResult: Result object indicating success or failure.

        """
        try:
            if not self._replay(db_service):
                self._apply_removal(db_service)
            return CommandResult(
                success=True,
                message=f"Removed longform entry {self.row_id}",
                command_name="RemoveLongformEntryCommand",
            )
        except Exception as e:
            logger.error(f"Failed to remove longform entry: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to remove longform entry: {e}",
                command_name="RemoveLongformEntryCommand",
            )

    def _apply_removal(self, db_service: DatabaseService) -> None:
        conn = db_service.require_connection()
        before = self._snapshot_before_execute(db_service)
        if self._child_moves is None:
            updates = longform_builder.membership_removal_updates(
                conn, self.table, self.row_id, self.doc_id
            )
            changes = self._apply_updates(db_service, updates)
        else:
            # Previously serialized removals carry their own descendant commands.
            changes = None
            for move in self._child_moves:
                result = move.execute(db_service)
                if not result.success:
                    raise RuntimeError(result.message)
        longform_builder.remove_from_longform(
            conn, self.table, self.row_id, self.doc_id
        )
        if changes is not None:
            after = longform_builder.capture_longform_metadata(
                conn, self.table, self.row_id, self.doc_id
            )
            changes.append(
                {
                    "table": self.table,
                    "row_id": self.row_id,
                    "before": before,
                    "after": after,
                }
            )
        self._changes = changes
        self._metadata_before = before
        self._is_executed = True

    def to_dict(self) -> dict:
        """Serialize command to dictionary."""
        return {
            "table": self.table,
            "row_id": self.row_id,
            "old_meta": self.old_meta,
            "doc_id": self.doc_id,
            "is_executed": self._is_executed,
            **self._snapshot_payload(),
            **(
                {"child_moves": [move.to_dict() for move in self._child_moves]}
                if self._child_moves is not None
                else {}
            ),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RemoveLongformEntryCommand":
        """Deserialize command from dictionary."""
        cmd = cls(
            table=data["table"],
            row_id=data["row_id"],
            old_meta=data["old_meta"],
            doc_id=data.get("doc_id", longform_builder.DOC_ID_DEFAULT),
        )
        cmd._load_metadata_snapshot(data)
        if "child_moves" in data:
            cmd._child_moves = [
                MoveLongformEntryCommand.from_dict(move) for move in data["child_moves"]
            ]
        cmd._is_executed = data.get("is_executed", False)
        return cmd
