"""Event Commands Module.

Provides command classes for managing events in the timeline:
- CreateEventCommand: Create new events with default or custom data
- UpdateEventCommand: Modify existing events with validation
- DeleteEventCommand: Remove events with backup for undo

All commands support undo/redo operations and return CommandResult objects.
"""

import logging
from typing import Optional

from src.commands.base_command import BaseCommand, CommandResult
from src.core.event_timing.definitions import EVENT_TIMING_SCHEMA
from src.core.events import Event
from src.services.db_service import DatabaseService
from src.services.event_timing.borders import map_effects

logger = logging.getLogger(__name__)


class CreateEventCommand(BaseCommand):
    """Command to create a new event."""

    def __init__(
        self, event_data: Optional[dict] = None, *, select_after_create: bool = True
    ) -> None:
        """Initializes the CreateEventCommand.

        Args:
            event_data (dict, optional): Dictionary containing event data.
                                         If None, default values are used.

        """
        super().__init__()
        if event_data:
            # We would need to ensure 'id' is generated if not provided,
            # likely the helper factories or Event post_init handles it.
            # Event dataclass auto-generates ID if missing.
            self.event = Event(**event_data)
        else:
            # Default Event
            self.event = Event(name="New Event", lore_date=0.0)

        self.event_id = self.event.id
        self.select_after_create = select_after_create
        self._previous_state = None

    def get_description(self) -> str:
        """Get a human-readable description of this command.

        Returns:
            str: Description like "Create Event 'Battle of Vale'".

        """
        return f"Create Event '{self.event.name}'"

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Executes the command to insert the event into the database.

        Args:
            db_service (DatabaseService): The database service to use.

        Returns:
            CommandResult: Result object indicating success or failure.

        """
        try:
            logger.info(f"Executing CreateEvent: {self.event.name}")
            from src.core.calendar import CalendarConverter
            from src.services.event_recurrence_service import validate_recurrence_change
            from src.services.event_timing.guards import require_plan

            config = db_service.get_active_calendar_config()
            validate_recurrence_change(
                None, self.event, CalendarConverter(config) if config else None
            )
            rejected = require_plan(db_service, None, self.event)
            if rejected is not None:
                return rejected
            db_service.insert_event(self.event)

            # Sync tags to normalized tables
            if self.event.tags:
                self._assign_tags(db_service, self.event.id, self.event.tags, "event")

            self._is_executed = True
            return CommandResult(
                success=True,
                message=f"Event '{self.event.name}' created.",
                command_name="CreateEventCommand",
                data={
                    "id": self.event.id,
                    "select_after_apply": self.select_after_create,
                    "lore_effects": [
                        {
                            "object_type": "event",
                            "operation": "upsert",
                            "object_id": self.event.id,
                            "snapshot": self.event.to_dict(),
                            "relations_changed": False,
                        }
                    ],
                },
            )
        except Exception as e:
            logger.error(f"Failed to create event: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to create event: {e}",
                command_name="CreateEventCommand",
            )

    def undo(self, db_service: DatabaseService) -> None:
        """Reverts the event creation by deleting it from the database.

        Args:
            db_service (DatabaseService): The database service to operate on.

        """
        if not self._is_executed:
            return

        logger.info(f"Undoing CreateEvent: {self.event.name}")
        db_service.delete_event(self.event.id)
        self._is_executed = False

    def to_dict(self) -> dict:
        """Serialize command to dictionary.

        Returns:
            dict: Command data for persistence
        """
        return {
            "event": self.event.to_dict(),
            "is_executed": self._is_executed,
            "select_after_create": self.select_after_create,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CreateEventCommand":
        """Deserialize command from dictionary.

        Args:
            data: Command data from database

        Returns:
            CreateEventCommand: Reconstructed command
        """
        event_data = data["event"]
        cmd = cls(
            event_data,
            select_after_create=data.get("select_after_create", True),
        )
        cmd._is_executed = data.get("is_executed", False)
        return cmd


class UpdateEventCommand(BaseCommand):
    """Command to update an existing event.

    Accepts a dictionary of changes to apply to the existing event. Snapshots the clean
    state before update for undo.
    """

    def __init__(self, event_id: str, update_data: dict) -> None:
        """Initializes the Update command.

        Args:
            event_id (str): The ID of the event to update.
            update_data (dict): Dictionary of fields to update.

        """
        super().__init__()
        self.event_id = event_id
        self.update_data = update_data
        self._previous_event: Optional[Event] = None
        self._new_event: Optional[Event] = None  # Store result for logs/UI
        self._recorded_update = False

    def get_description(self) -> str:
        """Get a human-readable description of this command.

        Returns:
            str: Description like "Update Event 'Battle of Vale'".

        """
        if self._new_event:
            return f"Update Event '{self._new_event.name}'"
        elif self._previous_event:
            return f"Update Event '{self._previous_event.name}'"
        return "Update Event"

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Executes the update.

        Args:
            db_service (DatabaseService): The database service to use.

        Returns:
            CommandResult: Result object containing success status and messages.

        """
        # 1. Snapshot current state from DB
        current = db_service.get_event(self.event_id)
        if not current:
            return CommandResult(
                success=False,
                message=f"Cannot update event {self.event_id}: Not found",
                command_name="UpdateEventCommand",
            )

        from src.services.event_timing.guards import is_applying_plan

        if self._recorded_update and not is_applying_plan():
            return self._restore_recorded_update(db_service)
        self._previous_event = current

        # 2. Apply Updates
        try:
            from src.services.event_recurrence_service import (
                validate_expected_recurrence,
            )

            validate_expected_recurrence(current, self.update_data)
            # Validation
            if "name" in self.update_data:
                new_name = self.update_data["name"]
                if not new_name or not new_name.strip():
                    return CommandResult(
                        success=False,
                        message="Event name cannot be empty.",
                        command_name="UpdateEventCommand",
                    )

            import dataclasses

            valid_fields = {f.name for f in dataclasses.fields(Event)}
            clean_data = {
                k: v for k, v in self.update_data.items() if k in valid_fields
            }
            from src.core.calendar import CalendarConverter
            from src.services.event_timing.patches import normalize_scalar_patch

            config = db_service.get_active_calendar_config()
            clean_data = normalize_scalar_patch(
                current,
                clean_data,
                CalendarConverter(config) if config else None,
                preserve_timing=self.update_data.get("__preserve_timing") is True,
            )

            self._new_event = dataclasses.replace(current, **clean_data)
            if "attributes" in clean_data:
                # Chronology is edited by its own multi-event command. An editor
                # snapshot may predate that command, so keep the worker's rules.
                from src.services.event_timing.guards import preserve_chronology

                attributes = preserve_chronology(self._new_event.attributes, current)
                self._new_event = dataclasses.replace(
                    self._new_event, attributes=attributes
                )
            if "lore_date" in clean_data and "attributes" not in clean_data:
                from src.core.calendar import CalendarConverter
                from src.core.temporal_expression import expression_from_attributes
                from src.services.event_temporal_service import move_temporal_event

                if (
                    expression_from_attributes(current.attributes) is not None
                    or current.attributes.get("_temporal_v2", {}).get("schema")
                    == EVENT_TIMING_SCHEMA
                ):
                    config = db_service.get_active_calendar_config()
                    if config is None:
                        raise ValueError("The event's calendar is unavailable")
                    self._new_event = move_temporal_event(
                        self._new_event,
                        clean_data["lore_date"],
                        CalendarConverter(config),
                    )
            from src.core.calendar import CalendarConverter
            from src.services.chronology_service import new_issues, world_issues
            from src.services.event_timing.guards import (
                preserve_unchanged_projection,
                require_plan,
            )

            self._new_event = preserve_unchanged_projection(current, self._new_event)
            from src.services.event_recurrence_service import validate_recurrence_change

            validate_recurrence_change(
                current,
                self._new_event,
                CalendarConverter(config) if config else None,
            )
            rejected = require_plan(db_service, current, self._new_event)
            if rejected is not None:
                return rejected
            previous_metadata = current.attributes.get("_temporal_v2", {})
            updated_metadata = self._new_event.attributes.get("_temporal_v2", {})
            if (
                not is_applying_plan()
                and self.update_data.get("__preserve_timing") is not True
                and (
                    current.lore_date != self._new_event.lore_date
                    or current.lore_duration != self._new_event.lore_duration
                    or previous_metadata.get("expression")
                    != updated_metadata.get("expression")
                    or previous_metadata.get("end_expression")
                    != updated_metadata.get("end_expression")
                )
            ):
                config = db_service.get_active_calendar_config()
                converter = CalendarConverter(config) if config else None
                events = db_service.get_all_events()
                before = world_issues(events, converter)
                candidate = [
                    self._new_event if event.id == self.event_id else event
                    for event in events
                ]
                introduced = new_issues(before, world_issues(candidate, converter))
                if introduced:
                    return CommandResult(
                        success=False,
                        message=f"Date conflicts with known chronology: {introduced[0].message}",
                        command_name="UpdateEventCommand",
                    )
            self._new_event.modified_at = __import__("time").time()

            logger.info(f"Executing UpdateEvent: {self._new_event.name}")
            db_service.insert_event(self._new_event)

            # Sync tags to normalized tables
            self._sync_tags(
                db_service,
                self.event_id,
                set(self._new_event.tags),
                "event",
            )

            self._is_executed = True

            return CommandResult(
                success=True,
                message="Event updated successfully.",
                command_name="UpdateEventCommand",
                data={
                    "id": self.event_id,
                    "lore_effects": [
                        {
                            "object_type": "event",
                            "operation": "upsert",
                            "object_id": self.event_id,
                            "snapshot": self._new_event.to_dict(),
                            "relations_changed": False,
                        }
                    ],
                },
            )
        except Exception as e:
            logger.error(f"Failed to update event: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to update event: {e}",
                command_name="UpdateEventCommand",
            )

    def _restore_recorded_update(self, db_service: DatabaseService) -> CommandResult:
        """Keep old history usable without treating a replay as a new timing edit."""
        from src.services.event_timing.history import recorded_event

        assert self._previous_event is not None and self._new_event is not None
        try:
            event = recorded_event(db_service, self._previous_event, self._new_event)
            self._sync_tags(db_service, event.id, set(event.tags), "event")
        except ValueError as exc:
            return CommandResult(False, str(exc), command_name="UpdateEventCommand")
        self._is_executed = True
        return CommandResult(
            True,
            "Recorded Event update restored.",
            command_name="UpdateEventCommand",
            data={
                "id": event.id,
                "lore_effects": [
                    {
                        "object_type": "event",
                        "operation": "upsert",
                        "object_id": event.id,
                        "snapshot": event.to_dict(),
                        "relations_changed": False,
                    }
                ],
            },
        )

    def undo(self, db_service: DatabaseService) -> None:
        """Reverts the update by restoring the previous state of the event."""
        if self._is_executed and self._previous_event:
            logger.info(
                f"Undoing UpdateEvent: Reverting to {self._previous_event.name}"
            )
            db_service.insert_event(self._previous_event)
            self._sync_tags(
                db_service,
                self.event_id,
                set(self._previous_event.tags),
                "event",
            )
            self._is_executed = False

    def to_dict(self) -> dict:
        """Serialize command to dictionary.

        Returns:
            dict: Command data for persistence
        """
        return {
            "event_id": self.event_id,
            "update_data": self.update_data,
            "previous_event": (
                self._previous_event.to_dict() if self._previous_event else None
            ),
            "new_event": self._new_event.to_dict() if self._new_event else None,
            "is_executed": self._is_executed,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "UpdateEventCommand":
        """Deserialize command from dictionary.

        Args:
            data: Command data from database

        Returns:
            UpdateEventCommand: Reconstructed command
        """
        cmd = cls(data["event_id"], data["update_data"])
        if data.get("previous_event"):
            cmd._previous_event = Event.from_dict(data["previous_event"])
        if data.get("new_event"):
            cmd._new_event = Event.from_dict(data["new_event"])
        cmd._recorded_update = (
            cmd._previous_event is not None and cmd._new_event is not None
        )
        cmd._is_executed = data.get("is_executed", False)
        return cmd


class DeleteEventCommand(BaseCommand):
    """Command to delete an event, storing its state for undo."""

    def __init__(
        self,
        event_id: str,
        confirmed_dependencies: list[str] | None = None,
        *,
        review_links: bool = False,
    ) -> None:
        """Initializes the DeleteEventCommand.

        Args:
            event_id (str): The ID of the event to delete.

        """
        super().__init__()
        self.event_id = event_id
        self._backup_event: Optional[Event] = None
        self._backup_relations: list[dict] = []
        self.confirmed_dependencies = confirmed_dependencies
        self._recorded_delete = False
        # Ask the screen to show linked borders first; never a reason to refuse.
        self.review_links = review_links
        self._backup_links: list[dict] = []

    def get_description(self) -> str:
        """Get a human-readable description of this command.

        Returns:
            str: Description like "Delete Event 'Battle of Vale'".

        """
        if self._backup_event:
            return f"Delete Event '{self._backup_event.name}'"
        return "Delete Event"

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Executes the command to delete the event.

        Args:
            db_service (DatabaseService): The database service to use.

        Returns:
            CommandResult: Result object indicating success or fail (e.g. not found).

        """
        if self._recorded_delete and self._backup_event:
            from src.services.event_timing.history import check_recorded_deletion

            try:
                check_recorded_deletion(
                    db_service,
                    self._backup_event,
                    self._backup_relations,
                    self.confirmed_dependencies or [],
                )
            except ValueError as exc:
                return CommandResult(
                    success=False, message=str(exc), command_name="DeleteEventCommand"
                )
        # Backup before delete
        self._backup_event = db_service.get_event(self.event_id)
        if not self._backup_event:
            logger.warning(f"Cannot delete event {self.event_id}: Not found")
            return CommandResult(
                success=False,
                message=f"Cannot delete event {self.event_id}: Not found",
                command_name="DeleteEventCommand",
            )

        from src.services.temporal_dependency_service import event_temporal_dependencies

        dependencies = event_temporal_dependencies(db_service, self.event_id)
        if dependencies and not self._recorded_delete:
            return CommandResult(
                success=False,
                command_name="DeleteEventCommand",
                message="Resolve timing references before deleting this Event.",
                data={
                    "blocked_temporal_dependencies": dependencies,
                    "event_id": self.event_id,
                    "event_name": self._backup_event.name,
                },
            )
        links = db_service.feature_geometry_repo.links_to_event(self.event_id)
        if self._recorded_delete:
            if _link_changes(links) != _link_changes(self._backup_links):
                return CommandResult(
                    success=False,
                    message="Deletion inputs changed since undo; redo cannot "
                    "safely apply",
                    command_name="DeleteEventCommand",
                )
        elif links and self.review_links:
            return CommandResult(
                success=False,
                command_name="DeleteEventCommand",
                message="Review the linked borders before deleting this Event.",
                data={
                    "linked_borders_review": links,
                    "event_id": self.event_id,
                    "event_name": self._backup_event.name,
                },
            )
        self._backup_relations = db_service.get_relations_for_item(self.event_id)
        self._backup_links = links

        try:
            if links:
                db_service.feature_geometry_repo.apply_link_changes(
                    _link_changes(links)
                )
            db_service.delete_relations_for_item(self.event_id)
            db_service.delete_event(self.event_id)
            self._recorded_delete = True
            self._is_executed = True
            notes = [
                f"{link['name']} (Map: {link['map_name']}) keeps its date and "
                "loses the link."
                for link in links
            ]
            return CommandResult(
                success=True,
                message="\n".join(["Event deleted.", *notes]),
                command_name="DeleteEventCommand",
                data={
                    **(
                        {
                            "effects": map_effects(_link_changes(links)),
                            "border_notices": notes,
                        }
                        if links
                        else {}
                    ),
                    "id": self.event_id,
                    "lore_effects": [
                        {
                            "object_type": "event",
                            "operation": "delete",
                            "object_id": self.event_id,
                            "snapshot": None,
                            "relations_changed": True,
                        }
                    ],
                },
            )
        except Exception as e:
            logger.error(f"Failed to delete event: {e}")
            return CommandResult(
                success=False,
                message=f"Failed to delete event: {e}",
                command_name="DeleteEventCommand",
            )

    def undo(self, db_service: DatabaseService) -> CommandResult | None:
        """Reverts the event deletion by restoring it to the database.

        Args:
            db_service (DatabaseService): The database service to operate on.

        """
        if self._is_executed and self._backup_event:
            logger.info(f"Undoing DeleteEvent: Restoring {self._backup_event.name}")
            db_service.insert_event(self._backup_event)

            # Restore tags explicitly
            if self._backup_event.tags:
                self._assign_tags(
                    db_service, self._backup_event.id, self._backup_event.tags, "event"
                )

            # Restore relations exactly as they were
            for rel in self._backup_relations:
                db_service._relation_repo.insert(
                    relation_id=rel["id"],
                    source_id=rel["source_id"],
                    target_id=rel["target_id"],
                    rel_type=rel["rel_type"],
                    attributes=rel["attributes"],
                    created_at=rel.get("created_at", __import__("time").time()),
                )

            self._is_executed = False
            if self._backup_links:
                changes = _link_changes(self._backup_links)
                db_service.feature_geometry_repo.apply_link_changes(
                    changes, reverse=True
                )
                return CommandResult(
                    success=True,
                    message="Event restored.",
                    command_name="DeleteEventCommand",
                    data={"effects": map_effects(changes)},
                )
        return None

    def to_dict(self) -> dict:
        """Serialize command to dictionary.

        Returns:
            dict: Command data for persistence
        """
        return {
            "event_id": self.event_id,
            "backup_event": (
                self._backup_event.to_dict() if self._backup_event else None
            ),
            "backup_relations": self._backup_relations,
            "confirmed_dependencies": self.confirmed_dependencies,
            "is_executed": self._is_executed,
            **({"review_links": True} if self.review_links else {}),
            **({"backup_links": self._backup_links} if self._backup_links else {}),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DeleteEventCommand":
        """Deserialize command from dictionary.

        Args:
            data: Command data from database

        Returns:
            DeleteEventCommand: Reconstructed command
        """
        cmd = cls(
            data["event_id"],
            data.get("confirmed_dependencies"),
            review_links=data.get("review_links", False),
        )
        cmd._backup_links = data.get("backup_links", [])
        if data.get("backup_event"):
            cmd._backup_event = Event.from_dict(data["backup_event"])
            cmd._recorded_delete = True
        cmd._backup_relations = data.get("backup_relations", [])
        cmd._is_executed = data.get("is_executed", False)
        return cmd


def _link_changes(links: list[dict]) -> list[dict]:
    """Describe removing links while every state keeps its date."""
    return [
        {
            "state_id": link["state_id"],
            "marker_id": link["marker_id"],
            "map_id": link["map_id"],
            "before_date": link["date"],
            "after_date": link["date"],
            "before_link": link["link"],
            "after_link": None,
        }
        for link in links
    ]
