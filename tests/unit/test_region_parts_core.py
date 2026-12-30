"""Cuts and part edits on regions with several parts."""

import pytest

from src.core.region_cut import cut_region
from src.core.region_draft import (
    add_part,
    part_holes,
    region_piece,
    remove_hole,
    remove_part,
    resolve_region_draft,
)
from src.core.region_geometry import RegionPolygon
from src.core.region_multipart import RegionGeometry, RegionPartError

pytestmark = pytest.mark.ci_fast


def _box(x0, y0, x1, y1, *holes):
    outer = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    return RegionPolygon(outer, tuple(hole.outer for hole in holes))


WEST = _box(0.1, 0.1, 0.3, 0.9)
EAST = _box(0.7, 0.1, 0.9, 0.9)
LAKE = _box(0.2, 0.2, 0.8, 0.8)
SHORE = _box(0.1, 0.1, 0.9, 0.9, LAKE)
ISLAND = _box(0.4, 0.4, 0.6, 0.6)


def _region(*parts):
    return RegionGeometry(parts)


def test_cut_keeps_untouched_parts_exactly_and_in_order():
    result = cut_region(_region(ISLAND, WEST, EAST), _box(0.05, 0.4, 0.35, 0.6))

    assert result.status == "split" and result.usable
    assert result.explanation == "The region will have 4 separate parts."
    assert result.polygons[0] is ISLAND
    assert result.polygons[-1] is EAST
    assert sum(part.area for part in result.polygons[1:3]) == pytest.approx(0.12)
    assert RegionGeometry.from_geometry(result.to_geometry()).parts == result.polygons


def test_cut_can_leave_one_part_in_the_one_part_format():
    result = cut_region(_region(WEST, EAST), _box(0.6, 0, 1, 1))
    assert (result.status, result.polygons) == ("ready", (WEST,))
    assert isinstance(result.to_geometry(), list)


def test_cut_with_a_multipart_cutter_removes_every_part_of_it():
    result = cut_region(_box(0, 0, 1, 1), _region(SHORE, ISLAND))
    assert result.status == "split"
    assert sum(part.area for part in result.polygons) == pytest.approx(
        1 - SHORE.area - ISLAND.area
    )


@pytest.mark.parametrize(
    ("cutter", "status"),
    [(_box(0.4, 0.1, 0.6, 0.9), "unchanged"), (_box(0, 0, 1, 1), "empty")],
)
def test_cut_that_removes_nothing_or_everything_is_not_usable(cutter, status):
    result = cut_region(_region(WEST, EAST), cutter)
    assert result.status == status and not result.usable


def test_cut_names_the_part_it_makes_invalid():
    # The new hole would touch the border of the second part at one point.
    cutter = RegionPolygon(((0.7, 0.5), (0.8, 0.4), (0.85, 0.5), (0.8, 0.6)))
    result = cut_region(_region(WEST, EAST), cutter)
    assert result.status == "invalid" and not result.usable
    assert result.explanation.startswith("Part 2")


def test_adding_and_removing_parts_keeps_the_others_exactly():
    two = add_part(WEST.to_geometry(), EAST.to_geometry())
    assert two == _region(WEST, EAST).to_geometry()
    assert remove_part(two, 1) == WEST.to_geometry()
    assert remove_part(two, 0) == EAST.to_geometry()
    with pytest.raises(ValueError, match="at least one part"):
        remove_part(WEST.to_geometry(), 0)


def test_a_self_crossing_part_is_refused():
    outline = RegionPolygon(((0.4, 0.4), (0.6, 0.6), (0.6, 0.4), (0.4, 0.6)))
    with pytest.raises(ValueError, match="outline is invalid"):
        add_part(WEST.to_geometry(), outline.to_geometry())


def test_a_part_whose_merge_is_impossible_is_refused():
    # Together they enclose a hole that touches the outer border.
    left = ((0.1, 0.1), (0.5, 0.1), (0.5, 0.2), (0.2, 0.2))
    left += ((0.2, 0.5), (0.5, 0.5), (0.5, 0.6), (0.1, 0.6))
    right = ((0.4, 0.1), (0.7, 0.1), (0.7, 0.7), (0.5, 0.6))
    right += ((0.6, 0.5), (0.6, 0.2), (0.4, 0.2))
    first, second = RegionPolygon(left), RegionPolygon(right)
    assert first.validated() and second.validated()
    with pytest.raises(RegionPartError, match="Parts 1 and 2"):
        add_part(first.to_geometry(), second.to_geometry())


def test_draft_without_shared_ground_is_returned_untouched():
    for region in (_region(WEST), _region(SHORE), _region(SHORE, ISLAND)):
        geometry = region.to_geometry()
        draft = resolve_region_draft(geometry)
        assert draft.geometry is geometry and draft.merge_notice == ""


def test_draft_discloses_which_parts_merge():
    overlap = _box(0.2, 0.3, 0.5, 0.6)
    geometry = _region(WEST, EAST, overlap).to_geometry()
    draft = resolve_region_draft(geometry)
    assert draft.merge_notice == (
        "Parts 1 and 3 overlap or share a border and will merge, leaving 2 parts."
    )
    merged = RegionGeometry.from_geometry(draft.geometry)
    assert merged.parts[1] == EAST
    # The working copy keeps the creator's parts until it is saved.
    assert part_holes(geometry) == (0, 0, 0)


def test_filling_a_hole_merges_the_island_inside_it():
    geometry = remove_hole(_region(SHORE, ISLAND).to_geometry(), 0, 0)
    draft = resolve_region_draft(geometry)
    assert draft.merge_notice == (
        "Parts 1 and 2 overlap or share a border and will merge, leaving 1 part."
    )
    assert RegionPolygon.from_geometry(draft.geometry).area == pytest.approx(0.64)


def test_invalid_part_is_named_while_dragging():
    bowtie = RegionPolygon(((0.4, 0.4), (0.6, 0.6), (0.6, 0.4), (0.4, 0.6)))
    with pytest.raises(RegionPartError, match="Part 2"):
        resolve_region_draft(_region(WEST, bowtie).to_geometry())


def test_pieces_describe_a_part_or_the_area_of_a_hole():
    geometry = _region(ISLAND, SHORE).to_geometry()
    assert part_holes(geometry) == (0, 1)
    assert region_piece(geometry, 1) == SHORE.to_geometry()
    assert region_piece(geometry, 1, 0) == LAKE.to_geometry()
