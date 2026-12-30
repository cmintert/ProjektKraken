"""Revisions of the saved map resources that an assistant change depends on.

Each covers one resource, so an unrelated edit elsewhere on a map does not
invalidate a proposal. Times of saving are left out, because undo and redo
restore the same content at a later time.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any

from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map
from src.core.marker import MapFeature
from src.core.mcp_access import McpFailure
from src.services.db_service import DatabaseService

# Layers have their own revision. Painted detail does not move coordinates.
_OTHER_RESOURCES = {"layers", "raster_layers", "snapshots", "raster_snapshots"}


def _digest(value: Any) -> str:
    # Saved attributes from older worlds may hold numbers that strict JSON refuses.
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def shape_revision(geometry: Any) -> str:
    """Identify one complete shape, whatever feature or state it belongs to."""
    return _digest(["shape", geometry])


def map_revision(world: str, item: Map) -> str:
    """Cover the map record and the image its coordinates refer to."""
    attributes = {
        key: value
        for key, value in item.attributes.items()
        if key not in _OTHER_RESOURCES
    }
    return _digest(
        [world, "map", item.id, item.name, item.description, item.image_path]
        + [attributes]
    )


def layers_revision(world: str, item: Map) -> str:
    """Cover the complete layer tree, except which groups are folded open."""

    def saved(node: dict[str, Any]) -> dict[str, Any]:
        return {
            **{key: value for key, value in node.items() if key != "expanded"},
            "children": [saved(child) for child in node["children"]],
        }

    tree = saved(item.layers.to_dict()) if item.layers else None
    return _digest([world, "map_layers", item.id, tree])


def feature_revision(world: str, feature: MapFeature, image: str) -> str:
    """Cover one feature and the image its coordinates refer to."""
    fields = feature.to_dict()
    for name in ("created_at", "modified_at"):
        fields.pop(name, None)
    return _digest([world, "map_feature", image, fields])


def state_revision(world: str, state: FeatureGeometryState) -> str:
    """Cover one dated state with its date, Event link and geometry."""
    fields = state.to_dict()
    for name in ("created_at", "modified_at"):
        fields.pop(name, None)
    return _digest([world, "map_state", fields])


def states_revision(
    world: str, feature_id: str, states: Sequence[FeatureGeometryState]
) -> str:
    """Cover every dated state of a feature, because their dates may collide."""
    return _digest(
        [world, "map_feature_states", feature_id]
        + sorted(state_revision(world, state) for state in states)
    )


def find_state(
    db: DatabaseService, state_id: str
) -> tuple[MapFeature, FeatureGeometryState] | None:
    """Return a dated state and the feature that owns it."""
    row = (
        db.require_connection()
        .execute(
            "SELECT marker_id FROM feature_geometry_states WHERE id=?", (state_id,)
        )
        .fetchone()
    )
    feature = db.get_marker(row[0]) if row else None
    if feature is None:
        return None
    states = db.feature_geometry_repo.get_states(feature.id)
    return next((feature, state) for state in states if state.id == state_id)


def spatial_revision(
    db: DatabaseService, world: str, kind: str, identifier: str
) -> str:
    """Return the current revision of one saved map resource."""
    if kind in ("map", "map_layers"):
        item = db.get_map(identifier)
        if item is None:
            raise McpFailure("CONFLICT", "MISSING_MAP")
        calculate = map_revision if kind == "map" else layers_revision
        return calculate(world, item)
    if kind == "map_state":
        found = find_state(db, identifier)
        if found is None:
            raise McpFailure("CONFLICT", "MISSING_STATE")
        return state_revision(world, found[1])
    feature = db.get_marker(identifier)
    if feature is None:
        raise McpFailure("CONFLICT", "MISSING_FEATURE")
    if kind == "map_feature_states":
        states = db.feature_geometry_repo.get_states(identifier)
        return states_revision(world, identifier, states)
    owner = db.get_map(feature.map_id)
    return feature_revision(world, feature, owner.image_path if owner else "")
