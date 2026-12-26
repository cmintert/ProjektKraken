"""Multipart region model: encoding, validation, measurement and merging."""

import json

import pytest

from src.core.region_geometry import RegionPolygon, feature_anchor
from src.core.region_multipart import (
    RegionGeometry,
    RegionPartError,
    merge_parts,
)

pytestmark = pytest.mark.ci_fast


def _rectangle(x0, y0, x1, y1, holes=()):
    return RegionPolygon(((x0, y0), (x1, y0), (x1, y1), (x0, y1)), tuple(holes))


def _ring(x0, y0, x1, y1):
    return _rectangle(x0, y0, x1, y1).outer


def _points(ring):
    return [{"x": x, "y": y} for x, y in ring]


@pytest.mark.parametrize(
    "stored",
    [
        _points(_ring(0.1, 0.1, 0.4, 0.4)),
        {
            "outer": _points(_ring(0.1, 0.1, 0.9, 0.9)),
            "holes": [_points(_ring(0.3, 0.3, 0.7, 0.7))],
        },
    ],
    ids=["ring", "holed"],
)
def test_single_part_round_trips_byte_identically(stored):
    encoded = RegionGeometry.from_geometry(stored).to_geometry()

    assert json.dumps(encoded) == json.dumps(stored)


def test_two_parts_round_trip_in_authored_order():
    lake = _ring(0.2, 0.2, 0.3, 0.3)
    stored = {
        "polygons": [
            {"outer": _points(_ring(0.6, 0.6, 0.9, 0.9)), "holes": []},
            {
                "outer": _points(_ring(0.1, 0.1, 0.4, 0.4)),
                "holes": [_points(lake)],
            },
        ]
    }

    encoded = RegionGeometry.from_geometry(stored).to_geometry()

    assert json.dumps(encoded) == json.dumps(stored)


def test_one_part_multipart_payload_encodes_in_the_old_form():
    outer = _points(_ring(0.1, 0.1, 0.4, 0.4))
    geometry = RegionGeometry.from_geometry(
        {"polygons": [{"outer": outer, "holes": []}]}
    )

    assert geometry.to_geometry() == outer


@pytest.mark.parametrize(
    "stored",
    [
        {"polygons": []},
        {"polygons": [{"outer": []}]},
        {"polygons": [], "outer": []},
        {"outer": []},
        {"polygons": "no"},
    ],
)
def test_malformed_payloads_are_rejected(stored):
    with pytest.raises(ValueError):
        RegionGeometry.from_geometry(stored)


def test_measurements_cover_every_part_and_exclude_holes():
    geometry = RegionGeometry(
        (
            _rectangle(0.1, 0.1, 0.3, 0.3),
            _rectangle(0.5, 0.5, 0.9, 0.9, [_ring(0.6, 0.6, 0.8, 0.8)]),
        )
    )

    assert geometry.area == pytest.approx(0.04 + 0.16 - 0.04)
    assert geometry.perimeter(100, 100) == pytest.approx(80 + 160 + 80)
    assert geometry.bounds == (0.1, 0.1, 0.9, 0.9)


def test_single_part_anchor_is_unchanged():
    holed = _rectangle(0.1, 0.1, 0.9, 0.9, [_ring(0.3, 0.3, 0.7, 0.7)])

    assert RegionGeometry((holed,)).anchor() == feature_anchor(holed.to_geometry())


def test_multipart_anchor_is_inside_the_largest_part():
    mainland = _rectangle(0.1, 0.1, 0.9, 0.9, [_ring(0.3, 0.3, 0.7, 0.7)])
    island = _rectangle(0.45, 0.45, 0.55, 0.55)
    geometry = RegionGeometry((island, mainland))
    from shapely.geometry import Point

    assert mainland.validated().contains(Point(*geometry.anchor()))


def test_multipart_anchor_tie_uses_the_first_part():
    first = _rectangle(0.1, 0.1, 0.3, 0.3)
    second = _rectangle(0.6, 0.6, 0.8, 0.8)
    x, y = RegionGeometry((second, first)).anchor()

    assert 0.6 < x < 0.8 and 0.6 < y < 0.8


@pytest.mark.parametrize(
    "second",
    [
        _rectangle(0.6, 0.6, 0.8, 0.8),
        _rectangle(0.4, 0.4, 0.6, 0.6),
    ],
    ids=["disjoint", "corner-touching"],
)
def test_separate_parts_are_not_merged(second):
    parts = RegionGeometry((_rectangle(0.1, 0.1, 0.4, 0.4), second))

    result = merge_parts(parts)

    assert result.geometry == parts
    assert result.merged == ()
    parts.validated()


def test_island_in_a_hole_stays_separate():
    parts = RegionGeometry(
        (
            _rectangle(0.1, 0.1, 0.9, 0.9, [_ring(0.3, 0.3, 0.7, 0.7)]),
            _rectangle(0.4, 0.4, 0.6, 0.6),
        )
    )

    assert merge_parts(parts).geometry == parts
    assert parts.validated().geom_type == "MultiPolygon"


@pytest.mark.parametrize(
    ("second", "area"),
    [
        (_rectangle(0.3, 0.1, 0.6, 0.4), 0.15),
        (_rectangle(0.4, 0.1, 0.6, 0.4), 0.15),
        (_rectangle(0.2, 0.2, 0.3, 0.3), 0.09),
    ],
    ids=["shared-area", "shared-border", "contained"],
)
def test_parts_sharing_area_or_border_merge(second, area):
    parts = RegionGeometry((_rectangle(0.1, 0.1, 0.4, 0.4), second))

    with pytest.raises(RegionPartError, match="Parts 1 and 2"):
        parts.validated()
    result = merge_parts(parts)

    assert result.merged == ((0, 1),)
    assert len(result.geometry.parts) == 1
    assert result.geometry.area == pytest.approx(area)
    result.geometry.validated()


def test_merge_keeps_order_and_leaves_other_parts_untouched():
    untouched = _rectangle(0.7, 0.7, 0.9, 0.9)
    parts = RegionGeometry(
        (
            untouched,
            _rectangle(0.1, 0.1, 0.3, 0.3),
            _rectangle(0.45, 0.1, 0.6, 0.3),
            _rectangle(0.25, 0.15, 0.5, 0.25),
        )
    )

    result = merge_parts(parts)

    assert result.merged == ((1, 2, 3),)
    assert result.geometry.parts[0] is untouched
    assert len(result.geometry.parts) == 2


def test_merged_outline_does_not_depend_on_input_order():
    a = _rectangle(0.1, 0.1, 0.4, 0.4)
    b = _rectangle(0.3, 0.3, 0.6, 0.6)

    forward = merge_parts(RegionGeometry((a, b))).geometry
    backward = merge_parts(RegionGeometry((b, a))).geometry

    assert forward == backward


def test_invalid_part_is_identified():
    bow_tie = RegionPolygon(((0.5, 0.5), (0.9, 0.9), (0.9, 0.5), (0.5, 0.9)))
    parts = RegionGeometry((_rectangle(0.1, 0.1, 0.3, 0.3), bow_tie))

    for check in (parts.validated, lambda: merge_parts(parts)):
        with pytest.raises(RegionPartError, match="Part 2") as raised:
            check()
        assert raised.value.parts == (1,)


def test_merge_creating_a_touching_hole_is_rejected():
    left = RegionPolygon(
        (
            (0.1, 0.1),
            (0.5, 0.1),
            (0.5, 0.2),
            (0.2, 0.2),
            (0.2, 0.5),
            (0.5, 0.5),
            (0.5, 0.6),
            (0.1, 0.6),
        )
    )
    right = RegionPolygon(
        (
            (0.4, 0.1),
            (0.7, 0.1),
            (0.7, 0.7),
            (0.5, 0.6),
            (0.6, 0.5),
            (0.6, 0.2),
            (0.4, 0.2),
        )
    )
    left.validated()
    right.validated()

    with pytest.raises(RegionPartError, match="Parts 1 and 2") as raised:
        merge_parts(RegionGeometry((left, right)))

    assert raised.value.parts == (0, 1)
