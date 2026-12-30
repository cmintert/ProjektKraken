"""Subtract one region's filled area from another without changing either."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from src.core.region_geometry import Geometry, RegionPolygon
from src.core.region_multipart import RegionGeometry

if TYPE_CHECKING:
    from shapely.geometry import MultiPolygon, Polygon


@dataclass(frozen=True)
class CutResult:
    """All surviving parts and a reason when the draft cannot use them."""

    polygons: tuple[RegionPolygon, ...]
    status: Literal["ready", "unchanged", "empty", "split", "invalid"]
    explanation: str = ""

    @property
    def usable(self) -> bool:
        """Whether the result can replace a draft; a split keeps every part."""
        return self.status in ("ready", "split")

    def to_geometry(self) -> Geometry:
        """Encode every surviving part as one region."""
        return RegionGeometry(self.polygons).to_geometry()


def cut_region(
    target: RegionPolygon | RegionGeometry, cutter: RegionPolygon | RegionGeometry
) -> CutResult:
    """Subtract the cutter's filled area without changing either operand.

    Parts the cutter misses keep their coordinates and order. ``split`` means
    that several parts remain, whether or not this cut separated them.
    """
    from shapely.errors import GEOSException

    parts = target.parts if isinstance(target, RegionGeometry) else (target,)
    try:
        target.validated()
        mask = cutter.validated()
        remaining = [_cut_part(part, mask) for part in parts]
        polygons = tuple(piece for pieces in remaining for piece in pieces)
        if polygons == parts:
            return CutResult(parts, "unchanged", "No area removed.")
        if not polygons:
            return CutResult((), "empty", "The cut removes the entire region.")
        try:
            RegionGeometry(polygons).validated()
        except ValueError as exc:
            return CutResult(polygons, "invalid", str(exc))
        if len(polygons) > 1:
            return CutResult(
                polygons,
                "split",
                f"The region will have {len(polygons)} separate parts.",
            )
        return CutResult(polygons, "ready")
    except (ValueError, GEOSException) as exc:
        return CutResult((), "invalid", str(exc))


def _cut_part(
    part: RegionPolygon, mask: "Polygon | MultiPolygon"
) -> tuple[RegionPolygon, ...]:
    """Return the surviving pieces, or the authored part when none is removed."""
    from shapely.geometry import Polygon

    original = part.validated()
    result = original.difference(mask)
    if result.equals(original):
        return (part,)
    # Overlays may add stray lines or points, which are not filled area.
    pieces = getattr(result, "geoms", (result,))
    return tuple(
        RegionPolygon.from_shape(piece)
        for piece in pieces
        if isinstance(piece, Polygon) and not piece.is_empty
    )
