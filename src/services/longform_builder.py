"""Longform Document Builder Service.

Provides functions to build, manipulate, and export a single live longform
document assembled from Events and Entities. Stores per-record metadata in
the attributes JSON column under attributes.longform.<doc_id>.

Key Features:
- Single live document (doc_id = "default")
- Float/gap positioning system (100, 200, 300...)
- Parent-child nesting with depth tracking
- Title overrides
- Canonical content edits update underlying Event/Entity
- Export to Markdown with ID markers

All operations work with the attributes JSON column, loading and dumping
in Python layer to maintain SQLite compatibility.

Mutation helpers never commit or roll back. Callers must own a transaction,
including when indexing missing records before building an export.
"""

import json
import logging
import math
import re
from collections.abc import Iterator
from copy import deepcopy
from sqlite3 import Connection
from typing import Any, Dict, List, Optional, Set, Tuple, TypedDict

from src.core.longform_placement import LongformPlacement

logger = logging.getLogger(__name__)

# Constants
DOC_ID_DEFAULT = "default"
DOC_ID_MAX_LENGTH = 64
DEFAULT_POSITION_GAP = 100.0
_DOC_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

# Security: Whitelist of valid table names to prevent SQL injection
VALID_TABLES = ("events", "entities")


class LongformMetadataSnapshot(TypedDict):
    """Exact document metadata and original container presence for undo."""

    metadata: dict[str, Any] | None
    container_present: bool


OutlineUpdate = tuple[dict[str, Any], dict[str, Any]]


def _ordered_children(items: list[dict]) -> dict[str | None, list[dict]]:
    children: dict[str | None, list[dict]] = {}
    for item in items:
        children.setdefault(item["meta"].get("parent_id"), []).append(item)
    for siblings in children.values():
        siblings.sort(key=lambda item: item["meta"].get("position", 0.0))
    return children


def _walk_outline(
    roots: list[dict], children: dict[str | None, list[dict]], depth: int = 0
) -> Iterator[tuple[dict, int]]:
    pending = [(item, depth) for item in reversed(roots)]
    seen = set()
    while pending:
        item, level = pending.pop()
        key = (item["table"], item["id"])
        if key in seen:
            continue
        seen.add(key)
        yield item, level
        pending.extend(
            (child, level + 1) for child in reversed(children.get(item["id"], ()))
        )


def validate_doc_id(doc_id: str) -> str:
    """Validate and return a bounded longform document identifier.

    Args:
        doc_id: Document identifier supplied by an internal or external caller.

    Returns:
        The validated document identifier.

    Raises:
        ValueError: If the identifier is empty, too long, or contains unsupported
            characters.

    """
    if len(doc_id) > DOC_ID_MAX_LENGTH or not _DOC_ID_PATTERN.fullmatch(doc_id):
        raise ValueError(
            "doc_id must be 1-64 ASCII letters, digits, underscores, or hyphens"
        )
    return doc_id


def _validate_table_name(table: str) -> None:
    """Validate table name against whitelist to prevent SQL injection.

    This function ensures that table names used in f-string SQL queries
    are safe. While parameterized queries (?) protect against injection
    in data values, table names cannot be parameterized in standard SQL.
    Therefore, we validate them against a strict whitelist.

    Args:
        table: Table name to validate.

    Raises:
        ValueError: If table name is not in the whitelist.

    """
    if table not in VALID_TABLES:
        raise ValueError(f"Invalid table name: {table}. Must be one of {VALID_TABLES}")


def _safe_json_loads(json_str: str) -> dict:
    """Safely load JSON string, returning empty dict on failure.

    Args:
        json_str: JSON string to parse.

    Returns:
        dict: Parsed JSON or empty dict if parsing fails.

    """
    if not json_str:
        return {}
    try:
        result = json.loads(json_str)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"Failed to parse JSON: {e}. Returning empty dict.")
        return {}


def _get_longform_meta(
    attributes: dict, doc_id: str = DOC_ID_DEFAULT
) -> Optional[dict]:
    """Extract longform metadata from attributes dict.

    Args:
        attributes: The attributes dictionary.
        doc_id: Document ID to extract metadata for.

    Returns:
        Optional[dict]: Longform metadata dict or None if not present.

    """
    validate_doc_id(doc_id)
    lf_data = attributes.get("_longform")
    if not isinstance(lf_data, dict):
        return None
    return lf_data.get(doc_id)


def get_longform_meta(
    conn: Connection,
    table: str,
    row_id: str,
    doc_id: str = DOC_ID_DEFAULT,
) -> dict[str, Any]:
    """Read detached metadata from a record's canonical attributes.

    Args:
        conn: An open SQLite connection owned by the caller.
        table: The events or entities table.
        row_id: Record identifier.
        doc_id: Valid longform document identifier.

    Returns:
        Metadata for the document, or an empty dictionary if absent.

    Raises:
        ValueError: If the table or document identifier is invalid.
    """
    _validate_table_name(table)
    validate_doc_id(doc_id)
    row = conn.execute(
        f"SELECT attributes FROM {table} WHERE id = ?", (row_id,)
    ).fetchone()
    if row is None:
        return {}
    meta = _get_longform_meta(_safe_json_loads(row["attributes"]), doc_id)
    return meta if isinstance(meta, dict) else {}


def _read_metadata_attributes(
    conn: Connection, table: str, row_id: str, doc_id: str
) -> dict[str, Any]:
    """Read valid attributes without silently replacing malformed user data."""
    _validate_table_name(table)
    validate_doc_id(doc_id)
    row = conn.execute(
        f"SELECT attributes FROM {table} WHERE id = ?", (row_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Row {row_id} not found in {table}")
    attrs = json.loads(row["attributes"])
    if not isinstance(attrs, dict):
        raise ValueError(f"Invalid attributes for {table}.{row_id}")
    if "_longform" in attrs and not isinstance(attrs["_longform"], dict):
        raise ValueError(f"Invalid longform container for {table}.{row_id}")
    return attrs


def capture_longform_metadata(
    conn: Connection, table: str, row_id: str, doc_id: str = DOC_ID_DEFAULT
) -> LongformMetadataSnapshot:
    """Capture complete document metadata, preserving empty and absent states.

    Args:
        conn: Caller-owned connection, inside the command transaction.
        table: The events or entities table.
        row_id: Record identifier.
        doc_id: Document whose metadata is captured.

    Returns:
        A detached snapshot suitable for command history serialization.

    Raises:
        ValueError: If identifiers, record attributes, or metadata are invalid.
    """
    attrs = _read_metadata_attributes(conn, table, row_id, doc_id)
    container = attrs.get("_longform", {})
    if doc_id in container and not isinstance(container[doc_id], dict):
        raise ValueError(f"Invalid longform metadata for {table}.{row_id}")
    return {
        "metadata": container.get(doc_id),
        "container_present": "_longform" in attrs,
    }


def restore_longform_metadata(
    conn: Connection,
    table: str,
    row_id: str,
    snapshot: LongformMetadataSnapshot,
    doc_id: str = DOC_ID_DEFAULT,
) -> None:
    """Restore one document's exact metadata without ending the transaction.

    Args:
        conn: Caller-owned connection, inside the command transaction.
        table: The events or entities table.
        row_id: Record identifier.
        snapshot: Previously captured document metadata and container presence.
        doc_id: Document to restore; other document metadata is preserved.

    Raises:
        ValueError: If identifiers or current record attributes are invalid.
    """
    attrs = _read_metadata_attributes(conn, table, row_id, doc_id)
    container = attrs.get("_longform", {})
    if snapshot["metadata"] is None:
        container.pop(doc_id, None)
    else:
        container[doc_id] = deepcopy(snapshot["metadata"])
    if container or snapshot["container_present"]:
        attrs["_longform"] = container
    else:
        attrs.pop("_longform", None)
    conn.execute(
        f"UPDATE {table} SET attributes = ? WHERE id = ?",
        (json.dumps(attrs), row_id),
    )


def _set_longform_meta(
    attributes: dict, meta: dict, doc_id: str = DOC_ID_DEFAULT
) -> dict:
    """Set longform metadata in attributes dict.

    Args:
        attributes: The attributes dictionary to modify.
        meta: The longform metadata to set.
        doc_id: Document ID to set metadata for.

    Returns:
        dict: Updated attributes dictionary.

    """
    validate_doc_id(doc_id)
    if "_longform" not in attributes or not isinstance(attributes["_longform"], dict):
        attributes["_longform"] = {}
    attributes["_longform"][doc_id] = meta
    return attributes


def _visible_longform_meta(
    attributes: dict, doc_id: str, include_excluded: bool, include_unindexed: bool
) -> dict | None:
    """Distinguish new content from an explicit document exclusion."""
    meta = _get_longform_meta(attributes, doc_id)
    if not meta and include_unindexed:
        return {"position": 0.0, "depth": 0, "parent_id": None}
    if meta and meta.get("excluded", False) and not include_excluded:
        return None
    return meta


def _position_unindexed_items(items: list[dict], doc_id: str) -> None:
    """Project the same append order as indexing, without storage mutations."""
    missing = [
        item for item in items if not _get_longform_meta(item["attributes"], doc_id)
    ]
    position = max((item["meta"].get("position", 0.0) for item in items), default=0.0)
    for item in sorted(missing, key=lambda item: item["name"].lower()):
        position += DEFAULT_POSITION_GAP
        item["meta"]["position"] = position


def read_all_longform_items(
    conn: Connection,
    doc_id: str = DOC_ID_DEFAULT,
    allowed_ids: Optional[Set[str]] = None,
    *,
    include_excluded: bool = False,
    include_unindexed: bool = False,
    include_content: bool = True,
) -> List[Dict[str, Any]]:
    """Read all events and entities that have longform metadata.

    Args:
        conn: SQLite connection.
        doc_id: Document ID to filter by.
        allowed_ids: Optional filter applied without changing membership.
        include_excluded: Include deliberate exclusions for indexing bookkeeping.
        include_unindexed: Project new content without writing metadata.
        include_content: Include prose and full attributes; false reads outline
            metadata only and avoids materializing unrelated authored bodies.

    Returns:
        List[Dict]: List of items with keys: table, id, name, content,
                    attributes (dict), meta (dict).

    """
    validate_doc_id(doc_id)
    items = []

    projection = (
        "description, attributes"
        if include_content
        else "'' AS description, CASE WHEN json_valid(attributes) THEN "
        "json_object('_longform',json_extract(attributes,'$._longform')) "
        "ELSE '{}' END AS attributes"
    )
    # Read events
    cursor = conn.execute(
        f"SELECT id, name, {projection}, lore_date, lore_duration FROM events"
    )
    for row in cursor.fetchall():
        row_dict = dict(row)
        attrs = _safe_json_loads(row_dict.get("attributes", "{}"))
        meta = _visible_longform_meta(
            attrs, doc_id, include_excluded, include_unindexed
        )
        if meta:
            # Filter check
            if allowed_ids is not None and row_dict["id"] not in allowed_ids:
                continue

            items.append(
                {
                    "table": "events",
                    "id": row_dict["id"],
                    "name": row_dict["name"],
                    "content": row_dict.get("description", ""),
                    "attributes": attrs,
                    "meta": meta,
                    "lore_date": row_dict.get("lore_date"),
                    "lore_duration": row_dict.get("lore_duration", 0.0),
                }
            )

    # Read entities
    cursor = conn.execute(f"SELECT id, name, {projection} FROM entities")
    for row in cursor.fetchall():
        row_dict = dict(row)
        attrs = _safe_json_loads(row_dict.get("attributes", "{}"))
        meta = _visible_longform_meta(
            attrs, doc_id, include_excluded, include_unindexed
        )
        if meta:
            # Filter check
            if allowed_ids is not None and row_dict["id"] not in allowed_ids:
                continue

            items.append(
                {
                    "table": "entities",
                    "id": row_dict["id"],
                    "name": row_dict["name"],
                    "content": row_dict.get("description", ""),
                    "attributes": attrs,
                    "meta": meta,
                }
            )

    if include_unindexed:
        _position_unindexed_items(items, doc_id)
    return items


def ensure_all_items_indexed(conn: Connection, doc_id: str = DOC_ID_DEFAULT) -> None:
    """Ensure all events and entities in the database are present in the longform
    document unless deliberately excluded. Missing items are appended alphabetically.

    Args:
        conn: SQLite connection.
        doc_id: Document ID.

    """
    # 1. Identify existing items and find max position
    existing_ids = set()
    max_position = 0.0

    # We can reuse read_all_longform_items to get current state
    current_items = read_all_longform_items(conn, doc_id, include_excluded=True)
    for item in current_items:
        existing_ids.add(item["id"])
        pos = item["meta"].get("position", 0.0)
        if pos > max_position:
            max_position = pos

    # 2. Find missing items
    missing_items = []

    # Check Events
    cursor = conn.execute("SELECT id, name FROM events")
    for row in cursor.fetchall():
        if row["id"] not in existing_ids:
            missing_items.append(
                {"table": "events", "id": row["id"], "name": row["name"]}
            )

    # Check Entities
    cursor = conn.execute("SELECT id, name FROM entities")
    for row in cursor.fetchall():
        if row["id"] not in existing_ids:
            missing_items.append(
                {"table": "entities", "id": row["id"], "name": row["name"]}
            )

    if not missing_items:
        return

    # 3. Sort missing items alphabetically
    missing_items.sort(key=lambda x: x["name"].lower())

    # 4. Append to document
    # Start gap from max_position. If max_position is 0 (empty doc), start at 100.
    start_position = max_position if max_position > 0 else 0.0

    logger.info(
        f"Auto-populating {len(missing_items)} items to longform doc '{doc_id}'"
    )

    for idx, item in enumerate(missing_items):
        new_pos = start_position + ((idx + 1) * DEFAULT_POSITION_GAP)

        insert_or_update_longform_meta(
            conn,
            item["table"],
            item["id"],
            position=new_pos,
            doc_id=doc_id,
            # Default to top-level
            parent_id=None,
            depth=0,
        )


def build_longform_sequence(
    conn: Connection,
    doc_id: str = DOC_ID_DEFAULT,
    allowed_ids: Optional[Set[str]] = None,
    *,
    include_unindexed: bool = False,
    include_content: bool = True,
) -> List[Dict[str, Any]]:
    """Build an ordered sequence of longform items for rendering.

    Computes heading_level from saved parent relationships.
    Returns items in reading order.

    This function is read-only. Call :func:`ensure_all_items_indexed` explicitly
    from a trusted mutation path when the document should be auto-populated.
    With ``include_content=False``, read only outline metadata and reject an
    unreachable hierarchy instead of returning an apparently complete outline.

    Args:
        conn: SQLite connection.
        doc_id: Document ID to build sequence for.
        allowed_ids: Entries to render, with hidden ancestors skipped in display.
        include_unindexed: Project new content without writing metadata.
        include_content: Include description text and full attributes.

    Returns:
        List[Dict]: Ordered list of items with heading_level computed.
                    Each item includes: table, id, name, content, meta, heading_level.

    """
    items = read_all_longform_items(
        conn,
        doc_id,
        include_unindexed=include_unindexed,
        include_content=include_content,
    )
    children = _ordered_children(items)
    outline = list(_walk_outline(children.get(None, []), children))
    if not include_content and len(outline) != len(items):
        raise ValueError("Longform hierarchy contains unreachable records")
    return _project_outline(outline, allowed_ids)


def _project_outline(
    outline: list[tuple[dict, int]], allowed_ids: set[str] | None
) -> list[dict]:
    sequence = []
    # Each entry records the display parent and depth to pass on to its children.
    descendants: dict[str, tuple[str | None, int]] = {}
    for item, depth in outline:
        row_id = item["id"]
        parent_id = item["meta"].get("parent_id")
        if allowed_ids is not None:
            parent_id, depth = descendants.get(parent_id, (None, 0))
            if row_id not in allowed_ids:
                descendants[row_id] = (parent_id, depth)
                continue
            descendants[row_id] = (row_id, depth + 1)
        sequence.append(
            {
                "table": item["table"],
                "id": row_id,
                "name": item["name"],
                "content": item["content"],
                "meta": item["meta"],
                "display_parent_id": parent_id,
                "heading_level": min(depth + 1, 6),
                "lore_date": item.get("lore_date"),
                "lore_duration": item.get("lore_duration", 0.0),
            }
        )
    return sequence


def insert_or_update_longform_meta(
    conn: Connection,
    table: str,
    row_id: str,
    *,
    position: Any = ...,  # Use Ellipsis as sentinel
    parent_id: Any = ...,
    depth: Any = ...,
    title_override: Any = ...,
    doc_id: str = DOC_ID_DEFAULT,
) -> None:
    """Insert or update longform metadata for a specific row.

    Loads current attributes, updates longform metadata, and writes back.

    Args:
        conn: SQLite connection.
        table: Table name ("events" or "entities").
        row_id: Row ID to update.
        position: Optional position value (float). Use ... to skip updating.
        parent_id: Optional parent ID. Use ... to skip updating, None to clear.
        depth: Optional depth value (int). Use ... to skip updating.
        title_override: Optional title override. Use ... to skip updating.
        doc_id: Document ID.

    Raises:
        ValueError: If table is invalid or row not found.

    """
    _validate_table_name(table)

    # Read current attributes
    # Security: table name validated above, row_id is parameterized
    cursor = conn.execute(f"SELECT attributes FROM {table} WHERE id = ?", (row_id,))
    row = cursor.fetchone()
    if not row:
        raise ValueError(f"Row {row_id} not found in {table}")

    attrs = _safe_json_loads(row["attributes"])
    meta = _get_longform_meta(attrs, doc_id) or {}
    # An explicit add/move restores membership; automatic indexing skips exclusions.
    meta.pop("excluded", None)

    # Update metadata fields (only if not sentinel)
    if position is not ...:
        meta["position"] = position
    if parent_id is not ...:
        meta["parent_id"] = parent_id
    if depth is not ...:
        meta["depth"] = depth
    if title_override is not ...:
        meta["title_override"] = title_override

    # Set updated metadata
    attrs = _set_longform_meta(attrs, meta, doc_id)

    # Write back
    # Security: table name validated above, values are parameterized
    conn.execute(
        f"UPDATE {table} SET attributes = ? WHERE id = ?",
        (json.dumps(attrs), row_id),
    )
    logger.debug(f"Updated longform metadata for {table}.{row_id}")


def place_between_siblings_and_set_parent(
    conn: Connection,
    target_table: str,
    target_id: str,
    prev_sibling: Optional[Tuple[str, str]],
    next_sibling: Optional[Tuple[str, str]],
    parent_id: Optional[str],
    doc_id: str = DOC_ID_DEFAULT,
) -> None:
    """Place an item between two siblings and set its parent.

    Computes a gap position between prev_sibling and next_sibling.
    If no siblings, assigns a default position.

    Args:
        conn: SQLite connection.
        target_table: Table of the item to move.
        target_id: ID of the item to move.
        prev_sibling: Tuple of (table, id) for previous sibling, or None.
        next_sibling: Tuple of (table, id) for next sibling, or None.
        parent_id: Parent ID to set.
        doc_id: Document ID.

    """
    _validate_table_name(target_table)

    prev_pos = None
    next_pos = None

    # Get previous sibling position
    if prev_sibling:
        prev_table, prev_id = prev_sibling
        _validate_table_name(prev_table)
        # Security: table names validated above, IDs are parameterized
        cursor = conn.execute(
            f"SELECT attributes FROM {prev_table} WHERE id = ?", (prev_id,)
        )
        row = cursor.fetchone()
        if row:
            attrs = _safe_json_loads(row["attributes"])
            meta = _get_longform_meta(attrs, doc_id)
            if meta:
                prev_pos = meta.get("position")

    # Get next sibling position
    if next_sibling:
        next_table, next_id = next_sibling
        _validate_table_name(next_table)
        # Security: table name validated above, ID is parameterized
        cursor = conn.execute(
            f"SELECT attributes FROM {next_table} WHERE id = ?", (next_id,)
        )
        row = cursor.fetchone()
        if row:
            attrs = _safe_json_loads(row["attributes"])
            meta = _get_longform_meta(attrs, doc_id)
            if meta:
                next_pos = meta.get("position")

    new_position = _allocate_sibling_position(prev_pos, next_pos)
    if new_position is None:
        raise ValueError("No position is available between those siblings")
    if parent_id is None and not get_longform_meta(
        conn, target_table, target_id, doc_id
    ).get("parent_id"):
        updates: list[OutlineUpdate] = [
            ({"table": target_table, "id": target_id}, {"parent_id": None, "depth": 0})
        ]
    else:
        updates = reparent_updates(conn, target_table, target_id, parent_id, doc_id)
    updates[0][1]["position"] = new_position
    apply_outline_updates(conn, doc_id, updates)


def reindex_document_positions(conn: Connection, doc_id: str = DOC_ID_DEFAULT) -> None:
    """Reindex all positions to 100, 200, 300... in document order.

    Rebuilds the sequence and assigns clean positions with DEFAULT_POSITION_GAP.
    Useful to avoid float exhaustion after many insertions.

    Args:
        conn: SQLite connection.
        doc_id: Document ID.

    """
    ensure_all_items_indexed(conn, doc_id)
    sequence = build_longform_sequence(conn, doc_id)

    for idx, item in enumerate(sequence):
        new_position = (idx + 1) * DEFAULT_POSITION_GAP
        insert_or_update_longform_meta(
            conn,
            item["table"],
            item["id"],
            position=new_position,
            doc_id=doc_id,
        )

    logger.info(f"Reindexed {len(sequence)} items in document {doc_id}")


def _parent_depth(
    parent_id: str | None, parents: dict[str, str | None], forbidden: str
) -> int:
    depth = 0
    visited = {forbidden}
    while parent_id is not None:
        if parent_id in visited or parent_id not in parents:
            raise ValueError(
                "The destination is outside the reachable Longform outline"
            )
        visited.add(parent_id)
        depth += 1
        parent_id = parents[parent_id]
    return depth


def _reparent_updates(
    items: list[dict], table: str, row_id: str, parent_id: str | None
) -> list[OutlineUpdate]:
    children = _ordered_children(items)
    parents = {item["id"]: item["meta"].get("parent_id") for item in items}
    depth = _parent_depth(parent_id, parents, row_id)
    root = {"table": table, "id": row_id}
    updates: list[OutlineUpdate] = [(root, {"parent_id": parent_id, "depth": depth})]
    updates.extend(
        (item, {"depth": level})
        for item, level in _walk_outline([root], children, depth)
        if item is not root and item["meta"].get("depth") != level
    )
    return updates


def reparent_updates(
    conn: Connection, table: str, row_id: str, parent_id: str | None, doc_id: str
) -> list[OutlineUpdate]:
    """Plan a parent change and synchronize the affected subtree depths."""
    items = read_all_longform_items(conn, doc_id, include_content=False)
    return _reparent_updates(items, table, row_id, parent_id)


def _allocate_sibling_position(
    previous: float | None, following: float | None
) -> float | None:
    if previous is None and following is None:
        return DEFAULT_POSITION_GAP
    if previous is None:
        assert following is not None
        position = following - DEFAULT_POSITION_GAP
        if not position < following:
            position = math.nextafter(following, -math.inf)
    elif following is None:
        position = previous + DEFAULT_POSITION_GAP
        if not position > previous:
            position = math.nextafter(previous, math.inf)
    else:
        position = previous / 2 + following / 2
        if not previous < position < following:
            position = math.nextafter(previous, following)
    if (
        not math.isfinite(position)
        or (previous is not None and position <= previous)
        or (following is not None and position >= following)
    ):
        return None
    return position


def _placement_parent(
    placement: LongformPlacement, items: dict[str, dict]
) -> str | None:
    mode = placement["mode"]
    if mode == "root":
        return None
    target = items.get(placement["target_id"] or "")
    if target is None or target["table"] != placement["target_table"]:
        raise ValueError("The destination section is no longer in this document")
    parent = target["meta"].get("parent_id")
    if parent != placement["target_parent_id"]:
        raise ValueError("The destination section has moved")
    return target["id"] if mode == "inside" else parent


def _insertion_index(siblings: list[dict], placement: LongformPlacement) -> int:
    mode = placement["mode"]
    if mode in ("root", "inside"):
        return len(siblings)
    target_index = next(
        (i for i, item in enumerate(siblings) if item["id"] == placement["target_id"]),
        None,
    )
    if target_index is None:
        raise ValueError("Choose a sibling other than the section being moved")
    return target_index + (mode == "after")


def _position_updates(
    source: dict, siblings: list[dict], index: int
) -> list[OutlineUpdate]:
    previous = siblings[index - 1]["meta"].get("position", 0.0) if index else None
    following = (
        siblings[index]["meta"].get("position", 0.0) if index < len(siblings) else None
    )
    position = _allocate_sibling_position(previous, following)
    if position is not None:
        return [(source, {"position": position})]
    ordered = [*siblings[:index], source, *siblings[index:]]
    return [
        (item, {"position": i * DEFAULT_POSITION_GAP})
        for i, item in enumerate(ordered, 1)
        if item is source or item["meta"].get("position") != i * DEFAULT_POSITION_GAP
    ]


def placement_updates(
    conn: Connection,
    table: str,
    row_id: str,
    doc_id: str,
    expected_parent: str | None,
    placement: LongformPlacement,
) -> list[OutlineUpdate]:
    """Resolve placement against saved membership and plan one atomic edit."""
    items = read_all_longform_items(conn, doc_id, include_content=False)
    by_id = {item["id"]: item for item in items}
    source = by_id.get(row_id)
    if (
        source is None
        or source["table"] != table
        or source["meta"].get("parent_id") != expected_parent
    ):
        raise ValueError("The section has moved or is no longer in this document")
    parent = _placement_parent(placement, by_id)
    groups = _ordered_children(items)
    destination = groups.get(parent, [])
    siblings = [item for item in destination if item["id"] != row_id]
    index = _insertion_index(siblings, placement)
    if parent == expected_parent:
        old_index = destination.index(source)
        if placement["adjacent"] and (
            index - old_index != (-1 if placement["mode"] == "before" else 1)
        ):
            raise ValueError("The outline order changed before the move")
        if old_index == index:
            raise ValueError("The section is already in that position")
    elif placement["adjacent"]:
        raise ValueError("The adjacent section is no longer a sibling")

    positions = _position_updates(source, siblings, index)
    if parent == expected_parent:
        return positions
    updates = _reparent_updates(items, table, row_id, parent)
    root_patch = updates[0][1]
    return [
        (item, root_patch | patch) if item is source else (item, patch)
        for item, patch in positions
    ] + updates[1:]


def apply_outline_updates(
    conn: Connection, doc_id: str, updates: list[OutlineUpdate]
) -> None:
    """Apply planned metadata patches in the caller's transaction."""
    for item, patch in updates:
        insert_or_update_longform_meta(
            conn, item["table"], item["id"], doc_id=doc_id, **patch
        )


def promote_updates(
    conn: Connection, table: str, row_id: str, doc_id: str
) -> list[OutlineUpdate]:
    """Plan promotion beneath the selected section's grandparent."""
    parent_id = get_longform_meta(conn, table, row_id, doc_id).get("parent_id")
    if parent_id is None:
        return []
    items = read_all_longform_items(conn, doc_id, include_content=False)
    parent = next((item for item in items if item["id"] == parent_id), None)
    if parent is None:
        raise ValueError("The saved Longform parent is missing")
    return _reparent_updates(items, table, row_id, parent["meta"].get("parent_id"))


def demote_updates(
    conn: Connection, table: str, row_id: str, doc_id: str
) -> list[OutlineUpdate]:
    """Plan demotion beneath the preceding saved sibling."""
    items = read_all_longform_items(conn, doc_id, include_content=False)
    target = next(
        (item for item in items if (item["table"], item["id"]) == (table, row_id)),
        None,
    )
    if target is None:
        return []
    siblings = _ordered_children(items)[target["meta"].get("parent_id")]
    index = siblings.index(target)
    if index == 0:
        return []
    return _reparent_updates(items, table, row_id, siblings[index - 1]["id"])


def promote_item(
    conn: Connection, table: str, row_id: str, doc_id: str = DOC_ID_DEFAULT
) -> None:
    """Lift the selected section one level and synchronize subtree depths."""
    apply_outline_updates(conn, doc_id, promote_updates(conn, table, row_id, doc_id))


def demote_item(
    conn: Connection, table: str, row_id: str, doc_id: str = DOC_ID_DEFAULT
) -> None:
    """Nest the selected section beneath the preceding sibling."""
    _validate_table_name(table)
    apply_outline_updates(conn, doc_id, demote_updates(conn, table, row_id, doc_id))


def membership_removal_updates(
    conn: Connection, table: str, row_id: str, doc_id: str = DOC_ID_DEFAULT
) -> list[OutlineUpdate]:
    """Plan lifting a removed section's descendants while keeping reading order.

    Commands own the transaction and exact undo snapshots for these updates.
    Other documents and authored metadata fields are left intact.
    """
    meta = capture_longform_metadata(conn, table, row_id, doc_id)["metadata"]
    if meta is None:
        return []
    items = read_all_longform_items(conn, doc_id, include_content=False)
    groups = _ordered_children(items)
    children = groups.get(row_id, [])
    if not children:
        return []
    parent_id = meta.get("parent_id")
    parents = {item["id"]: item["meta"].get("parent_id") for item in items}
    depth = _parent_depth(parent_id, parents, row_id)
    position = meta.get("position", 0.0)
    next_position = next(
        (
            sibling["meta"].get("position", 0.0)
            for sibling in groups.get(parent_id, [])
            if sibling["meta"].get("position", 0.0) > position
        ),
        position + DEFAULT_POSITION_GAP,
    )
    updates: list[OutlineUpdate] = []
    for index, child in enumerate(children):
        patch = {
            "parent_id": parent_id,
            "position": position + (next_position - position) * index / len(children),
            "depth": depth,
        }
        updates.append((child, patch))
        updates.extend(
            (item, {"depth": level})
            for item, level in _walk_outline(
                groups.get(child["id"], []), groups, depth + 1
            )
            if item["meta"].get("depth") != level
        )
    return updates


def remove_from_longform(
    conn: Connection, table: str, row_id: str, doc_id: str = DOC_ID_DEFAULT
) -> None:
    """Deliberately exclude a row from automatic Longform inclusion.

    The row remains in the database but is no longer part of the longform document.

    Args:
        conn: SQLite connection.
        table: Table name.
        row_id: Row ID.
        doc_id: Document ID.

    """
    _validate_table_name(table)

    # Security: table name validated above, row_id is parameterized
    cursor = conn.execute(f"SELECT attributes FROM {table} WHERE id = ?", (row_id,))
    row = cursor.fetchone()
    if not row:
        logger.warning(f"Cannot remove: row {row_id} not found in {table}")
        return

    attrs = _safe_json_loads(row["attributes"])
    meta = (_get_longform_meta(attrs, doc_id) or {}).copy()
    meta["excluded"] = True
    attrs = _set_longform_meta(attrs, meta, doc_id)

    # Security: table name validated above, values are parameterized
    conn.execute(
        f"UPDATE {table} SET attributes = ? WHERE id = ?",
        (json.dumps(attrs), row_id),
    )
    logger.debug(f"Removed longform metadata from {table}.{row_id}")


def export_longform_to_markdown(conn: Connection, doc_id: str = DOC_ID_DEFAULT) -> str:
    """Export the longform document to Markdown format.

    Includes HTML comments with ID markers for traceability.

    Args:
        conn: SQLite connection.
        doc_id: Document ID.

    Returns:
        str: Markdown-formatted document.

    """
    from src.services.transfer_document import document_snapshot

    ensure_all_items_indexed(conn, doc_id)
    sequence = build_longform_sequence(conn, doc_id)
    document = document_snapshot(
        sequence, {"title": f"Longform Document: {doc_id}"}, ""
    )
    return str(document["markdown"])
