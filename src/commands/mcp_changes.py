"""One reversible authoring command. Live permissions never enter history."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from src.commands.attach_media import AttachMediaCommand
from src.commands.base_command import BaseCommand, CommandResult
from src.commands.composite_command import CompositeCommand
from src.commands.event_timing_commands import ApplyEventTimingPlanCommand
from src.commands.mcp_planning import prepare
from src.core.mcp_access import McpFailure
from src.services import mcp_gallery
from src.services.command_transactions import after_command, before_commit
from src.services.db_service import DatabaseService
from src.services.event_timing.store import register
from src.services.mcp_baselines import baseline, gallery_revision
from src.services.repositories.mcp_changes import Changes


class StrictChanges(CompositeCommand):
    """Abort the outer transaction on any child undo failure."""

    def undo(self, db_service: DatabaseService) -> CommandResult:
        """Restore children in reverse dependency order."""
        for child in reversed(self.commands):
            result = child.undo(db_service)
            if result is not None and not result.success:
                raise ValueError("Child undo failed")
        self._is_executed = False
        return CommandResult(True, data={"refresh_editor_relations": True})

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

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Recheck saved state and stage effects plus receipt atomically."""
        if self.effect:
            result = self.effect.execute(db_service)
            if self.media_owners:
                result.data["media_owners"] = self.media_owners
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
        plan = prepare(db_service, world, data, row["ids"], row.get("stamp"))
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
        result = self.effect.execute(db_service)
        if not result.success:
            return result
        receipt = dict(
            outcome="committed",
            transaction_id=self.command_id,
            ids=plan.ids,
            count=len(data["operations"]),
            revision=row["revision"] + 1,
            objects=[
                baseline(db_service, world, kind, key)
                for key, kind in plan.touched.items()
            ],
        )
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
        store.append({**row, **receipt, "receipt": receipt})
        result.data.update(
            receipt=receipt, select_after_apply=False, refresh_editor_relations=True
        )
        self._is_executed = True
        return result

    def undo(self, db_service: DatabaseService) -> CommandResult | None:
        """Leave the original receipt intact on native undo."""
        if not self.effect:
            raise ValueError("Missing recorded changes")
        result = self.effect.undo(db_service)
        if self.media_owners and result:
            result.data["media_owners"] = self.media_owners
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
