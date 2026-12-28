"""Checks shared by the planners of assistant changes."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from src.core.mcp_access import McpFailure
from src.services.db_service import DatabaseService
from src.services.mcp_baselines import baseline

_FIELDS = {
    "STALE_OBJECT": "expected_revision",
    "STALE_GALLERY": "expected_revision",
    "DUPLICATE_TEMP_ID": "temp_id",
    "TEMP_ID_LIMIT": "temp_id",
    "WIKILINK_CHANGE": "description",
    "IMAGE_LIMIT": "staged_image_id",
    "IMAGE_PURPOSE": "staged_image_id",
    "DUPLICATE_TARGET": "id",
    "UNKNOWN_ICON": "icon_id",
    "ICON_NEEDS_MARKER": "icon_id",
    "INVALID_GEOMETRY": "geometry",
    "STATE_TIME_TAKEN": "timing",
    "STATE_TIMING": "timing",
    "STATES_REVISION_REQUIRED": "expected_states_revision",
    "EVENT_DATE_UNAVAILABLE": "timing.event",
}


def require(valid: object, reason: str = "INVALID_OPERATION") -> None:
    """Report only fixed public reasons."""
    if not valid:
        raise McpFailure("INVALID_ARGUMENT", reason)


@contextmanager
def at(path: str) -> Iterator[None]:
    """Report only trusted schema names and original array positions."""
    try:
        yield
    except McpFailure as exc:
        field = exc.field or _FIELDS.get(exc.reason_code or "")
        exc.field = f"{path}.{field}" if field else path
        raise


def text(value: Any) -> str:
    """Require visible text and return it without surrounding space."""
    require(isinstance(value, str) and value.strip())
    return str(value).strip()


def stale(kind: str, identifier: str, reason: str) -> McpFailure:
    """Name the saved record that no longer matches what the assistant read."""
    failure = McpFailure("CONFLICT", reason)
    failure.conflicts = [{"kind": kind, "id": identifier, "reason_code": reason}]
    return failure


def fresh(
    db: DatabaseService, world: str, kind: str, identifier: Any, expected: Any
) -> str:
    """Require that a saved record is still the one the assistant read."""
    key = text(identifier)
    try:
        current = baseline(db, world, kind, key)["expected_revision"]
    except McpFailure as exc:
        if exc.code != "CONFLICT":
            raise
        raise stale(kind, key, exc.reason_code or "MISSING_OBJECT") from exc
    if current != expected:
        raise stale(kind, key, "STALE_OBJECT")
    return key


def _references(op: dict[str, Any]) -> Iterator[tuple[str, Any, Any]]:
    """List the saved records one operation says it was based on."""

    def revised(kind: str, holder: Any, key: str = "expected_revision") -> Any:
        if isinstance(holder, dict) and key in holder and "id" in holder:
            yield kind, holder["id"], holder[key]

    name = str(op.get("operation"))
    kind = {
        "update_entity": "entity",
        "update_event": "event",
        "update_relation": "relation",
        "update_map_feature": "map_feature",
        "update_map_state": "map_state",
        "remove_map_state": "map_state",
    }.get(name)
    if kind:
        yield from revised(kind, op)
    for side in ("source", "target", "object"):
        holder = op.get(side)
        if isinstance(holder, dict) and holder.get("kind") in ("entity", "event"):
            yield from revised(holder["kind"], holder)
    yield from revised("map", op.get("map"))
    yield from revised("map_layers", op.get("map"), "expected_layers_revision")
    states = "expected_states_revision"
    yield from revised("map_feature_states", op.get("feature"), states)
    timing = op.get("timing")
    yield from revised(
        "event", timing.get("event") if isinstance(timing, dict) else None
    )


def check_references(db: DatabaseService, world: str, data: dict[str, Any]) -> None:
    """Reject a batch once, naming every record that changed since it was read.

    Malformed references are left to the planner, which reports their position.
    """
    found: list[tuple[str, McpFailure]] = []
    seen: set[tuple[str, str]] = set()
    sources = [
        (f"dependencies[{index}]", [(dep.get("kind"), dep.get("id"), revision)])
        for index, dep in enumerate(data.get("dependencies", []))
        if isinstance(dep, dict)
        and (revision := dep.get("expected_revision")) is not None
    ] + [
        (f"operations[{index}]", list(_references(op)))
        for index, op in enumerate(data["operations"])
    ]
    for path, references in sources:
        for kind, identifier, expected in references:
            if not isinstance(identifier, str) or not isinstance(kind, str):
                continue
            try:
                fresh(db, world, kind, identifier, expected)
            except McpFailure as exc:
                if exc.code == "CONFLICT" and (kind, identifier) not in seen:
                    seen.add((kind, identifier))
                    found.append((path, exc))
    if found:
        path, first = found[0]
        first.field = (
            f"{path}.expected_revision" if first.reason_code == "STALE_OBJECT" else path
        )
        first.conflicts = [item for _, exc in found for item in exc.conflicts]
        raise first
