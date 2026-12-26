"""Regions made of one or more parts, and the merge of parts that share ground.

A part has no identity of its own. One part encodes in the historical region
formats, so only regions with two or more parts use the multipart payload.
Nothing here repairs a shape: ``validated`` rejects, and ``merge_parts`` returns
a new value for the caller to disclose before it is saved.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypedDict

from src.core.region_geometry import (
    Geometry,
    Point,
    RegionPayload,
    RegionPolygon,
    feature_anchor,
)

if TYPE_CHECKING:
    from shapely.geometry import MultiPolygon, Polygon


class MultiRegionPayload(TypedDict):
    """Stored region with two or more parts."""

    polygons: list[RegionPayload]


RegionValue = Geometry | MultiRegionPayload


class RegionPartError(ValueError):
    """A creator-facing error that names the zero-based parts at fault."""

    def __init__(self, parts: tuple[int, ...], reason: str) -> None:
        """Number the parts from one in the message."""
        names = " and ".join(str(index + 1) for index in parts)
        super().__init__(f"Part{'s' if len(parts) > 1 else ''} {names}: {reason}")
        self.parts = parts


@dataclass(frozen=True)
class RegionGeometry:
    """An ordered set of filled polygons belonging to one region."""

    parts: tuple[RegionPolygon, ...]

    def __post_init__(self) -> None:
        """A region without any part is not a region."""
        if not self.parts:
            raise ValueError("A region needs at least one part.")

    @classmethod
    def from_geometry(cls, geometry: Any) -> "RegionGeometry":
        """Decode a ring, a holed polygon or a multipart payload.

        Raises:
            ValueError: If the payload has none of the three stored shapes.
        """
        try:
            if isinstance(geometry, dict) and "polygons" in geometry:
                if set(geometry) != {"polygons"}:
                    raise ValueError("Unexpected keys beside the region parts.")
                return cls(tuple(map(_decode_part, geometry["polygons"])))
            if isinstance(geometry, dict):
                return cls((_decode_part(geometry),))
            return cls((RegionPolygon.from_geometry(geometry),))
        except (KeyError, TypeError) as exc:
            raise ValueError("Unrecognized region geometry.") from exc

    def to_geometry(self) -> RegionValue:
        """Encode, keeping the historical formats for a single part."""
        if len(self.parts) == 1:
            return self.parts[0].to_geometry()
        payloads: list[RegionPayload] = []
        for part in self.parts:
            encoded = part.to_geometry()
            payloads.append(
                {"outer": encoded, "holes": []}
                if isinstance(encoded, list)
                else encoded
            )
        return {"polygons": payloads}

    @property
    def area(self) -> float:
        """Return the filled area of all parts in normalized coordinates."""
        return math.fsum(part.area for part in self.parts)

    def perimeter(self, width: float, height: float) -> float:
        """Measure every outside border and hole rim."""
        return math.fsum(part.perimeter(width, height) for part in self.parts)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Return (min_x, min_y, max_x, max_y) over all parts."""
        xs, ys = zip(*(point for part in self.parts for point in part.outer))
        return (min(xs), min(ys), max(xs), max(ys))

    def anchor(self) -> Point:
        """Anchor a single part as before, otherwise inside the largest part."""
        if len(self.parts) == 1:
            return feature_anchor(self.parts[0].to_geometry())
        # max() keeps the first of equally large parts.
        largest = max(self.parts, key=lambda part: part.area)
        point = largest.validated().representative_point()
        return (float(point.x), float(point.y))

    def validated(self) -> "Polygon | MultiPolygon":
        """Construct a GEOS shape without merging or repairing anything.

        Raises:
            RegionPartError: If a part is invalid or two parts share ground.
        """
        from shapely.geometry import MultiPolygon

        shapes = _validated_parts(self.parts)
        for first, second in _sharing_pairs(shapes):
            raise RegionPartError(
                (first, second), "Parts must not overlap or share a border."
            )
        if len(shapes) == 1:
            return shapes[0]
        return MultiPolygon(shapes)


@dataclass(frozen=True)
class MergeResult:
    """The canonical region and the groups of input parts that were combined."""

    geometry: RegionGeometry
    merged: tuple[tuple[int, ...], ...] = ()


def merge_parts(geometry: RegionGeometry) -> MergeResult:
    """Combine valid parts that share area or a length of border.

    Parts that touch only at points stay separate. A part that needs no merge
    keeps its authored coordinates exactly.

    Raises:
        RegionPartError: If a part is invalid, or a merge yields an outline
            that a region may not have, such as a hole touching the border.
    """
    from shapely import normalize, union_all
    from shapely.geometry import Polygon

    shapes = _validated_parts(geometry.parts)
    groups = _groups(len(shapes), _sharing_pairs(shapes))
    parts: list[RegionPolygon] = []
    merged: list[tuple[int, ...]] = []
    for group in groups:
        if len(group) == 1:
            parts.append(geometry.parts[group[0]])
            continue
        union = normalize(union_all([shapes[index] for index in group]))
        if not isinstance(union, Polygon):
            raise RegionPartError(group, "These parts cannot be merged into one.")
        part = _part_from_shape(union)
        try:
            part.validated()
        except ValueError as exc:
            raise RegionPartError(group, f"Merging is not possible. {exc}") from exc
        parts.append(part)
        merged.append(group)
    result = RegionGeometry(tuple(parts))
    result.validated()
    return MergeResult(result, tuple(merged))


def _decode_part(payload: Any) -> RegionPolygon:
    if set(payload) != {"outer", "holes"}:
        raise ValueError("Each region part needs an outer ring and a hole list.")
    return RegionPolygon.from_geometry(payload)


def _validated_parts(parts: tuple[RegionPolygon, ...]) -> list["Polygon"]:
    shapes = []
    for index, part in enumerate(parts):
        try:
            shapes.append(part.validated())
        except ValueError as exc:
            raise RegionPartError((index,), str(exc)) from exc
    return shapes


def _sharing_pairs(shapes: list["Polygon"]) -> list[tuple[int, int]]:
    """List pairs whose interiors intersect or whose borders share a length."""
    pairs = []
    for first, shape in enumerate(shapes):
        for second in range(first + 1, len(shapes)):
            matrix = shape.relate(shapes[second])
            # DE-9IM: [0] is interior/interior, [4] is border/border dimension.
            if matrix[0] != "F" or matrix[4] == "1":
                pairs.append((first, second))
    return pairs


def _groups(count: int, pairs: list[tuple[int, int]]) -> list[tuple[int, ...]]:
    """Return connected groups ordered by their earliest member."""
    group_of = list(range(count))
    for first, second in pairs:
        keep, drop = sorted((group_of[first], group_of[second]))
        group_of = [keep if value == drop else value for value in group_of]
    return [
        tuple(index for index in range(count) if group_of[index] == name)
        for name in sorted(set(group_of))
    ]


def _part_from_shape(shape: "Polygon") -> RegionPolygon:
    def ring(coords: Any) -> tuple[Point, ...]:
        # GEOS repeats the first vertex to close each ring.
        return tuple((float(x), float(y)) for x, y in list(coords)[:-1])

    return RegionPolygon(
        ring(shape.exterior.coords),
        tuple(ring(inner.coords) for inner in shape.interiors),
    )
