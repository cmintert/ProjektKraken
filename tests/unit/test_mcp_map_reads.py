"""An assistant reads maps, shapes, dated states and icons without loss."""

import json
import math

import pytest

from src.core.entities import Entity
from src.core.event_binding import EventBinding
from src.core.events import Event
from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map, MapLayerNode
from src.core.map_layer_tree import default_group, feature_node, new_layer_tree
from src.core.marker import MapFeature
from src.core.marker_appearance import MARKER_ICON_ID_ATTRIBUTE
from src.core.mcp_access import MAX_RESULT_BYTES, McpFailure
from src.services.mcp_baselines import baseline
from src.services.mcp_read_service import McpReadService

pytestmark = pytest.mark.ci_fast


def ring(x, y, radius, count):
    return [
        {
            "x": x + radius * math.cos(2 * math.pi * index / count),
            "y": y + radius * math.sin(2 * math.pi * index / count),
        }
        for index in range(count)
    ]


LARGE = {
    "polygons": [
        {"outer": ring(0.25, 0.5, 0.2, 1500), "holes": [ring(0.25, 0.5, 0.1, 700)]},
        {"outer": ring(0.75, 0.5, 0.2, 900), "holes": []},
    ]
}
SQUARE = [
    {"x": 0.1, "y": 0.1},
    {"x": 0.4, "y": 0.1},
    {"x": 0.4, "y": 0.4},
    {"x": 0.1, "y": 0.4},
]


def read(db, tool, scopes=("maps",), service=None, **arguments):
    return (service or McpReadService()).execute(
        db,
        {
            "tool": tool,
            "arguments": arguments,
            "world_id": "w",
            "world_name": "World",
            "generation": "session",
            "scopes": scopes,
        },
        lambda: False,
    )["data"]


def place(db, map_id="m", kind="region", geometry=None, **fields):
    entity = Entity("Realm", "place")
    db.insert_entity(entity)
    feature = MapFeature(
        map_id, entity.id, "entity", 0.2, 0.2, feature_type=kind, **fields
    )
    feature.set_geometry(geometry)
    db.insert_marker(feature)
    return feature


@pytest.fixture
def world(db_service):
    db_service.insert_map(Map("Coast", "assets/maps/private_coast.png", id="m"))
    return db_service


def whole(db, feature_id, **extra):
    """Reassemble a shape exactly as the tool description asks."""
    rings, offset, revision, pages = {}, 0, None, 0
    while offset is not None:
        page = read(
            db,
            "read_map_geometry",
            feature_id=feature_id,
            offset=offset,
            shape_revision=revision,
            **extra,
        )
        assert len(json.dumps(page).encode()) < MAX_RESULT_BYTES
        for part in page["segments"]:
            key = (part["part"], part.get("hole", -1))
            assert len(rings.setdefault(key, [])) == part["start"]
            rings[key] += [{"x": x, "y": y} for x, y in part["points"]]
        offset, revision, pages = page["next_offset"], page["shape_revision"], pages + 1
    return rings, page["format"], pages


def test_large_multipart_region_reads_back_without_loss(world):
    feature = place(world, geometry=LARGE)
    row = read(world, "read_map", map_id="m", section="regions")["rows"][0]
    assert "geometry" not in row
    assert row["geometry_omitted"]["vertices"] == 3100
    assert (row["geometry_omitted"]["parts"], row["geometry_omitted"]["holes"]) == (
        2,
        1,
    )
    rings, form, pages = whole(world, feature.id)
    assert pages > 1 and form == "polygons"
    first, second = LARGE["polygons"]
    assert rings == {
        (0, -1): first["outer"],
        (0, 0): first["holes"][0],
        (1, -1): second["outer"],
    }


@pytest.mark.parametrize(
    ("kind", "geometry"),
    [
        ("path", SQUARE[:2]),
        ("region", SQUARE),
        (
            "region",
            {"outer": SQUARE, "holes": [[*ring(0.25, 0.25, 0.05, 5)]]},
        ),
    ],
)
def test_ordinary_shapes_stay_in_their_row(world, kind, geometry):
    feature = place(world, kind=kind, geometry=geometry)
    row = read(world, "read_map", map_id="m", section=f"{kind}s")["rows"][0]
    assert row["geometry"] == geometry and "geometry_omitted" not in row
    assert [
        point for part in whole(world, feature.id)[0].values() for point in part
    ] == [
        point
        for part in (
            [geometry]
            if isinstance(geometry, list)
            else [geometry["outer"], *geometry["holes"]]
        )
        for point in part
    ]


def test_changed_shape_stops_a_chunked_read_but_other_edits_do_not(world):
    feature = place(world, geometry=LARGE)
    first = read(world, "read_map_geometry", feature_id=feature.id)
    following = dict(
        feature_id=feature.id,
        offset=first["next_offset"],
        shape_revision=first["shape_revision"],
    )
    feature.label = "Renamed"
    world.insert_marker(feature)
    assert read(world, "read_map_geometry", **following)["segments"]
    feature.set_geometry(SQUARE)
    world.insert_marker(feature)
    with pytest.raises(McpFailure) as caught:
        read(world, "read_map_geometry", **following)
    assert caught.value.as_result()["reason_code"] == "SHAPE_CHANGED"


@pytest.mark.parametrize(
    "arguments",
    [
        dict(offset=1),
        dict(offset=-1),
        dict(offset=True),
        dict(offset=99, shape_revision="?"),
    ],
)
def test_chunk_position_must_belong_to_a_known_shape(world, arguments):
    feature = place(world, geometry=SQUARE)
    with pytest.raises(McpFailure):
        read(world, "read_map_geometry", feature_id=feature.id, **arguments)


def test_states_report_identity_seconds_and_event_links(world):
    treaty = Event("Treaty", 100.0)
    world.insert_event(treaty)
    feature = place(world, geometry=SQUARE)
    second = 1 / 86400
    link = EventBinding(treaty.id, "end", 2 * 86400 + 1)
    states = [
        FeatureGeometryState(feature.id, 50 + 7 * second, SQUARE, 0, 0),
        FeatureGeometryState(feature.id, 102 + second, LARGE, 0, 0, event_binding=link),
    ]
    world.feature_geometry_repo.replace_marker_states(feature.id, states)
    data = read(world, "read_map", map_id="m", section="states", feature_id=feature.id)
    early, late = data["rows"]
    assert early["id"] == states[0].id and early["event"] is None
    assert early["effective_date"] == states[0].effective_date
    assert early["effective_date_text"].endswith("00:00:07")
    assert early["geometry"] == SQUARE
    assert late["event"] == {
        "event_id": treaty.id,
        "endpoint": "end",
        "offset_seconds": 172801,
        "event_name": "Treaty",
        "description": "2 days 1 second after the end of Treaty",
    }
    assert (
        whole(world, feature.id, state_id=late["id"])[0][(1, -1)]
        == (LARGE["polygons"][1]["outer"])
    )
    region = read(world, "read_map", map_id="m", section="regions")["rows"][0]
    assert region["state_count"] == 2
    for kind, key, expected in [
        ("map_state", early["id"], early["expected_revision"]),
        ("map_feature_states", feature.id, data["expected_states_revision"]),
        ("map_feature_states", feature.id, region["expected_states_revision"]),
        ("map_feature", feature.id, region["expected_revision"]),
    ]:
        assert baseline(world, "w", kind, key)["expected_revision"] == expected


def test_state_and_feature_must_belong_together(world):
    world.insert_map(Map("Other", "assets/maps/o.png", id="other"))
    feature = place(world, geometry=SQUARE)
    with pytest.raises(McpFailure, match="NOT_FOUND"):
        read(world, "read_map", map_id="other", section="states", feature_id=feature.id)
    with pytest.raises(McpFailure, match="NOT_FOUND"):
        read(world, "read_map_geometry", feature_id=feature.id, state_id="missing")


def test_revisions_cover_only_their_own_resource(world):
    feature = place(world, geometry=SQUARE)
    keys = {
        "map": "m",
        "map_layers": "m",
        "map_feature": feature.id,
        "map_feature_states": feature.id,
    }

    def revisions():
        return {
            kind: baseline(world, "w", kind, key)["expected_revision"]
            for kind, key in keys.items()
        }

    def changed(action):
        before = revisions()
        action()
        after = revisions()
        return {kind for kind in keys if before[kind] != after[kind]}

    def layers():
        item = world.get_map("m")
        item.layers = new_layer_tree()
        world.insert_map(item)

    def fold():
        item = world.get_map("m")
        item.layers.children[0].expanded = False
        world.insert_map(item)

    def label():
        feature.label, feature.modified_at = "Other", feature.modified_at + 1
        world.insert_marker(feature)

    def touch():
        feature.modified_at += 1
        world.insert_marker(feature)

    def state():
        world.feature_geometry_repo.replace_marker_states(
            feature.id, [FeatureGeometryState(feature.id, 5, SQUARE, 0, 0)]
        )

    def image():
        item = world.get_map("m")
        item.image_path = "assets/maps/other.png"
        world.insert_map(item)

    assert changed(layers) == {"map_layers"}
    assert changed(fold) == set()
    assert changed(label) == {"map_feature"}
    assert changed(touch) == set()
    assert changed(state) == {"map_feature_states"}
    assert changed(image) == {"map", "map_feature"}


def test_layers_name_destinations_and_their_features(world):
    feature = place(world, geometry=SQUARE)
    item = world.get_map("m")
    item.layers = new_layer_tree()
    group = default_group(item.layers)
    group.children.append(feature_node(feature, "Realm"))
    group.start_date = 10.0
    world.insert_map(item)
    data = read(world, "read_map", map_id="m", section="layers")
    rows = {row["id"]: row for row in data["rows"]}
    assert rows[group.id]["accepts_features"]
    assert not rows["__basemap__"]["accepts_features"]
    assert not rows[item.layers.id]["accepts_features"]
    assert rows[feature.object_id]["feature_id"] == feature.id
    assert (
        data["expected_layers_revision"]
        == baseline(world, "w", "map_layers", "m")["expected_revision"]
    )
    region = read(world, "read_map", map_id="m", section="regions", lore_day=5)
    assert region["rows"][0]["layer_id"] == group.id
    # The map view keys features by the linked object, so its dates apply.
    assert region["rows"][0]["temporal_validity"]["valid"] is False


def test_features_in_older_trees_keep_their_layer(world):
    feature = place(world, geometry=SQUARE)
    item = world.get_map("m")
    group = MapLayerNode("Old", children=[MapLayerNode("R", "region", id=feature.id)])
    item.layers = MapLayerNode("Root", children=[group])
    world.insert_map(item)
    row = read(world, "read_map", map_id="m", section="regions")["rows"][0]
    assert row["layer_id"] == group.id


def test_icons_are_listed_and_reported_without_files(world):
    listed = read(world, "list_marker_icons", limit=25)
    assert set(listed["rows"][0]) == {"id", "name", "category", "source"}
    chosen = listed["rows"][-1]
    place(
        world, kind="point", attributes={MARKER_ICON_ID_ATTRIBUTE: chosen["id"], "a": 1}
    )
    place(world, kind="point")
    place(world, kind="point", attributes={MARKER_ICON_ID_ATTRIBUTE: "custom.gone"})
    data = read(world, "read_map", map_id="m", section="markers")
    icons = {
        (row["icon"]["id"], row["icon"]["chosen"], row["icon"].get("missing_id"))
        for row in data["rows"]
    }
    assert icons == {
        (chosen["id"], True, None),
        ("map.pin", False, None),
        ("map.pin", False, "custom.gone"),
    }
    text = json.dumps([listed, data])
    assert ".svg" not in text and "assets" not in text and "_v_" not in text
    category = chosen["category"]
    rows = read(world, "list_marker_icons", category=category)["rows"]
    assert rows and {row["category"] for row in rows} == {category}


def test_distances_appear_only_on_calibrated_maps(world):
    world.insert_map(Map("Plan", "p.png", id="flat", attributes={"width_meters": 0.0}))
    world.insert_map(
        Map("City", "c.png", id="city", attributes={"width_meters": 1200.0})
    )
    for map_id, calibrated, width in [
        ("m", False, None),
        ("flat", False, None),
        ("city", True, 1200.0),
    ]:
        row = read(world, "read_map", map_id=map_id, section="metadata")["rows"][0]
        assert row["coordinates"]["calibrated"] is calibrated
        assert row["coordinates"]["width_meters"] == width
        assert ("width_meters" in row["attributes"]) is calibrated
        assert ".png" not in json.dumps(row)
        assert "layers" not in row["attributes"]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("list_marker_icons", {}),
        ("read_map_geometry", {"feature_id": "x"}),
        ("read_map", {"map_id": "m", "section": "states", "feature_id": "x"}),
    ],
)
def test_map_reads_need_the_maps_permission(world, tool, arguments):
    with pytest.raises(McpFailure, match="SCOPE_DISABLED"):
        read(world, tool, scopes=(), **arguments)
