"""Multipart regions through decoding, commands and dated-state persistence."""

import copy
import json

import pytest

from src.commands.feature_geometry_commands import (
    ReplaceFeatureGeometryStatesCommand,
    UpdateFeatureBaseGeometryCommand,
)
from src.commands.marker_commands import (
    CreateMarkerCommand,
    DeleteMarkerCommand,
    UpdateMarkerCommand,
)
from src.core.feature_geometry_state import (
    FeatureGeometryState,
    calculate_feature_anchor,
    validate_feature_geometry,
)
from src.core.map import Map
from src.core.marker import Marker
from src.core.region_geometry import (
    RegionPolygon,
    copy_geometry,
    feature_anchor,
    geometry_rings,
)

pytestmark = pytest.mark.ci_fast


def _ring(x0, y0, x1, y1):
    return [{"x": x, "y": y} for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


RING = _ring(0.1, 0.1, 0.4, 0.4)
HOLED = {"outer": _ring(0.1, 0.1, 0.9, 0.9), "holes": [_ring(0.3, 0.3, 0.7, 0.7)]}
# The island sits in the lake and comes first, so order loss is visible.
MULTIPART = {
    "polygons": [
        {"outer": _ring(0.45, 0.45, 0.55, 0.55), "holes": []},
        copy.deepcopy(HOLED),
    ]
}
OVERLAPPING = {
    "polygons": [
        {"outer": _ring(0.1, 0.1, 0.4, 0.4), "holes": []},
        {"outer": _ring(0.3, 0.3, 0.6, 0.6), "holes": []},
    ]
}
BOWTIE = [
    {"x": 0.1, "y": 0.1},
    {"x": 0.4, "y": 0.4},
    {"x": 0.4, "y": 0.1},
    {"x": 0.1, "y": 0.4},
]
ALL_SHAPES = pytest.mark.parametrize(
    "geometry", [RING, HOLED, MULTIPART], ids=["ring", "holed", "multipart"]
)


def _marker(map_id="map", geometry=None, **fields):
    return Marker(
        **{
            "id": "marker",
            "map_id": map_id,
            "object_id": "object",
            "object_type": "entity",
            "x": 0.25,
            "y": 0.25,
            "feature_type": "region",
            "geometry": copy.deepcopy(RING if geometry is None else geometry),
            **fields,
        }
    )


@pytest.fixture
def map_id(db_service):
    map_obj = Map(name="Map", image_path="map.png")
    db_service.insert_map(map_obj)
    return map_obj.id


def _state(geometry, date=1.0, state_id="state"):
    return FeatureGeometryState(
        id=state_id,
        marker_id="marker",
        effective_date=date,
        geometry=copy.deepcopy(geometry),
        anchor_x=0.25,
        anchor_y=0.25,
    )


def _store_state_unchecked(db_service, state):
    """Reproduce a row an older build could write without topology checks."""
    db_service.feature_geometry_repo.restore_snapshot(state.to_dict())


def _reload(command):
    """Send a command through the JSON that history stores."""
    restored = type(command).from_dict(json.loads(json.dumps(command.to_dict())))
    restored.restore_base_state(command.base_state_dict())
    return restored


@ALL_SHAPES
def test_decoders_keep_shape_and_order(geometry):
    stored = json.dumps(geometry)

    marker = Marker.from_dict({**_marker().to_dict(), "geometry": stored})
    state = FeatureGeometryState.from_dict(_state(geometry).to_dict())
    copied = copy_geometry(geometry)

    assert json.dumps(marker.geometry) == stored
    assert json.dumps(state.geometry) == stored
    assert json.dumps(copied) == stored
    assert geometry_rings(copied)[0] is not geometry_rings(geometry)[0]


def test_single_polygon_reader_refuses_to_turn_parts_into_holes():
    with pytest.raises(ValueError, match="several parts"):
        RegionPolygon.from_geometry(MULTIPART)


def test_multipart_anchor_lies_in_the_largest_part():
    from shapely.geometry import Point

    mainland = RegionPolygon.from_geometry(HOLED).validated()

    assert mainland.contains(Point(*feature_anchor(MULTIPART)))
    assert calculate_feature_anchor(MULTIPART) == feature_anchor(MULTIPART)


@ALL_SHAPES
def test_valid_regions_are_accepted(geometry):
    validate_feature_geometry("region", geometry)


@pytest.mark.parametrize(
    ("feature_type", "geometry", "message"),
    [
        ("region", OVERLAPPING, "Parts 1 and 2"),
        ("region", BOWTIE, "outline is invalid"),
        ("path", MULTIPART, "Only regions"),
        ("region", {"polygons": [MULTIPART["polygons"][0]]}, "one-part"),
        ("region", {"polygons": [{"outer": RING}, {"outer": RING}]}, "hole list"),
        ("region", [{"x": 0.1, "y": 0.1, "z": 1}, *RING[1:]], "only x and y"),
        ("region", [{"x": "0.1", "y": 0.1}, *RING[1:]], "numbers"),
        ("region", [{"x": float("nan"), "y": 0.1}, *RING[1:]], "finite"),
    ],
)
def test_invalid_geometry_is_rejected(feature_type, geometry, message):
    with pytest.raises(ValueError, match=message):
        validate_feature_geometry(feature_type, geometry)


@ALL_SHAPES
def test_create_update_and_delete_survive_history(db_service, map_id, geometry):
    create = CreateMarkerCommand(_marker(map_id, geometry).to_dict())
    assert create.execute(db_service).success
    create = _reload(create)
    create.undo(db_service)
    assert db_service.get_marker("marker") is None
    assert create.execute(db_service).success
    assert json.dumps(db_service.get_marker("marker").geometry) == json.dumps(geometry)

    delete = DeleteMarkerCommand("marker")
    assert delete.execute(db_service).success
    _reload(delete).undo(db_service)
    restored = db_service.get_marker("marker")
    assert restored.id == "marker"
    assert json.dumps(restored.geometry) == json.dumps(geometry)


@ALL_SHAPES
def test_base_and_dated_edits_undo_and_redo(db_service, map_id, geometry):
    original = _marker(map_id, _ring(0.5, 0.5, 0.6, 0.6))
    db_service.insert_marker(original)
    x, y = feature_anchor(geometry)
    before = {"geometry": original.geometry, "x": original.x, "y": original.y}
    base = UpdateFeatureBaseGeometryCommand(
        "marker", before, {"geometry": copy.deepcopy(geometry), "x": x, "y": y}
    )
    dated = ReplaceFeatureGeometryStatesCommand(
        map_id, "marker", [], [_state(geometry)]
    )

    def stored():
        states = db_service.feature_geometry_repo.get_states("marker")
        return (
            json.dumps(db_service.get_marker("marker").geometry),
            [json.dumps(state.geometry) for state in states],
        )

    assert base.execute(db_service).success and dated.execute(db_service).success
    saved = stored()
    assert saved == (json.dumps(geometry), [json.dumps(geometry)])
    base, dated = _reload(base), _reload(dated)
    assert dated.undo(db_service).success and base.undo(db_service).success
    assert stored() == (json.dumps(original.geometry), [])
    base, dated = _reload(base), _reload(dated)
    assert base.execute(db_service).success and dated.execute(db_service).success
    assert stored() == saved


@pytest.mark.parametrize("invalid", [OVERLAPPING, BOWTIE], ids=["overlap", "bowtie"])
def test_invalid_writes_leave_nothing_written(db_service, map_id, invalid):
    assert (
        not CreateMarkerCommand(_marker(map_id, invalid).to_dict())
        .execute(db_service)
        .success
    )
    assert db_service.get_marker("marker") is None

    db_service.insert_marker(_marker(map_id))
    saved = db_service.get_marker("marker").to_dict()
    before = {key: saved[key] for key in ("geometry", "x", "y")}
    for command in (
        UpdateMarkerCommand("marker", {"geometry": invalid, "label": "New"}),
        UpdateFeatureBaseGeometryCommand(
            "marker", before, {**before, "geometry": invalid}
        ),
        ReplaceFeatureGeometryStatesCommand(
            map_id, "marker", [], [_state(RING, 1.0, "a"), _state(invalid, 2.0, "b")]
        ),
    ):
        assert not command.execute(db_service).success
        assert db_service.get_marker("marker").to_dict() == saved
        assert db_service.feature_geometry_repo.get_states("marker") == []


def test_changing_a_multipart_region_to_a_path_is_rejected(db_service, map_id):
    db_service.insert_marker(_marker(map_id, MULTIPART))

    result = UpdateMarkerCommand("marker", {"feature_type": "path"}).execute(db_service)

    assert not result.success
    assert db_service.get_marker("marker").feature_type == "region"


def test_legacy_outline_does_not_block_other_edits(db_service, map_id):
    db_service.insert_marker(_marker(map_id, BOWTIE))
    legacy = _state(BOWTIE, 1.0, "legacy")
    _store_state_unchecked(db_service, legacy)
    repo = db_service.feature_geometry_repo

    assert UpdateMarkerCommand("marker", {"label": "New"}).execute(db_service).success
    before = repo.snapshot_by_marker("marker")
    moved = {**before[0], "effective_date": 3.0}
    command = ReplaceFeatureGeometryStatesCommand(
        map_id, "marker", before, [moved, _state(RING, 2.0, "new")]
    )
    assert command.execute(db_service).success
    states = {state.id: state for state in repo.get_states("marker")}
    assert states["legacy"].geometry == BOWTIE
    assert (states["legacy"].anchor_x, states["legacy"].anchor_y) == (0.25, 0.25)

    # Copying the invalid outline into another state is a new write.
    current = repo.snapshot_by_marker("marker")
    copied = ReplaceFeatureGeometryStatesCommand(
        map_id, "marker", current, [*current, _state(BOWTIE, 9.0, "copy")]
    )
    assert not copied.execute(db_service).success
    assert repo.snapshot_by_marker("marker") == current


def test_repairing_a_legacy_outline_can_be_undone_and_redone(db_service, map_id):
    db_service.insert_marker(_marker(map_id, BOWTIE))
    _store_state_unchecked(db_service, _state(BOWTIE, 1.0, "legacy"))
    repo = db_service.feature_geometry_repo
    before = repo.snapshot_by_marker("marker")
    legacy = db_service.get_marker("marker")
    old_base = {"geometry": legacy.geometry, "x": legacy.x, "y": legacy.y}
    commands = [
        ReplaceFeatureGeometryStatesCommand(
            map_id, "marker", before, [_state(RING, 1.0, "legacy")]
        ),
        UpdateFeatureBaseGeometryCommand(
            "marker", old_base, {**old_base, "geometry": copy.deepcopy(RING)}
        ),
    ]
    for command in commands:
        assert command.execute(db_service).success
    commands = [_reload(command) for command in commands]
    for command in commands:
        assert command.undo(db_service).success
    assert repo.snapshot_by_marker("marker") == before
    assert db_service.get_marker("marker").geometry == BOWTIE
    for command in commands:
        assert _reload(command).execute(db_service).success
    assert repo.get_states("marker")[0].geometry == RING
    assert db_service.get_marker("marker").geometry == RING


def test_recorded_legacy_dated_edit_replays(db_service, map_id):
    """History written before strict checks still undoes and redoes."""
    db_service.insert_marker(_marker(map_id))
    _store_state_unchecked(db_service, _state(BOWTIE))
    snapshot = db_service.feature_geometry_repo.snapshot_by_marker("marker")
    command = ReplaceFeatureGeometryStatesCommand(map_id, "marker", [], snapshot)
    command.after_snapshot = copy.deepcopy(snapshot)
    command._is_executed = True

    assert command.undo(db_service).success
    assert command.execute(db_service).success
    assert db_service.feature_geometry_repo.snapshot_by_marker("marker") == snapshot


@pytest.mark.parametrize("empty", [None, [], {}], ids=["none", "list", "dict"])
def test_regions_cannot_be_created_or_left_without_an_outline(
    db_service, map_id, empty
):
    created = {**_marker(map_id).to_dict(), "geometry": empty}
    assert not CreateMarkerCommand(created).execute(db_service).success
    assert db_service.get_marker("marker") is None

    db_service.insert_marker(_marker(map_id))
    saved = db_service.get_marker("marker").to_dict()
    before = {key: saved[key] for key in ("geometry", "x", "y")}
    for command in (
        UpdateMarkerCommand("marker", {"geometry": empty}),
        UpdateFeatureBaseGeometryCommand(
            "marker", before, {**before, "geometry": empty}
        ),
    ):
        assert not command.execute(db_service).success
        assert db_service.get_marker("marker").to_dict() == saved


def test_point_cannot_become_a_region_without_an_outline(db_service, map_id):
    point = _marker(map_id, feature_type="point")
    point.geometry = None
    db_service.insert_marker(point)

    result = UpdateMarkerCommand("marker", {"feature_type": "region"}).execute(
        db_service
    )

    assert not result.success
    assert db_service.get_marker("marker").is_point


def test_legacy_region_without_an_outline_stays_editable(db_service, map_id):
    legacy = _marker(map_id)
    legacy.geometry = None
    db_service.insert_marker(legacy)

    for update in ({"label": "New"}, {"geometry": []}, {"geometry": RING}):
        assert UpdateMarkerCommand("marker", update).execute(db_service).success
    assert db_service.get_marker("marker").geometry == RING


UNCLEAN = pytest.mark.parametrize(
    "geometry",
    [
        [{"x": "0.1", "y": 0.1}, *RING[1:]],
        [{"x": 0.1, "y": 0.1, "z": 1}, *RING[1:]],
        {**HOLED, "name": "Lake"},
        {**MULTIPART, "name": "Realm"},
        {"polygons": [{**part, "name": "Isle"} for part in MULTIPART["polygons"]]},
        {"polygons": [HOLED]},
        {"outer": RING},
        {"outer": RING, "holes": ""},
        {"outer": RING, "holes": {}},
        {"polygons": [HOLED, {**MULTIPART["polygons"][0], "holes": ""}]},
        {"polygons": [HOLED, {**MULTIPART["polygons"][0], "holes": {}}]},
        None,
    ],
    ids=[
        "string",
        "vertex-key",
        "holed-key",
        "multipart-key",
        "part-key",
        "one-part",
        "no-holes",
        "text-holes",
        "dict-holes",
        "part-text-holes",
        "part-dict-holes",
        "none",
    ],
)


@UNCLEAN
@pytest.mark.parametrize("replaces", [False, True], ids=["new", "changed"])
def test_dated_geometry_is_checked_before_it_is_normalized(
    db_service, map_id, geometry, replaces
):
    db_service.insert_marker(_marker(map_id))
    repo = db_service.feature_geometry_repo
    if replaces:
        repo.replace_marker_states("marker", [_state(_ring(0.5, 0.5, 0.6, 0.6))])
    before = repo.snapshot_by_marker("marker")
    after = {**_state(RING).to_dict(), "geometry": geometry}
    command = ReplaceFeatureGeometryStatesCommand(map_id, "marker", before, [after])

    # The worker receives commands through JSON, never the live object.
    assert not _reload(command).execute(db_service).success
    assert repo.snapshot_by_marker("marker") == before


def _stored_text(db_service):
    """Read the column itself; the repository would normalize it."""
    rows = db_service.require_connection().execute(
        "SELECT id, geometry FROM feature_geometry_states"
    )
    return {row["id"]: row["geometry"] for row in rows}


@pytest.mark.parametrize("retimed", [False, True])
def test_other_edits_keep_unclean_legacy_rows_untouched(db_service, map_id, retimed):
    db_service.insert_marker(_marker(map_id))
    repo = db_service.feature_geometry_repo
    _store_state_unchecked(db_service, _state(RING, 1.0, "legacy"))
    unclean = json.dumps([{"x": str(p["x"]), "y": p["y"], "z": 1} for p in RING])
    with db_service.transaction() as conn:
        conn.execute("UPDATE feature_geometry_states SET geometry = ?", (unclean,))
    before = repo.snapshot_by_marker("marker")
    legacy = {**before[0], "effective_date": 3.0} if retimed else before[0]
    command = ReplaceFeatureGeometryStatesCommand(
        map_id, "marker", before, [legacy, _state(RING, 2.0, "new")]
    )

    assert command.execute(db_service).success
    assert _stored_text(db_service) == {"legacy": unclean, "new": json.dumps(RING)}
    command = _reload(command)
    assert command.undo(db_service).success
    assert _stored_text(db_service) == {"legacy": unclean}
    assert repo.snapshot_by_marker("marker") == before
    assert _reload(command).execute(db_service).success
    assert _stored_text(db_service)["legacy"] == unclean


def test_booleans_do_not_count_as_unchanged_coordinates(db_service, map_id):
    corner = _ring(0.0, 0.0, 1.0, 1.0)
    swapped = [{k: bool(v) for k, v in point.items()} for point in corner]
    assert swapped == corner
    db_service.insert_marker(_marker(map_id, corner))
    repo = db_service.feature_geometry_repo
    repo.replace_marker_states("marker", [_state(corner)])
    states = repo.snapshot_by_marker("marker")
    before = {"geometry": corner, "x": 0.25, "y": 0.25}

    for command in (
        UpdateMarkerCommand("marker", {"geometry": swapped}),
        UpdateFeatureBaseGeometryCommand(
            "marker", before, {**before, "geometry": swapped}
        ),
        ReplaceFeatureGeometryStatesCommand(
            map_id, "marker", states, [{**states[0], "geometry": swapped}]
        ),
    ):
        assert not command.execute(db_service).success
    assert json.dumps(db_service.get_marker("marker").geometry) == json.dumps(corner)
    assert _stored_text(db_service) == {"state": json.dumps(corner)}


def test_unchanged_legacy_booleans_do_not_block_other_edits(db_service, map_id):
    legacy = [{"x": False, "y": 0.0}, {"x": 1.0, "y": 0.0}, {"x": 1.0, "y": 1.0}]
    db_service.insert_marker(_marker(map_id, legacy))

    assert UpdateMarkerCommand("marker", {"label": "New"}).execute(db_service).success


@pytest.mark.parametrize("undone_before_upgrade", [False, True])
def test_recorded_legacy_base_edit_replays(db_service, map_id, undone_before_upgrade):
    """An older build saved these commands without a ``recorded`` field."""
    current = RING if undone_before_upgrade else BOWTIE
    db_service.insert_marker(_marker(map_id, current))
    anchor = {"x": 0.25, "y": 0.25}
    command = UpdateFeatureBaseGeometryCommand.from_dict(
        {
            "marker_id": "marker",
            "before": {"geometry": copy.deepcopy(RING), **anchor},
            "after": {"geometry": copy.deepcopy(BOWTIE), **anchor},
        }
    )
    command.restore_base_state({"is_executed": not undone_before_upgrade})

    if not undone_before_upgrade:
        assert command.undo(db_service).success
        assert db_service.get_marker("marker").geometry == RING
        command = _reload(command)
    assert command.execute(db_service).success
    assert db_service.get_marker("marker").geometry == BOWTIE


def test_new_base_edit_is_still_checked_after_transport(db_service, map_id):
    db_service.insert_marker(_marker(map_id))
    before = {"geometry": copy.deepcopy(RING), "x": 0.25, "y": 0.25}
    command = UpdateFeatureBaseGeometryCommand(
        "marker", before, {**before, "geometry": copy.deepcopy(BOWTIE)}
    )

    for _attempt in range(2):
        command = _reload(command)
        assert not command.execute(db_service).success
    assert db_service.get_marker("marker").geometry == RING
