"""Multipart regions agree across drawing, measuring, relating and reading."""

import json

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import QGraphicsPixmapItem

from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map
from src.core.marker import Marker
from src.core.projected_geometry import ProjectedGeometry
from src.core.region_geometry import RegionPolygon, feature_anchor
from src.core.spatial_geometry import SpatialGeometry, relate_geometries
from src.gui.widgets.map.connected_features import ProjectedShape
from src.gui.widgets.map.map_graphics_view import MapGraphicsView
from src.services.map_projection import MapProjector
from src.services.mcp_map_facts import feature_page, read_map_facts
from src.services.raster_image_analysis import sample_raster_region_semantics
from tests.unit.test_map_geometry_projection import geometry_snapshot

pytestmark = pytest.mark.ci_fast


def _ring(x0, y0, x1, y1):
    return [{"x": x, "y": y} for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


# The island is listed first and has more filled area than the thin mainland
# around its lake, so neither list order nor area can stand in for nesting.
ISLAND = {
    "polygons": [
        {"outer": _ring(0.2, 0.2, 0.8, 0.8), "holes": []},
        {
            "outer": _ring(0.1, 0.1, 0.9, 0.9),
            "holes": [_ring(0.15, 0.15, 0.85, 0.85)],
        },
    ]
}
DISJOINT = {
    "polygons": [
        {"outer": _ring(0.1, 0.1, 0.3, 0.3), "holes": []},
        {"outer": _ring(0.6, 0.6, 0.9, 0.9), "holes": []},
    ]
}
INSIDE_ISLAND, IN_LAKE, ON_MAINLAND = (0.5, 0.5), (0.175, 0.5), (0.125, 0.5)
CASES = pytest.mark.parametrize(
    ("geometry", "inside", "outside"),
    [
        (ISLAND, [INSIDE_ISLAND, ON_MAINLAND], [IN_LAKE, (0.95, 0.5)]),
        (DISJOINT, [(0.2, 0.2), (0.75, 0.75)], [(0.45, 0.45), (0.2, 0.75)]),
    ],
    ids=["island", "disjoint"],
)


def _marker(geometry, map_id="map"):
    x, y = feature_anchor(geometry)
    return Marker(
        id="region",
        map_id=map_id,
        object_id="region",
        object_type="entity",
        x=x,
        y=y,
        label="Region",
        feature_type="region",
        geometry=geometry,
    )


def _spatial(geometry):
    region = SpatialGeometry.from_feature("region", 0, 0, geometry)
    assert region is not None
    return region


def _relation(first, second):
    return relate_geometries(first, second).kind


@pytest.fixture
def view(qapp, init_theme_manager):
    view = MapGraphicsView()
    pixmap = QPixmap(1000, 1000)
    pixmap.fill(QColor("white"))
    view.pixmap_item = QGraphicsPixmapItem(pixmap)
    view.graphics_scene.addItem(view.pixmap_item)
    yield view
    view.close()


def _add(view, geometry, width=0.0):
    marker = _marker(geometry)
    view.add_marker(
        "region",
        "entity",
        "Region",
        marker.x,
        marker.y,
        feature_type="region",
        geometry=geometry,
    )
    item = view.feature_items["region"]
    item._map_width_meters = width
    return item


def _render(view):
    image = QImage(1000, 1000, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    bounds = QRectF(0, 0, 1000, 1000)
    view.graphics_scene.render(painter, bounds, bounds)
    painter.end()
    return image


@pytest.mark.parametrize(
    ("geometry", "area", "perimeter", "bounds"),
    [
        (ISLAND, 0.36 + 0.15, 2.4 + 3.2 + 2.8, (0.1, 0.1, 0.9, 0.9)),
        (DISJOINT, 0.04 + 0.09, 0.8 + 1.2, (0.1, 0.1, 0.9, 0.9)),
    ],
    ids=["island", "disjoint"],
)
def test_marker_metrics_cover_all_parts(geometry, area, perimeter, bounds):
    props = _marker(geometry).spatial_properties

    assert props["area"] == pytest.approx(area)
    assert props["perimeter"] == pytest.approx(perimeter)
    assert props["bounding_box"] == bounds
    assert props["part_count"] == 2
    assert "part_count" not in _marker(_ring(0.1, 0.1, 0.3, 0.3)).spatial_properties


@CASES
def test_spatial_relations_respect_every_part(geometry, inside, outside):
    region = _spatial(geometry)

    for point in inside:
        assert _relation(SpatialGeometry("point", (point,)), region) == "inside"
        assert _relation(region, SpatialGeometry("point", (point,))) == "contains"
    for point in outside:
        assert _relation(SpatialGeometry("point", (point,)), region) == "separate"


def test_spatial_relations_with_paths_and_regions():
    region = _spatial(DISJOINT)
    bridge = SpatialGeometry("path", ((0.2, 0.2), (0.75, 0.75)))
    town = _spatial(_ring(0.7, 0.7, 0.8, 0.8))
    neighbor = _spatial(_ring(0.4, 0.1, 0.5, 0.3))

    assert _relation(bridge, region) == "crosses"
    assert _relation(town, region) == "inside"
    assert _relation(region, region) == "overlaps"
    # The nearest part decides the distance, in the caller's units.
    relation = relate_geometries(neighbor, region)
    assert (relation.kind, relation.distance) == ("separate", pytest.approx(0.1))
    assert SpatialGeometry.from_feature("path", 0, 0, DISJOINT) is None
    overlapping = {"polygons": [DISJOINT["polygons"][0]] * 2}
    assert SpatialGeometry.from_feature("region", 0, 0, overlapping) is None


@CASES
def test_raster_sampling_counts_exactly_the_filled_parts(
    tmp_path, geometry, inside, outside
):
    """Colour every cell by containment, so any wrong cell changes the result."""
    size = 201
    values = np.full((size, size), 2, dtype=np.uint8)
    for part in sorted(geometry["polygons"], key=lambda part: part["outer"][0]["x"]):
        for value, rings in ((1, [part["outer"]]), (2, part["holes"])):
            for ring in rings:
                low, high = (round(ring[i]["x"] * (size - 1)) for i in (0, 2))
                top, bottom = (round(ring[i]["y"] * (size - 1)) for i in (0, 2))
                values[top : bottom + 1, low : high + 1] = value
    raster = tmp_path / "terrain.png"
    Image.fromarray(values).save(raster)
    mapping = {
        "mode": "exact",
        "mappings": [
            {"id": "land", "label": "Land", "value": 1},
            {"id": "sea", "label": "Sea", "value": 2},
        ],
    }
    region = _spatial(geometry)

    assert (
        sample_raster_region_semantics(
            str(raster),
            region.points,
            mapping,
            holes=region.holes,
            other_parts=region.other_parts,
        )
        == "Land 100%"
    )
    # Every part is sampled: another value on any one of them shows up.
    mapping["mappings"].append({"id": "marsh", "label": "Marsh", "value": 3})
    for point in inside:
        x, y = (round(value * (size - 1)) for value in point)
        marked = values.copy()
        marked[y - 4 : y + 5, x - 4 : x + 5] = 3
        Image.fromarray(marked).save(raster)
        summary = sample_raster_region_semantics(
            str(raster),
            region.points,
            mapping,
            holes=region.holes,
            other_parts=region.other_parts,
        )
        assert summary is not None and "Marsh" in summary and "Sea" not in summary


@CASES
def test_view_paints_and_hits_only_filled_parts(view, geometry, inside, outside):
    empty = _render(view)
    item = _add(view, geometry)
    image = _render(view)

    for x, y in inside:
        point = QPointF(x * 1000, y * 1000)
        assert item in view.graphics_scene.items(point)
        assert image.pixelColor(point.toPoint()) != empty.pixelColor(point.toPoint())
    for x, y in outside:
        point = QPointF(x * 1000, y * 1000)
        assert item not in view.graphics_scene.items(point)
        assert image.pixelColor(point.toPoint()) == empty.pixelColor(point.toPoint())


@CASES
def test_view_places_one_label_inside_the_region(view, geometry, inside, outside):
    item = _add(view, geometry)
    anchor = item.label_anchor_scene_pos()

    assert item.shape().contains(anchor)
    assert item.shape().boundingRect() == QRectF(100, 100, 800, 800)


def test_tooltip_measures_all_parts_and_names_their_number(view):
    item = _add(view, DISJOINT, width=1000)
    item._apply_hover_tooltip()
    assert "Parts: 2" in item.toolTip()
    assert "Area: 130000.0 m²" in item.toolTip()
    assert "Perimeter: 2.00 km" in item.toolTip()

    item.set_geometry(_ring(0.1, 0.1, 0.3, 0.3), 0.2, 0.2)
    item._apply_hover_tooltip()
    assert "Parts" not in item.toolTip()


def test_snapping_reaches_every_part(view):
    _add(view, DISJOINT)
    for corner in (QPointF(100, 100), QPointF(900, 900)):
        snap = view._snapping_manager.snap_point(corner, QTransform(), set())
        assert snap.snapped and snap.pos == corner


@pytest.mark.parametrize("dated", [False, True])
def test_projection_keeps_all_parts_and_holes(qapp, dated):
    data = geometry_snapshot()
    # The child map covers the full parent, so nothing is clipped here.
    data.maps[2].attributes["registration"] = data.maps[1].attributes["registration"]
    marker = data.markers[0]
    if dated:
        data.states[marker.id] = [
            FeatureGeometryState(marker.id, 0, ISLAND, *feature_anchor(ISLAND))
        ]
    else:
        marker.geometry = ISLAND
    frame = MapProjector(data).frame("new", 0)
    assert not frame["issues"]
    row = json.loads(json.dumps(frame["geometries"][0]))
    model = ProjectedGeometry.from_dict(row)

    assert sorted(len(polygon.holes) for polygon in model.polygons) == [0, 1]
    assert sum(polygon.area for polygon in model.polygons) == pytest.approx(0.51)
    shape = ProjectedShape(row, 1000, 1000, lambda: None).shape()
    assert shape.contains(QPointF(500, 500)) and shape.contains(QPointF(125, 500))
    assert not shape.contains(QPointF(175, 500))


def test_mcp_reads_return_saved_and_dated_geometry_losslessly(db_service):
    map_obj = Map(name="Map", image_path="map.png")
    db_service.insert_map(map_obj)
    db_service.insert_marker(_marker(ISLAND, map_obj.id))
    db_service.feature_geometry_repo.replace_marker_states(
        "region",
        [FeatureGeometryState("region", 10.0, DISJOINT, *feature_anchor(DISJOINT))],
    )
    args = {"map_id": map_obj.id, "section": "regions", "lore_day": 12.0}

    (facts,) = read_map_facts(db_service, args, lambda: False)
    page, _ = feature_page(db_service, args, lambda: False, 0, 25)

    for row in (facts, page["rows"][0]):
        assert json.dumps(row["geometry"]) == json.dumps(ISLAND)
        resolved = row["resolved_geometry"]["geometry"]
        assert json.dumps(resolved) == json.dumps(DISJOINT)


def test_single_part_values_are_unchanged():
    holed = ISLAND["polygons"][1]
    polygon = RegionPolygon.from_geometry(holed)
    marker = _marker(holed)

    assert marker.compute_area() == polygon.area
    assert marker.compute_perimeter() == polygon.perimeter(1, 1)
    assert _spatial(holed) == SpatialGeometry("region", polygon.outer, polygon.holes)
