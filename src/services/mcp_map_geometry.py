"""Read a saved shape of any size in parts, without losing a vertex."""

from __future__ import annotations

import json
from typing import Any

from src.core.mcp_access import McpFailure
from src.core.region_geometry import Geometry, Ring, geometry_rings
from src.services.db_service import DatabaseService
from src.services.mcp_sections import SECTION_BYTES
from src.services.mcp_spatial_baselines import find_state, shape_revision

# Leaves room for the fields around the vertices.
_VERTEX_BYTES = SECTION_BYTES - 4000
_SEGMENT_BYTES = 80


def _addressed(geometry: Geometry) -> list[tuple[int, int | None, Ring]]:
    """Name the part and hole of every ring, in stored order."""
    if isinstance(geometry, list):
        return [(0, None, geometry)]
    parts = geometry["polygons"] if "polygons" in geometry else [geometry]
    return [
        (index, hole, ring)
        for index, part in enumerate(parts)
        for hole, ring in enumerate([part["outer"], *part["holes"]], start=-1)
    ]


def _format(geometry: Geometry) -> str:
    if isinstance(geometry, list):
        return "outline"
    return "polygons" if "polygons" in geometry else "outer_and_holes"


def geometry_summary(geometry: Geometry) -> dict[str, Any]:
    """Describe a shape that does not fit into the row it belongs to."""
    rings = _addressed(geometry)
    return {
        "reason": "SHAPE_TOO_LARGE_FOR_THIS_ROW",
        "format": _format(geometry),
        "parts": len({part for part, _, _ in rings}),
        "holes": sum(hole is not None and hole >= 0 for _, hole, _ in rings),
        "vertices": sum(len(ring) for ring in geometry_rings(geometry)),
        "read_with": "read_map_geometry",
    }


def _saved_geometry(db: DatabaseService, args: dict[str, Any]) -> Geometry:
    feature = db.get_marker(str(args.get("feature_id", "")))
    if feature is None:
        raise McpFailure("NOT_FOUND")
    geometry = feature.geometry
    if args.get("state_id") is not None:
        found = find_state(db, str(args["state_id"]))
        if found is None or found[0].id != feature.id:
            raise McpFailure("NOT_FOUND")
        geometry = found[1].geometry
    if not (feature.is_path or feature.is_region):
        raise McpFailure("INVALID_INPUT", "GEOMETRY_TYPE")
    return geometry or []


def read_geometry(db: DatabaseService, args: dict[str, Any]) -> dict[str, Any]:
    """Return the next vertices of one shape, bound to its exact revision.

    Raises:
        McpFailure: SHAPE_CHANGED if the shape is no longer the one the reader
            started with. Parts of two versions must never be combined.
    """
    offset, expected = args.get("offset", 0), args.get("shape_revision")
    if type(offset) is not int or offset < 0 or (offset and expected is None):
        raise McpFailure("INVALID_INPUT")
    geometry = _saved_geometry(db, args)
    revision = shape_revision(geometry)
    if expected is not None and expected != revision:
        raise McpFailure("CONFLICT", "SHAPE_CHANGED")
    rings = _addressed(geometry)
    total = sum(len(ring) for _, _, ring in rings)
    if offset > total:
        raise McpFailure("INVALID_INPUT")
    segments: list[dict[str, Any]] = []
    skip, used, until = offset, 0, offset
    for part, hole, ring in rings:
        if skip >= len(ring) > 0:
            skip -= len(ring)
            continue
        points: list[list[float]] = []
        for vertex in ring[skip:]:
            point = [vertex["x"], vertex["y"]]
            used += len(json.dumps(point)) + 2
            if used > _VERTEX_BYTES:
                break
            points.append(point)
        if points or not ring:
            segment: dict[str, Any] = {"part": part, "ring": "outer"}
            if hole is not None and hole >= 0:
                segment.update(ring="hole", hole=hole)
            segments.append({**segment, "start": skip, "points": points})
            until += len(points)
            used += _SEGMENT_BYTES
        if used > _VERTEX_BYTES:
            break
        skip = 0
    done = until >= total
    return {
        "feature_id": args["feature_id"],
        "state_id": args.get("state_id"),
        "format": _format(geometry),
        "shape_revision": revision,
        "segments": segments,
        "offset": offset,
        "until": until,
        "total_length": total,
        "next_offset": None if done else until,
        "done": done,
        "partial": not done,
        "provenance": {"kind": "saved", "section": "read_map_geometry"},
    }
