"""One reversible gallery insert inside a strict MCP batch."""

from dataclasses import asdict
from typing import Any
from uuid import uuid4

from src.commands.base_command import BaseCommand, CommandResult
from src.core.image_attachment import ImageAttachment
from src.services import mcp_gallery as gallery
from src.services.db_service import DatabaseService


class AttachMediaCommand(BaseCommand):
    """First execution consumes a staged picture. History only stores managed identities."""

    def __init__(self, kind: str, owner: str, token: str, caption: str | None) -> None:
        """Prepare one insert with a stable gallery identity."""
        super().__init__()
        self.item = ImageAttachment(uuid4().hex, kind, owner, "", caption=caption)
        self.token = token
        self.client = ""
        self.expected = ""
        self.content = ""

    def execute(self, db_service: DatabaseService) -> CommandResult:
        """Consume the pending or undone copy under the command transaction."""
        service = db_service.attachment_service
        if not service:
            raise ValueError("Gallery unavailable")
        conn = db_service.require_connection()
        item = self.item
        first = bool(self.token)
        state = "pending" if first else "undo"
        key = self.token or item.id
        im = gallery.load(conn, key, self.client, state)
        if first:
            if im.metadata()["digest"] != self.expected:
                raise ValueError("Staged image changed")
            item.resolution = (im.width, im.height)
            item.order_index = (
                max(
                    (
                        a.order_index
                        for a in service.get_attachments(item.owner_type, item.owner_id)
                    ),
                    default=-1,
                )
                + 1
            )
            self.content = gallery.content_digest(im)
        if gallery.content_digest(im) != self.content:
            raise ValueError("Image content changed")
        service.publish_media(item, im)
        gallery.release(conn, {key}, self.client, state)
        self.token = self.client = ""
        self._is_executed = True
        return CommandResult(True, data={"attachment_ids": [item.id]})

    def undo(self, db_service: DatabaseService) -> CommandResult:
        """Preserve redo data before removing managed assets."""
        service = db_service.attachment_service
        if not service or not service.get_attachment(self.item.id):
            raise ValueError("Missing gallery image")
        im = service.retire_media(self.item)
        if gallery.content_digest(im) != self.content:
            raise ValueError("Image content changed")
        gallery.save(db_service.require_connection(), self.item.id, "", "undo", im)
        self._is_executed = False
        return CommandResult(True)

    def get_description(self) -> str:
        """Describe the gallery action."""
        return "Attach image"

    def to_dict(self) -> dict[str, Any]:
        """Persist managed identity and digest only."""
        return dict(item=asdict(self.item), content=self.content)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AttachMediaCommand":
        """Restore the recorded attachment without a source path."""
        item = ImageAttachment(**data["item"])
        obj = cls(item.owner_type, item.owner_id, "", item.caption)
        obj.item = item
        obj.content = data["content"]
        return obj
