"""Canonical saved-state preconditions for bounded MCP edits."""

import hashlib
import json
from typing import Any

from src.core.mcp_access import SPATIAL_KINDS, McpFailure
from src.services.db_service import DatabaseService
from src.services.mcp_facts import saved_tags
from src.services.mcp_spatial_baselines import spatial_revision


def digest(value: Any) -> str:
    """Identify a canonical request or snapshot independently of key order."""
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def gallery_revision(db: DatabaseService, world: str, kind: str, key: str) -> str:
    """Bind the owner and ordered gallery without exposing its contents."""
    saved = baseline(db, world, kind, key)
    items = db.get_attachment_repo().list_by_owner(kind, key)
    return digest(
        [saved, [(i.id, i.caption, i.order_index, i.resolution) for i in items]]
    )


def baseline(
    db: DatabaseService, world: str, kind: str, identifier: str
) -> dict[str, Any]:
    """Capture normalized tags and implicit relation endpoints in the same read."""
    if kind in SPATIAL_KINDS:
        revision = spatial_revision(db, world, kind, identifier)
        return dict(kind=kind, id=identifier, expected_revision=revision)
    if kind == "relation":
        row = db.get_relation(identifier)
        if not row:
            raise McpFailure("CONFLICT", "MISSING_RELATION")
        state = dict(row)
        for side in ("source", "target"):
            key = row[side + "_id"]
            endpoint = "entity" if db.get_entity(key) else "event"
            state[side] = baseline(db, world, endpoint, key)["expected_revision"]
    else:
        if kind not in ("entity", "event"):
            raise McpFailure("INVALID_ARGUMENT")
        item = (
            db.get_entity(identifier) if kind == "entity" else db.get_event(identifier)
        )
        if not item:
            raise McpFailure("CONFLICT", "MISSING_OBJECT")
        state = item.to_dict()
        state["tags"] = [t["name"] for t in saved_tags(db, item)]
    return dict(
        kind=kind,
        id=identifier,
        expected_revision=digest([world, kind, identifier, state]),
    )
