"""Edits to the parts and holes of an unsaved region.

A draft may hold parts that overlap while a creator drags them.
``resolve_region_draft`` states what saving will do to such a draft.
"""

from dataclasses import dataclass, replace

from src.core.region_geometry import Geometry, RegionPolygon
from src.core.region_multipart import RegionGeometry, merge_parts


@dataclass(frozen=True)
class RegionDraft:
    """The geometry that saving stores, and the merge to disclose before it."""

    geometry: Geometry
    merge_notice: str = ""


def resolve_region_draft(geometry: Geometry) -> RegionDraft:
    """Combine parts that share ground; leave every other draft untouched.

    Raises:
        ValueError: If a part is invalid or the parts cannot be merged.
    """
    if isinstance(geometry, list) or "polygons" not in geometry:
        return RegionDraft(geometry)
    result = merge_parts(RegionGeometry.from_geometry(geometry))
    if not result.merged:
        return RegionDraft(geometry)
    groups = "; ".join(
        f"Parts {_join([str(index + 1) for index in group])}" for group in result.merged
    )
    count = len(result.geometry.parts)
    return RegionDraft(
        result.geometry.to_geometry(),
        f"{groups} overlap or share a border and will merge, "
        f"leaving {count} part{'s' if count > 1 else ''}.",
    )


def part_holes(geometry: Geometry) -> tuple[int, ...]:
    """Count the holes of each part, in part order."""
    return tuple(
        len(part.holes) for part in RegionGeometry.from_geometry(geometry).parts
    )


def region_piece(geometry: Geometry, part: int, hole: int | None = None) -> Geometry:
    """Return one part, or the area of one hole, as a region of its own."""
    polygon = RegionGeometry.from_geometry(geometry).parts[part]
    if hole is not None:
        polygon = RegionPolygon(polygon.holes[hole])
    return polygon.to_geometry()


def add_part(geometry: Geometry, outline: Geometry) -> Geometry:
    """Append a drawn outline as the last part.

    Raises:
        ValueError: If the outline is invalid or cannot join the region.
    """
    drawn = RegionPolygon.from_geometry(outline)
    drawn.validated()
    parts = RegionGeometry.from_geometry(geometry).parts
    result = RegionGeometry((*parts, drawn)).to_geometry()
    resolve_region_draft(result)
    return result


def remove_part(geometry: Geometry, part: int) -> Geometry:
    """Drop one part, keeping the others in order.

    Raises:
        ValueError: If it is the only part.
    """
    parts = RegionGeometry.from_geometry(geometry).parts
    if len(parts) == 1:
        raise ValueError("A region needs at least one part.")
    return RegionGeometry((*parts[:part], *parts[part + 1 :])).to_geometry()


def remove_hole(geometry: Geometry, part: int, hole: int) -> Geometry:
    """Fill one hole. An island inside it then shares ground with its part."""
    parts = list(RegionGeometry.from_geometry(geometry).parts)
    holes = parts[part].holes
    parts[part] = replace(parts[part], holes=(*holes[:hole], *holes[hole + 1 :]))
    return RegionGeometry(tuple(parts)).to_geometry()


def _join(names: list[str]) -> str:
    return f"{', '.join(names[:-1])} and {names[-1]}"
