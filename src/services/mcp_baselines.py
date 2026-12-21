"""Canonical saved-state preconditions for bounded MCP edits."""

import hashlib
import json
from typing import Any

from src.core.mcp_access import McpFailure
from src.services.db_service import DatabaseService
from src.services.mcp_facts import saved_tags


def digest(value: Any) -> str:
    """Identify a canonical request or snapshot independently of key order."""
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def baseline(
    db: DatabaseService, world: str, kind: str, identifier: str
) -> dict[str, Any]:
    """Capture normalized tags and implicit relation endpoints in the same read."""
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
