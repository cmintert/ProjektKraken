"""Canonical saved map facts and date projections, without repository repair writes."""

import json
import math
from collections.abc import Callable
from dataclasses import asdict, fields
from typing import Any

from src.core.event_binding import describe_link, format_moment
from src.core.event_timing.solver import resolve_world
from src.core.feature_geometry_state import resolve_feature_geometry
from src.core.map import Map, resolve_layer_temporal_validity
from src.core.map_constants import MAP_LAYER_TYPE_GROUP
from src.core.map_layer_tree import locate_feature, walk
from src.core.marker import MapFeature
from src.core.marker_appearance import MARKER_ICON_ID_ATTRIBUTE
from src.core.mcp_access import PAGE_SIZE, McpFailure
from src.core.trajectory import (
    apply_trajectory_metadata,
    interpolate_position,
    mfjson_to_keyframes,
)
from src.services.context_read_inputs import (
    checkpoint,
    timing_component_ids,
    timing_references,
)
from src.services.db_service import DatabaseService
from src.services.marker_icon_catalog import MarkerIconCatalog
from src.services.mcp_image_variants import image_variants
from src.services.mcp_map_geometry import geometry_summary
from src.services.mcp_public import public_projection
from src.services.mcp_sections import SECTION_BYTES, section_page
from src.services.mcp_spatial_baselines import (
    feature_revision,
    layers_revision,
    map_revision,
    state_revision,
    states_revision,
)
from src.services.mcp_temporal import calendar_converter
from src.services.repositories.icon_library_repository import IconLibraryRepository

_COORDINATES = {
    "frame": "normalized_map_image",
    "x": "0 at the left edge to 1 at the right edge",
    "y": "0 at the top edge to 1 at the bottom edge",
}
# The rest of a row must still fit beside its shape.
_ROW_BYTES = SECTION_BYTES - 1000


def icon_catalog(db: DatabaseService) -> MarkerIconCatalog:
    """Load bundled and project icons without changing the world."""
    return MarkerIconCatalog.load(
        db.world_root, IconLibraryRepository(db.require_connection()).read()
    )


def marker_icons(db: DatabaseService, category: Any = None) -> list[dict[str, Any]]:
    """List icons by stable ID, without artwork or file locations."""
    return [
        {
            "id": icon.id,
            "name": icon.name,
            "category": icon.category,
            "source": icon.source.value,
        }
        for icon in icon_catalog(db).definitions
        if category is None or icon.category == category
    ]


def _icon(catalog: MarkerIconCatalog, marker: MapFeature) -> dict[str, Any]:
    chosen = marker.attributes.get(MARKER_ICON_ID_ATTRIBUTE)
    found = catalog.resolve_id(chosen)
    shown = found or catalog.default_definition()
    return {
        "id": shown.id,
        "name": shown.name,
        "chosen": found is not None,
        **({"missing_id": chosen} if chosen and found is None else {}),
    }


def _fit(row: dict[str, Any]) -> dict[str, Any]:
    """Replace a shape that cannot fit into any page by how to read it."""
    for holder in (row, row.get("resolved_geometry")):
        if not isinstance(holder, dict) or not holder.get("geometry"):
            continue
        if len(json.dumps(row).encode()) > _ROW_BYTES:
            holder["geometry_omitted"] = geometry_summary(holder.pop("geometry"))
    return row


def _metadata(item: Map, world: str) -> dict[str, Any]:
    width: Any = item.attributes.get("width_meters")
    calibrated = bool(
        type(width) in (int, float) and math.isfinite(width) and width > 0
    )
    # An unmeasured map stores a placeholder that must not read as a distance.
    hidden = {"layers", "raster_layers", "snapshots", "raster_snapshots"} | (
        set() if calibrated else {"width_meters"}
    )
    return {
        "id": item.id,
        "expected_revision": map_revision(world, item),
        "expected_layers_revision": layers_revision(world, item),
        "name": item.name,
        "description_excerpt": item.description[:400],
        "description_length": len(item.description),
        "coordinates": {
            **_COORDINATES,
            "calibrated": calibrated,
            "width_meters": width if calibrated else None,
        },
        "attributes": {
            key: value for key, value in item.attributes.items() if key not in hidden
        },
        "image_variants": image_variants(item)[:PAGE_SIZE],
        "image_variants_complete": len(image_variants(item)) <= PAGE_SIZE,
        "image_available": bool(item.image_path),
    }


def feature_states(
    db: DatabaseService, item: Map, args: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read every dated state of a feature with the Event it follows."""
    feature = db.get_marker(str(args.get("feature_id", "")))
    if feature is None or feature.map_id != item.id:
        raise McpFailure("NOT_FOUND", "MISSING_FEATURE")
    world, converter = args.get("_world", ""), calendar_converter(db)
    states = db.feature_geometry_repo.get_states(feature.id)
    rows = []
    for state in states:
        link, event = state.event_binding, None
        if link is not None:
            followed = db.get_event(link.event_id)
            name = followed.name if followed else "a missing Event"
            event = {
                **link.to_dict(),
                "event_name": name if followed else None,
                "description": describe_link(link, name),
            }
        rows.append(
            _fit(
                {
                    "id": state.id,
                    "feature_id": feature.id,
                    "expected_revision": state_revision(world, state),
                    "effective_date": state.effective_date,
                    "effective_date_text": format_moment(
                        state.effective_date, converter
                    ),
                    "event": event,
                    "anchor": [state.anchor_x, state.anchor_y],
                    "geometry": state.geometry,
                }
            )
        )
    return rows, {
        "expected_states_revision": states_revision(world, feature.id, states)
    }


def feature_at(db: DatabaseService, marker: MapFeature, day: float) -> dict[str, Any]:
    """Keep saved geometry separate from date-resolved geometry and its source."""
    if marker.is_path or marker.is_region:
        return {
            "geometry_evaluation": "at_lore_day",
            "resolved_geometry": asdict(
                resolve_feature_geometry(
                    marker, db.feature_geometry_repo.get_states(marker.id), day
                )
            ),
        }
    try:
        snapshot = db.get_marker_trajectory_snapshot(marker.map_id, marker.object_id)
        if snapshot is None:
            return {
                "position_evaluation": "saved_base",
                "position": [marker.x, marker.y],
            }
        frames = mfjson_to_keyframes(json.loads(snapshot["trajectory"]))
        frames, modes, _ = apply_trajectory_metadata(
            frames, json.loads(snapshot["properties"] or "{}")
        )
        return {
            "position_evaluation": "at_lore_day",
            "trajectory_id": snapshot["id"],
            "position": interpolate_position(
                frames, day, segment_modes=modes, base_position=(marker.x, marker.y)
            ),
        }
    except (ValueError, TypeError, KeyError, IndexError):
        return {"position_evaluation": "unresolved", "position": None}


def read_map_facts(
    db: DatabaseService, args: dict[str, Any], expired: Callable[[], bool]
) -> Any:
    """Read a map section independently of the UI selection and viewport."""
    item = db.get_map(str(args.get("map_id", "")))
    if item is None:
        raise McpFailure("NOT_FOUND")
    day, section = args.get("lore_day"), args.get("section")
    if day is not None and (type(day) not in {int, float} or not math.isfinite(day)):
        raise McpFailure("INVALID_DATE")
    if section == "description":
        return item.description
    if section == "images":
        return image_variants(item)
    if section == "metadata":
        return _metadata(item, args.get("_world", ""))
    anchors: dict[str, Any] = {}
    if day is not None and item.layers is not None:
        ids = timing_component_ids(
            db, timing_references(item.layers.to_dict()), expired
        )
        events = [
            event for identifier in sorted(ids) if (event := db.get_event(identifier))
        ]
        anchors = resolve_world(events, calendar_converter(db), expired).anchors()
    if section == "layers":
        return _layers(db, item, day, anchors, expired)
    features = {"markers": "point", "paths": "path", "regions": "region"}
    if section not in features:
        raise McpFailure("INVALID_INPUT")
    rows = []
    markers = (
        db.get_markers_for_map(item.id)
        if "_feature_ids" not in args
        else [
            marker
            for identifier in args["_feature_ids"]
            if (marker := db.get_marker(identifier)) is not None
        ]
    )
    catalog = icon_catalog(db) if section == "markers" else None
    for marker in markers:
        checkpoint(expired)
        if marker.feature_type == features[section]:
            row = marker.to_dict()
            row["geometry_evaluation"] = "saved"
            placed = locate_feature(item.layers, marker)
            row.update(_authoring_facts(db, args.get("_world", ""), item, marker))
            row["layer_id"] = placed[1].id if placed and placed[1] else None
            if catalog is not None:
                row["icon"] = _icon(catalog, marker)
            if day is not None:
                row.update(feature_at(db, marker, day))
                node_id = placed[0].id if placed else marker.id
                row.update(_validity(db, item, node_id, day, anchors))
            rows.append(_fit(row))
    return sorted(rows, key=lambda row: row["id"])


def _authoring_facts(
    db: DatabaseService, world: str, item: Map, marker: MapFeature
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "expected_revision": feature_revision(world, marker, item.image_path)
    }
    if marker.is_path or marker.is_region:
        states = db.feature_geometry_repo.get_states(marker.id)
        facts["expected_states_revision"] = states_revision(world, marker.id, states)
        facts["state_count"] = len(states)
    return facts


def feature_page(
    db: DatabaseService,
    args: dict[str, Any],
    expired: Callable[[], bool],
    offset: int,
    limit: int,
) -> tuple[dict[str, Any], int | None]:
    """Read only one map-feature candidate page, not every geometry on the map."""
    feature_type = {"markers": "point", "paths": "path", "regions": "region"}[
        args["section"]
    ]
    connection = db.require_connection()
    ids = [
        row[0]
        for row in connection.execute(
            "SELECT id FROM markers WHERE map_id=? AND feature_type=? ORDER BY id LIMIT ? OFFSET ?",
            (args["map_id"], feature_type, limit + 1, offset),
        )
    ]
    rows = read_map_facts(db, {**args, "_feature_ids": ids[:limit]}, expired)
    data, _ = section_page(public_projection(rows), 0, limit)
    count = connection.execute(
        "SELECT count(*) FROM markers WHERE map_id=? AND feature_type=?",
        (args["map_id"], feature_type),
    ).fetchone()[0]
    until = offset + len(data["rows"])
    data.update(offset=offset, total_length=count)
    return data, until if until < count else None


def _validity(
    db: DatabaseService, item: Map, node_id: str, day: float, anchors: dict[str, Any]
) -> dict[str, Any]:
    if item.layers is None:
        return {}
    return {
        "temporal_validity": asdict(
            resolve_layer_temporal_validity(
                item.layers, node_id, day, calendar_converter(db), anchors=anchors
            )
        )
    }


def _layers(
    db: DatabaseService,
    item: Map,
    day: float | None,
    anchors: dict[str, Any],
    expired: Callable[[], bool],
) -> list[dict[str, Any]]:
    if item.layers is None:
        return []
    rows = []
    owners = {}
    for marker in db.get_markers_for_map(item.id):
        owners.update({marker.id: marker.id, marker.object_id: marker.id})
    for node, parent in walk(item.layers):
        checkpoint(expired)
        row = {
            field.name: getattr(node, field.name)
            for field in fields(node)
            if field.name not in {"children", "virtual"}
        }
        row["parent_id"] = parent.id if parent else None
        row["feature_id"] = owners.get(node.id)
        row["accepts_features"] = (
            parent is not None and node.layer_type == MAP_LAYER_TYPE_GROUP
        )
        if day is not None:
            row.update(_validity(db, item, node.id, day, anchors))
        rows.append(row)
    return rows
