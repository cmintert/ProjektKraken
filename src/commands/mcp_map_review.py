"""Describe the map changes of a pending proposal for a decision in Kraken."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.commands.mcp_planning import prepare
from src.core.mcp_access import MAP_OPERATIONS, McpFailure
from src.services.db_service import DatabaseService


def _image(db: DatabaseService, map_id: str) -> str:
    """Name the saved background of a map, if it lies in this world."""
    item = db.get_map(map_id)
    root = Path(db.get_db_file_path()).parent.resolve()
    if item is None or not item.image_path:
        return ""
    path = (root / item.image_path).resolve()
    return str(path) if path.is_relative_to(root) and path.is_file() else ""


def _proposed_only(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Show the requested shapes when the change itself cannot be calculated."""
    return [
        {
            "index": index,
            "map_id": "",
            "map_name": "",
            "change": "unchecked",
            "summary": op["operation"].replace("_", " ").capitalize(),
            "feature_id": None,
            "before": None,
            "after": op.get("geometry", op.get("position")),
            "notes": [],
        }
        for index, op in enumerate(ops)
        if op["operation"] in MAP_OPERATIONS
    ]


def map_review(
    db: DatabaseService, world: str, row: dict[str, Any]
) -> dict[str, Any] | None:
    """Return each map change against the saved world, or why it cannot apply."""
    ops = row["changeset"]["operations"]
    if not any(op["operation"] in MAP_OPERATIONS for op in ops):
        return None
    try:
        plan = prepare(
            db, world, row["changeset"], row["ids"], row["stamp"], row.get("media")
        )
    except McpFailure as exc:
        return {
            "changes": _proposed_only(ops),
            "problem": exc.reason_code or exc.code,
            "explanation": exc.explanation,
            "conflicts": exc.conflicts,
        }
    staged = {
        creation.map.id: token for token, creation in plan.spatial.backgrounds.items()
    }
    for change in plan.spatial.reviews:
        key = change["map_id"]
        if key in staged:
            change["background"] = staged[key]
        else:
            change["image_path"] = _image(db, key)
    return {"changes": plan.spatial.reviews, "problem": ""}
