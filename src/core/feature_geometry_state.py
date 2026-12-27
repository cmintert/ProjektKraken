"""Temporal replacement geometry for path and region map features."""

from __future__ import annotations

import copy
import math
import time
import uuid
from bisect import bisect_right
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal, Sequence

from src.core.event_binding import EventBinding
from src.core.marker import FEATURE_TYPE_PATH, FEATURE_TYPE_REGION, MapFeature
from src.core.region_geometry import (
    Geometry,
    Ring,
    feature_anchor,
    geometry_rings,
    map_rings,
    ring_points,
)
from src.core.region_multipart import RegionGeometry

GeometrySource = Literal["base", "dated"]


def lore_second(date: float) -> int:
    """Return the whole second a date rounds to, counted from day zero.

    Dates calculated separately can differ by a tiny fraction, so two states of
    one feature count as simultaneous when this matches.
    """
    return round(Fraction(date) * 86400)


def validate_feature_geometry(feature_type: str, geometry: Geometry) -> None:
    """Validate geometry that is about to be written; never repair it.

    Stored outlines from older builds may fail these rules. They stay loadable,
    so call this only for geometry that a write introduces or changes.

    Args:
        feature_type: Map feature discriminator.
        geometry: The incoming payload, before any decoder converts it.

    Raises:
        ValueError: If the feature type, structure or coordinates are invalid.
    """
    minimum = 2 if feature_type == FEATURE_TYPE_PATH else 3
    if feature_type not in {FEATURE_TYPE_PATH, FEATURE_TYPE_REGION}:
        raise ValueError("Only paths and regions have editable geometry.")
    if isinstance(geometry, list):
        if len(geometry) < minimum:
            raise ValueError(
                f"{feature_type.title()} geometry requires at least {minimum} vertices."
            )
        _validate_vertices(geometry)
        if feature_type == FEATURE_TYPE_PATH:
            return
    elif feature_type != FEATURE_TYPE_REGION:
        raise ValueError("Only regions can have holes or several parts.")
    region = RegionGeometry.from_geometry(geometry)
    for ring in geometry_rings(geometry):
        _validate_vertices(ring)
    if len(region.parts) == 1 and isinstance(geometry, dict) and "polygons" in geometry:
        raise ValueError("A region with one part must use the one-part format.")
    region.validated()


def _validate_vertices(ring: Ring) -> None:
    for point in ring:
        if not isinstance(point, dict) or set(point) != {"x", "y"}:
            raise ValueError("Every geometry vertex must contain only x and y.")
        x, y = point["x"], point["y"]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (x, y)):
            raise ValueError("Geometry coordinates must be numbers.")
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Geometry coordinates must be finite.")
        if not 0.0 <= x <= 1.0 or not 0.0 <= y <= 1.0:
            raise ValueError("Geometry coordinates must be between 0.0 and 1.0.")


def same_geometry(first: Any, second: Any) -> bool:
    """Compare payloads without Python's equality of booleans and numbers."""
    if isinstance(first, dict) and isinstance(second, dict):
        return first.keys() == second.keys() and all(
            same_geometry(value, second[key]) for key, value in first.items()
        )
    if isinstance(first, list) and isinstance(second, list):
        return len(first) == len(second) and all(map(same_geometry, first, second))
    if isinstance(first, bool) != isinstance(second, bool):
        return False
    return first is second or bool(first == second)


def validate_marker_geometry(
    marker: MapFeature, previous: MapFeature | None = None
) -> None:
    """Validate region geometry a marker write introduces or changes.

    Raises:
        ValueError: If changed geometry is invalid for the marker's type.
    """
    # Storage writes every empty geometry as NULL, so all empty values are equal.
    if (
        previous is not None
        and marker.feature_type == previous.feature_type
        and same_geometry(marker.geometry or None, previous.geometry or None)
    ):
        return
    if marker.is_region or (marker.geometry and isinstance(marker.geometry, dict)):
        validate_feature_geometry(marker.feature_type, marker.geometry or [])


def calculate_feature_anchor(geometry: Geometry) -> tuple[float, float]:
    """Return the stored anchor position for a geometry."""
    return feature_anchor(geometry)


@dataclass(frozen=True)
class FeatureGeometryState:
    """A complete geometry that becomes effective at one lore date."""

    marker_id: str
    effective_date: float
    geometry: Geometry
    anchor_x: float
    anchor_y: float
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: float = field(default_factory=time.time)
    modified_at: float = field(default_factory=time.time)
    event_binding: EventBinding | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe independent snapshot.

        The Event link appears only when there is one. Undo history compares
        whole snapshots, and older history has no such key.
        """
        result = {
            "id": self.id,
            "marker_id": self.marker_id,
            "effective_date": self.effective_date,
            "geometry": copy.deepcopy(self.geometry),
            "anchor_x": self.anchor_x,
            "anchor_y": self.anchor_y,
            "created_at": self.created_at,
            "modified_at": self.modified_at,
        }
        if self.event_binding is not None:
            result["event_binding"] = self.event_binding.to_dict()
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FeatureGeometryState":
        """Reconstruct a state from a repository or command snapshot."""
        geometry = map_rings(
            data["geometry"],
            lambda ring: [{"x": x, "y": y} for x, y in ring_points(ring)],
        )
        binding = data.get("event_binding")
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            marker_id=str(data["marker_id"]),
            effective_date=float(data["effective_date"]),
            geometry=geometry,
            anchor_x=float(data["anchor_x"]),
            anchor_y=float(data["anchor_y"]),
            created_at=float(data.get("created_at", time.time())),
            modified_at=float(data.get("modified_at", time.time())),
            event_binding=EventBinding.from_dict(binding) if binding else None,
        )


@dataclass(frozen=True)
class ResolvedFeatureGeometry:
    """The geometry and provenance selected for one playhead date."""

    geometry: Geometry
    anchor_x: float
    anchor_y: float
    source_type: GeometrySource
    state_id: str | None = None
    effective_date: float | None = None


def resolve_feature_geometry(
    marker: MapFeature,
    states: Sequence[FeatureGeometryState],
    playhead_date: float,
) -> ResolvedFeatureGeometry:
    """Resolve Base Geometry or the latest dated replacement at the playhead."""
    ordered = sorted(states, key=lambda state: state.effective_date)
    index = bisect_right(
        [state.effective_date for state in ordered], float(playhead_date)
    )
    if index == 0:
        return ResolvedFeatureGeometry(
            geometry=copy.deepcopy(marker.geometry or []),
            anchor_x=float(marker.x),
            anchor_y=float(marker.y),
            source_type="base",
        )
    state = ordered[index - 1]
    return ResolvedFeatureGeometry(
        geometry=copy.deepcopy(state.geometry),
        anchor_x=state.anchor_x,
        anchor_y=state.anchor_y,
        source_type="dated",
        state_id=state.id,
        effective_date=state.effective_date,
    )
