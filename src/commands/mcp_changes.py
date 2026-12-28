"""One reversible authoring command. Live permissions never enter history."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from src.commands.attach_media import AttachMediaCommand
from src.commands.base_command import BaseCommand, CommandResult
from src.commands.composite_command import CompositeCommand
from src.commands.entity_commands import CreateEntityCommand, UpdateEntityCommand
from src.commands.event_commands import CreateEventCommand, UpdateEventCommand
from src.commands.event_timing_commands import ApplyEventTimingPlanCommand
from src.commands.feature_geometry_commands import ReplaceFeatureGeometryStatesCommand
from src.commands.layer_commands import UpdateLayerTreeCommand
from src.commands.map_crud_commands import CreateMapCommand
from src.commands.marker_commands import CreateMarkerCommand, UpdateMarkerCommand
from src.commands.mcp_planning import prepare
from src.core.command import LoreMutationEffect, parse_lore_mutation_effects
from src.core.mcp_access import McpFailure
from src.services import mcp_gallery
from src.services.command_transactions import after_command, before_commit
from src.services.db_service import DatabaseService
from src.services.event_timing.store import register
from src.services.mcp_baselines import baseline, gallery_revision
from src.services.mcp_map_images import record_publication
from src.services.repositories.mcp_changes import Changes


class StrictChanges(CompositeCommand):
    """Abort the outer transaction on any child undo failure."""

    def undo(self, db_service: DatabaseService) -> CommandResult:
        """Restore children in reverse dependency order."""
        data: dict[str, Any] = {"refresh_editor_relations": True}
        for child in reversed(self.commands):
            result = child.undo(db_service)
            if result is None:
                continue
            if not result.success:
                raise ValueError("Child undo failed")
            for name in ("effects", "lore_effects"):
                if result.data.get(name):
                    data.setdefault(name, []).extend(result.data[name])
        self._is_executed = False
        return CommandResult(True, data=data)

    @classmethod
    def from_dict(cls, data: dict) -> StrictChanges:
        """Reject unknown children instead of silently losing history effects."""
        result = super().from_dict(data)
        if (
            not isinstance(result, cls)
            or not result.commands
            or len(result.commands) != len(data["commands"])
        ):
            raise ValueError("Incomplete changeset history")
        return result


def changed_maps(commands: list[BaseCommand]) -> list[str]:
    """Name every map that recorded map commands change, in order."""
    found: list[str] = []
    for command in commands:
        if isinstance(command, CreateMapCommand):
            found.append(command.map.id)
        elif isinstance(command, UpdateMarkerCommand):
            if command.saved_map_id:
                found.append(command.saved_map_id)
        elif isinstance(
            command,
            (
                CreateMarkerCommand,
                UpdateLayerTreeCommand,
                ReplaceFeatureGeometryStatesCommand,
            ),
        ):
            found.append(command.map_id)
    return list(dict.fromkeys(found))


# Owned by the DB worker. Only the opaque command ID traverses the GUI.
_tickets: dict[
    str, tuple[float, DatabaseService, dict[str, Any], Callable[[], None]]
] = {}


class McpChangesCommand(BaseCommand):
    """Consume one worker-local admission ticket or replay recorded effects."""

    def __init__(self, title: str) -> None:
        """Create a detached command shell."""
        super().__init__()
        self.title = title
        self.effect: BaseCommand | None = None
        self.media_owners: list[str] = []
        self.media_ids: list[str] = []

    def issue(
        self,
        db: DatabaseService,
        row: dict[str, Any],
        check: Callable[[], None],
        deadline: float,
    ) -> None:
        """Bind validated input to this database and one short-lived dispatch."""
        for key in list(_tickets):
            if _tickets[key][0] < time.monotonic():
                del _tickets[key]
        _tickets[self.command_id] = (deadline, db, row, check)

    def get_description(self) -> str:
        """Identify the originating client in ordinary history."""
        return self.title

    def _complete_refresh(self, db: DatabaseService, result: CommandResult) -> None:
        """Fill gaps left by single-object composite aggregation, including history."""
        if not result.success:
            return
        root = self.effect
        if root is None:
            raise ValueError("Missing recorded changes")
        commands: list[BaseCommand] = []
        for part in root.commands if isinstance(root, StrictChanges) else [root]:
            if not isinstance(part, ApplyEventTimingPlanCommand):
                commands.append(part)
                continue
            if not isinstance(part.command, StrictChanges):
                raise ValueError("Missing changeset root")
            commands.extend(part.command.commands)
            if part is not root and part.is_executed:
                # A batch that also changes maps would lose what the timing did.
                timing = part.applied_effects()
                own, moved = result.data.get("effects"), timing.get("effects")
                timing["effects"] = [
                    effect
                    for found in (own, moved)
                    if isinstance(found, list)
                    for effect in found
                ]
                result.data.update(timing)
        maps = changed_maps(commands)
        if maps:
            result.data["changed_maps"] = maps

        # Keep projected and indirectly rescheduled Events from the timing wrapper.
        # Derive direct targets from persisted children so old history works too.
        effects = parse_lore_mutation_effects(result.data.get("lore_effects")) or []
        present = {(e["object_type"], e["object_id"]) for e in effects}
        for child in commands:
            kind: Literal["entity", "event"]
            if isinstance(child, (CreateEntityCommand, UpdateEntityCommand)):
                kind, key = "entity", child.entity_id
            elif isinstance(child, (CreateEventCommand, UpdateEventCommand)):
                kind, key = "event", child.event_id
            else:
                continue
            if (kind, key) in present:
                continue
            item = db.get_entity(key) if kind == "entity" else db.get_event(key)
            effect: LoreMutationEffect = {
                "object_type": kind,
                "object_id": key,
                "operation": "upsert" if item else "delete",
                "snapshot": item.to_dict() if item else None,
                "relations_changed": False,
            }
            effects.append(effect)
        if effects:
            result.data["lore_effects"] = effects
        result.data.update(select_after_apply=False, refresh_editor_relations=True)
        if self.media_owners:
            result.data["media_owners"] = self.media_owners

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Recheck saved state and stage effects plus receipt atomically."""
        if self.effect:
            result = self.effect.execute(db_service)
            self._complete_refresh(db_service, result)
            self._is_executed = result.success
            return result
        deadline, owner, row, check = _tickets.pop(self.command_id)

        def admit() -> None:
            if owner is not db_service or time.monotonic() >= deadline:
                raise McpFailure("WORLD_CHANGED")
            check()

        admit()
        before_commit(admit)
        data = row["changeset"]
        world = data["world_id"]
        store = Changes(db_service.require_connection(), world)
        plan = prepare(
            db_service, world, data, row["ids"], row.get("stamp"), row.get("media")
        )
        images = row.pop("_images", {})
        consume = row.pop("_consume", None)
        if images:
            mcp_gallery.reserve(db_service.require_connection(), row["client"], images)
            if consume:
                after_command(consume, lambda: None)
        attachments = [
            c for c in plan.root.commands if isinstance(c, AttachMediaCommand)
        ]
        for cmd in attachments:
            cmd.client = row["client"]
            cmd.expected = row["media"][cmd.token]["digest"]
        for token, creation in plan.spatial.backgrounds.items():
            self._supply_background(db_service, row, token, creation)
        root = StrictChanges(plan.root.commands, self.title)
        self.effect = root
        if plan.timing:
            if (
                plan.timing.needs_review
                and row.get("fingerprint") != plan.timing.fingerprint
            ):
                raise McpFailure("CONFLICT", "TIMING_CHANGED")
            register(db_service, plan.timing)
            self.effect = ApplyEventTimingPlanCommand(
                root, plan.timing.identity, plan.timing.fingerprint
            )
            plan.touched.update(dict.fromkeys(plan.timing.updated, "event"))
        if plan.spatial.commands:
            # Events come first, so that borders can follow their final dates.
            first = [self.effect] if plan.timing else root.commands
            self.effect = StrictChanges(
                [*first, *plan.spatial.commands],
                self.title,
            )
        result = self.effect.execute(db_service)
        if not result.success:
            return result
        self._complete_refresh(db_service, result)
        receipt = dict(
            outcome="committed",
            transaction_id=self.command_id,
            ids=plan.ids,
            count=len(data["operations"]),
            revision=row["revision"] + 1,
            objects=[
                baseline(db_service, world, kind, key)
                for kind, key in [
                    *((kind, key) for key, kind in plan.touched.items()),
                    *plan.spatial.changed,
                ]
            ],
        )
        notices = [note for change in plan.spatial.reviews for note in change["notes"]]
        if notices:
            receipt["shape_notices"] = notices
        if result.data.get("border_notices"):
            receipt["border_notices"] = result.data["border_notices"]
        if attachments:
            self.media_owners = list(
                dict.fromkeys(c.item.owner_id for c in attachments)
            )
            self.media_ids = [c.item.id for c in attachments]
            result.data["media_owners"] = self.media_owners
            receipt["attachments"] = [
                dict(
                    id=c.item.id,
                    owner_id=c.item.owner_id,
                    owner_type=c.item.owner_type,
                    dimensions=c.item.resolution,
                    order_index=c.item.order_index,
                    gallery_revision=gallery_revision(
                        db_service, world, c.item.owner_type, c.item.owner_id
                    ),
                )
                for c in attachments
            ]
        mcp_gallery.release(
            db_service.require_connection(),
            set(plan.spatial.backgrounds),
            row["client"],
        )
        store.append({**row, **receipt, "receipt": receipt})
        result.data["receipt"] = receipt
        self._is_executed = True
        return result

    def _supply_background(
        self,
        db: DatabaseService,
        row: dict[str, Any],
        token: str,
        creation: CreateMapCommand,
    ) -> None:
        """Hand over the staged bytes unchanged, for this command to own."""
        image = mcp_gallery.load(
            db.require_connection(), token, row["client"], "pending"
        )
        if image.metadata()["digest"] != row["media"][token]["digest"]:
            raise McpFailure("CONFLICT", "MEDIA_CHANGED")
        creation.supply_image(image.image)
        # Pruned history finds stored files by the ID of the whole change.
        creation.command_id = self.command_id
        record_publication(
            Path(db.get_db_file_path()).parent,
            creation.map.id,
            creation.map.image_path,
            image.image,
        )

    def undo(self, db_service: DatabaseService) -> CommandResult | None:
        """Leave the original receipt intact on native undo."""
        if not self.effect:
            raise ValueError("Missing recorded changes")
        result = self.effect.undo(db_service)
        if result:
            self._complete_refresh(db_service, result)
        self._is_executed = False
        return result

    def to_dict(self) -> dict:
        """Persist effects only. A request cannot grant itself admission."""
        return dict(
            title=self.title,
            media_owners=self.media_owners,
            media_ids=self.media_ids,
            kind=type(self.effect).__name__,
            effect=self.effect.to_dict() if self.effect else None,
        )

    @classmethod
    def from_dict(cls, data: dict) -> McpChangesCommand:
        """Reconstruct history without live grants."""
        obj = cls(data["title"])
        obj.media_owners = data.get("media_owners", [])
        obj.media_ids = data.get("media_ids", [])
        if data.get("effect"):
            if data["kind"] == "StrictChanges":
                obj.effect = StrictChanges.from_dict(data["effect"])
            elif data["kind"] == "ApplyEventTimingPlanCommand":
                obj.effect = ApplyEventTimingPlanCommand.from_dict(data["effect"])
            else:
                raise ValueError("Unsupported authoring history")
        return obj
