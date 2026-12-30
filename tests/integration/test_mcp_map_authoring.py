"""An assistant's map changes run through real admission, history and undo."""

import io
import json
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from src.commands.mcp_authoring import AuthoringTask
from src.commands.mcp_changes import McpChangesCommand
from src.commands.registry import get_command_types
from src.core.entities import Entity
from src.core.event_binding import EventBinding
from src.core.events import Event
from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map, MapLayerNode
from src.core.map_layer_tree import feature_node, new_layer_tree, walk
from src.core.marker import MapFeature
from src.core.marker_appearance import MARKER_ICON_ID_ATTRIBUTE
from src.core.mcp_access import AUTHORING_GROUPS, McpFailure, without_map_details
from src.services.command_execution import execute_with_history
from src.services.db_service import DatabaseService
from src.services.history_service import HistoryService
from src.services.mcp_authority import Authority
from src.services.mcp_baselines import baseline
from src.services.mcp_gallery import recover
from src.services.mcp_map_facts import icon_catalog
from src.services.mcp_media import GALLERY, MAP, Job, map_background

pytestmark = pytest.mark.ci_fast
SECOND = 1 / 86400


def box(x, y, size=0.2):
    return [
        {"x": x, "y": y},
        {"x": x + size, "y": y},
        {"x": x + size, "y": y + size},
        {"x": x, "y": y + size},
    ]


def picture(form="PNG", size=(64, 32)):
    data = io.BytesIO()
    Image.new("RGB", size, "teal").save(data, form)
    return data.getvalue()


class Assistant:
    """Drive one connected assistant against a world on disk."""

    def __init__(self, root):
        self.root = root
        self.auth = Authority()
        self.auth.set_policy("direct", AUTHORING_GROUPS)
        self.auth.set_scopes(("maps",))
        self.auth.admit("client", "sid")
        self.keys = 0
        self.open()

    def open(self):
        self.db = DatabaseService(str(self.root / "world.kraken"))
        self.db.connect()
        from src.services.asset_store import AssetStore

        recover(AssetStore(str(self.root)), self.db.get_attachment_repo())
        self.history = HistoryService(self.db, "w")
        for name, cls in get_command_types().items():
            self.history.register_command_type(name, cls)
        self.task = AuthoringTask(lambda: self.db, lambda generation: self.auth)
        self.ready = []
        self.task.ready.connect(self.ready.append)

    def restart(self):
        self.db.close()
        self.open()

    def request(self, ops, mode="commit", key=None, **fields):
        self.keys += 1
        return dict(
            generation="g",
            world_id="w",
            database=str(self.db.db_path),
            client="client",
            sid="sid",
            epoch=self.epoch(),
            deadline=time.monotonic() + 15,
            tool="submit_changeset",
            arguments=dict(
                mode=mode,
                changeset=dict(
                    world_id="w",
                    title="Maps",
                    version=1,
                    idempotency_key=key or f"k{self.keys}",
                    operations=ops,
                    **fields,
                ),
            ),
        )

    def epoch(self):
        """Start a call as an assistant would, some time after its last one."""
        caller = self.auth.sessions["sid"]
        caller.last_call = 0
        return caller.epoch

    def run(self):
        payload = self.ready.pop()
        command = McpChangesCommand(payload["title"])
        command.restore_base_state(payload["base"])
        result = execute_with_history(self.db, self.history, command, "execute")
        return command, result

    def commit(self, *ops, **fields):
        request = self.request(list(ops), **fields)
        self.task.dispatch(request)
        command, result = self.run()
        assert result.success, result.message
        return command, result.data["receipt"]["ids"], result

    def refused(self, *ops, **fields):
        before = self.dump()
        with pytest.raises(McpFailure) as caught:
            self.task.dispatch(self.request(list(ops), **fields))
        assert self.dump() == before and not self.ready
        return caught.value

    def native(self, action, key, revision=1, **extra):
        request = self.request([])
        request.update(native=action, key=key, revision=revision, **extra)
        return self.task.dispatch(request)

    def step(self, command, action):
        result = execute_with_history(self.db, self.history, command, action)
        assert result is None or result.success, result.message
        return result

    def recorded(self, stack):
        """Rebuild the latest command from saved history, as after a restart."""
        record = self.history.load_stacks()[stack][-1]
        command = get_command_types()[record["type"]].from_dict(record["data"])
        command.restore_base_state(record["base"])
        return command

    def dump(self):
        """Capture everything a creator could notice, without the change log."""
        conn = self.db.require_connection()
        tables = ("maps", "markers", "events", "entities", "relations")
        rows = {
            name: sorted(map(repr, map(tuple, conn.execute(f"SELECT * FROM {name}"))))
            for name in tables
        }
        rows["states"] = [
            self.db.feature_geometry_repo.snapshot_by_marker(row[0])
            for row in conn.execute("SELECT id FROM markers ORDER BY id")
        ]
        rows["files"] = self.files()
        return rows

    def files(self):
        folder = self.root / "assets"
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in folder.rglob("*")
            if path.is_file() and ".history" not in path.parts
        }

    def stage(self, data=None, purpose=MAP):
        data = data or picture()
        token = f"image{len(self.auth.media.jobs)}"
        job = Job(("client", "sid", 1), 0, purpose=purpose)
        job.state = "ready"
        job.images = {token: map_background(data)}
        self.auth.media.jobs[f"job{token}"] = job
        return token

    def revision(self, kind, key):
        return baseline(self.db, "w", kind, key)["expected_revision"]

    def ref(self, kind, key):
        return dict(id=key, expected_revision=self.revision(kind, key))

    def dated(self, state):
        repo = self.db.feature_geometry_repo
        repo.replace_marker_states(
            state.marker_id, [*repo.get_states(state.marker_id), state]
        )

    def owner(self, kind, key):
        return dict(kind=kind, **self.ref(kind, key))

    def states_ref(self, key):
        return dict(
            id=key,
            expected_states_revision=self.revision("map_feature_states", key),
        )

    def layers_ref(self, key="m"):
        return dict(id=key, expected_layers_revision=self.revision("map_layers", key))


@pytest.fixture
def ai(tmp_path, qapp):
    assistant = Assistant(tmp_path)
    (tmp_path / "assets" / "maps").mkdir(parents=True)
    (tmp_path / "assets" / "maps" / "coast.png").write_bytes(picture())
    assistant.db.insert_map(Map("Coast", "assets/maps/coast.png", id="m"))
    yield assistant
    assistant.db.close()


def realm(ai, geometry=None, name="Realm", kind="region", tree=True):
    entity = Entity(name, "place")
    ai.db.insert_entity(entity)
    feature = MapFeature(
        "m", entity.id, "entity", 0.2, 0.2, feature_type=kind, label=name
    )
    if kind != "point":
        feature.set_geometry(geometry or box(0.1, 0.1))
    ai.db.insert_marker(feature)
    if tree:
        item = ai.db.get_map("m")
        item.layers = item.layers or new_layer_tree()
        item.layers.children[0].children.append(feature_node(feature, name))
        ai.db.insert_map(item)
    return feature


def states(ai, key):
    return ai.db.feature_geometry_repo.snapshot_by_marker(key)


def draw(ai, owner, temp="f", **fields):
    values = dict(
        operation="create_map_feature",
        temp_id=temp,
        map=ai.ref("map", "m"),
        object=owner,
        feature_type="region",
        geometry=box(0.5, 0.5),
    )
    values.update(fields)
    return {key: value for key, value in values.items() if value is not None}


def test_objects_and_all_shapes_are_one_step(ai):
    """One batch works on a map without layers and undoes as a whole."""
    empty = ai.dump()
    icon = icon_catalog(ai.db).definitions[3].id
    command, ids, result = ai.commit(
        # The relation names a record that a later operation creates.
        dict(
            operation="create_relation",
            temp_id="r",
            source=dict(kind="entity", temp_id="town"),
            target=dict(kind="entity", temp_id="land"),
            rel_type="part of",
        ),
        dict(operation="create_entity", temp_id="town", name="Ness", type="Town"),
        dict(operation="create_entity", temp_id="land", name="Land", type="Realm"),
        dict(operation="create_event", temp_id="war", name="War", lore_date=3.0),
        draw(
            ai,
            dict(kind="entity", temp_id="town"),
            "point",
            feature_type="point",
            geometry=None,
            position=dict(x=0.25, y=0.75),
            icon_id=icon,
        ),
        draw(ai, dict(kind="entity", temp_id="land"), "region", label="The Land"),
        draw(
            ai,
            dict(kind="event", temp_id="war"),
            "path",
            feature_type="path",
            geometry=box(0.1, 0.1)[:2],
        ),
    )
    point = ai.db.get_marker(ids["point"])
    assert (point.x, point.y, point.label) == (0.25, 0.75, "Ness")
    assert point.attributes[MARKER_ICON_ID_ATTRIBUTE] == icon
    assert ai.db.get_marker(ids["region"]).geometry == box(0.5, 0.5)
    nodes = {node.id: node.name for node, _ in walk(ai.db.get_map("m").layers)}
    assert nodes[ids["land"]] == "The Land" and nodes[ids["town"]] == "Ness"
    assert result.data["changed_maps"] == ["m"]
    done = ai.dump()
    ai.step(command, "undo")
    assert ai.dump() == empty
    ai.step(command, "redo")
    assert ai.dump() == done


def test_history_from_disk_undoes_every_kind_of_map_change(ai):
    feature, marker = realm(ai), realm(ai, name="Ness", kind="point")
    before = ai.dump()
    icon = icon_catalog(ai.db).definitions[5].id
    ai.commit(
        dict(
            operation="update_map_feature",
            **ai.ref("map_feature", feature.id),
            geometry=box(0.3, 0.3),
            label="New Realm",
        ),
        dict(
            operation="update_map_feature",
            **ai.ref("map_feature", marker.id),
            icon_id=icon,
            position=dict(x=0.9, y=0.9),
        ),
        dict(
            operation="create_map_state",
            temp_id="s",
            feature=ai.states_ref(feature.id),
            geometry=box(0.4, 0.4),
            timing=dict(lore_date=5.0),
        ),
        dict(operation="create_map_layer", temp_id="l", map=ai.layers_ref(), name="L"),
    )
    done = ai.dump()
    ai.restart()
    ai.step(ai.recorded("undo"), "undo")
    assert ai.dump() == before
    ai.restart()
    ai.step(ai.recorded("redo"), "redo")
    assert ai.dump() == done


def test_combined_parts_are_saved_and_explained(ai):
    entity = Entity("Isles", "place")
    ai.db.insert_entity(entity)
    overlapping = dict(
        polygons=[
            dict(outer=box(0.1, 0.1), holes=[]),
            dict(outer=box(0.2, 0.2), holes=[]),
        ]
    )
    command, ids, result = ai.commit(
        draw(ai, ai.owner("entity", entity.id), geometry=overlapping)
    )
    assert isinstance(ai.db.get_marker(ids["f"]).geometry, list)
    assert result.data["receipt"]["shape_notices"]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (dict(geometry=box(0.9, 0.9)), "INVALID_GEOMETRY"),
        (dict(geometry=box(0.1, 0.1)[:2]), "INVALID_GEOMETRY"),
        (
            dict(geometry=[box(0.1, 0.1)[i] for i in (0, 2, 1, 3)]),
            "INVALID_GEOMETRY",
        ),
        (dict(geometry=[{"x": True, "y": 0}] * 4), "INVALID_GEOMETRY"),
        (dict(geometry={"outer": 3, "holes": []}), "INVALID_GEOMETRY"),
        (dict(geometry="nonsense"), "INVALID_GEOMETRY"),
        (dict(position=dict(x=0.1, y=0.1)), "GEOMETRY_TYPE"),
        (dict(icon_id="anything"), "ICON_NEEDS_MARKER"),
        (dict(layer=dict(id="missing")), "MISSING_LAYER"),
        (dict(layer=dict(temp_id="later")), "INVALID_REFERENCE"),
        (dict(feature_type="trajectory"), "INVALID_OPERATION"),
        (dict(geometry=None), "GEOMETRY_TYPE"),
        (dict(object=dict(kind="entity", temp_id="none")), "INVALID_REFERENCE"),
    ],
)
def test_unusable_features_leave_nothing(ai, change, reason):
    entity = Entity("Land", "place")
    ai.db.insert_entity(entity)
    failure = ai.refused(draw(ai, ai.owner("entity", entity.id), **change))
    assert failure.reason_code == reason
    assert failure.as_result()["field"].startswith("operations[0]")


def test_unknown_icon_is_refused_with_its_field(ai):
    entity = Entity("Ness", "place")
    ai.db.insert_entity(entity)
    failure = ai.refused(
        draw(
            ai,
            ai.owner("entity", entity.id),
            feature_type="point",
            geometry=None,
            position=dict(x=0.1, y=0.1),
            icon_id="C:/icons/castle.svg",
        )
    ).as_result()
    assert failure["reason_code"] == "UNKNOWN_ICON"
    assert failure["field"] == "operations[0].icon_id"
    assert "castle" not in repr(failure)


def test_icon_change_keeps_size_and_anchor(ai):
    marker = realm(ai, kind="point")
    marker.attributes = {"_v_marker_size": 77, "keep": 1}
    ai.db.insert_marker(marker)
    icon = icon_catalog(ai.db).definitions[4].id
    command, _, _ = ai.commit(
        dict(
            operation="update_map_feature",
            **ai.ref("map_feature", marker.id),
            icon_id=icon,
        )
    )
    saved = ai.db.get_marker(marker.id)
    assert saved.attributes == {**marker.attributes, MARKER_ICON_ID_ATTRIBUTE: icon}
    assert (saved.x, saved.y) == (marker.x, marker.y)
    ai.step(command, "undo")
    assert ai.db.get_marker(marker.id).attributes == marker.attributes


def test_second_feature_for_an_object_names_the_first(ai):
    feature = realm(ai)
    failure = ai.refused(draw(ai, ai.owner("entity", feature.object_id)))
    assert failure.reason_code == "OBJECT_ALREADY_ON_MAP"
    assert failure.conflicts[0]["id"] == feature.id
    owner = dict(kind="entity", temp_id="a")
    failure = ai.refused(
        dict(operation="create_entity", temp_id="a", name="A", type="T"),
        draw(ai, owner, "one"),
        draw(ai, owner, "two"),
    )
    assert failure.reason_code == "OBJECT_ALREADY_ON_MAP"


def test_every_stale_dependency_is_named_at_once(ai):
    feature = realm(ai)
    base, dated = ai.ref("map_feature", feature.id), ai.states_ref(feature.id)
    layers = ai.layers_ref()
    current = ai.db.get_marker(feature.id)
    current.label = "Changed"
    ai.db.insert_marker(current)
    ai.dated(FeatureGeometryState(feature.id, 2.0, box(0.3, 0.3), 0.4, 0.4))
    failure = ai.refused(
        dict(operation="update_map_feature", **base, label="Mine"),
        dict(
            operation="create_map_state",
            temp_id="s",
            feature=dated,
            geometry=box(0.4, 0.4),
            timing=dict(lore_date=5.0),
        ),
        dict(operation="create_map_layer", temp_id="l", map=layers, name="L"),
    )
    assert failure.code == "CONFLICT"
    assert {item["kind"] for item in failure.conflicts} == {
        "map_feature",
        "map_feature_states",
    }


def test_missing_permissions_and_scope(ai):
    feature = realm(ai)
    change = dict(
        operation="update_map_feature",
        **ai.ref("map_feature", feature.id),
        label="Mine",
    )
    ai.auth.set_policy("direct", ["create", "modify", "media"])
    assert ai.refused(change).code == "PERMISSION_DENIED"
    ai.auth.set_policy("direct", ["create", "change_maps"])
    assert ai.refused(change).code == "PERMISSION_DENIED"
    ai.auth.set_policy("direct", AUTHORING_GROUPS)
    ai.auth.set_scopes(())
    assert ai.refused(change).code == "SCOPE_DISABLED"


@pytest.mark.parametrize("reason", ["revoke", "scope", "draft", "world"])
def test_loss_of_admission_before_saving(ai, reason):
    feature = realm(ai)
    before = ai.dump()
    ai.task.dispatch(
        ai.request(
            [
                dict(
                    operation="update_map_feature",
                    **ai.ref("map_feature", feature.id),
                    label="Mine",
                )
            ]
        )
    )
    if reason == "revoke":
        ai.auth.set_policy("direct", ["create", "modify", "media"])
    elif reason == "scope":
        ai.auth.set_scopes(())
    elif reason == "draft":
        ai.task.drafts.changed("map:m")
    else:
        ai.auth.close()
    with pytest.raises(McpFailure):
        ai.run()
    assert ai.dump() == before


def test_open_map_work_stops_an_event_that_moves_a_border(ai):
    feature = realm(ai)
    event = Event("Treaty", 10.0)
    ai.db.insert_event(event)
    ai.dated(
        FeatureGeometryState(
            feature.id,
            10.0,
            box(0.3, 0.3),
            0.4,
            0.4,
            event_binding=EventBinding(event.id, "start", 0),
        )
    )
    before = ai.dump()
    op = dict(operation="update_event", **ai.ref("event", event.id), lore_date=20.0)
    check = ai.request([op])
    check["tool"] = "validate_changeset"
    fingerprint = ai.task.dispatch(check)["timing"]["fingerprint"]
    ai.task.dispatch(ai.request([op], confirmation=fingerprint))
    assert "map:m" in ai.ready[-1]["touched"]
    ai.task.drafts.changed("map:m")
    with pytest.raises(McpFailure):
        ai.run()
    assert ai.dump() == before


@pytest.mark.parametrize("purpose", [MAP, GALLERY])
def test_one_image_cannot_be_both_background_and_attachment(ai, purpose):
    token = ai.stage(purpose=purpose)
    failure = ai.refused(
        new_map(token),
        dict(operation="create_entity", temp_id="a", name="A", type="T"),
        dict(
            operation="attach_image",
            owner=dict(kind="entity", temp_id="a"),
            staged_image_id=token,
        ),
    )
    assert failure.reason_code == "IMAGE_PURPOSE"
    assert failure.as_result()["field"] == "operations[2].staged_image_id"


@pytest.mark.parametrize(("map_id", "key"), [("m", "map:m"), ("", "map:*")])
def test_started_map_work_reaches_the_final_check(map_id, key, ai):
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Signal

    from src.app.mcp_composition import _connect_map_drafts

    class Edits(QObject):
        draft_started = Signal(str)
        raster_save_state_changed = Signal(str, str, str)
        raster_edit_started = Signal()
        marker_drag_started = Signal()

    edits = Edits()
    window = SimpleNamespace(
        app_coordinator=SimpleNamespace(map_edits=edits),
        map_handler=edits,
        map_widget=SimpleNamespace(view=edits),
    )
    _connect_map_drafts(window, SimpleNamespace(author_task=ai.task))
    version = ai.task.drafts.version()
    edits.draft_started.emit(map_id)
    assert ai.task.drafts.changes[key] > version
    version = ai.task.drafts.version()
    edits.raster_save_state_changed.emit("node", "saved", "")
    assert ai.task.drafts.version() == version
    edits.raster_save_state_changed.emit("node", "saving", "")
    with pytest.raises(McpFailure):
        ai.task.drafts.check(version, {"map:m"})
    ai.task.drafts.check(version, {"some-entity"})


def test_repeated_request_returns_the_same_receipt(ai):
    entity = Entity("Land", "place")
    ai.db.insert_entity(entity)
    request = ai.request([draw(ai, ai.owner("entity", entity.id))], key="same")
    ai.task.dispatch(request)
    _, result = ai.run()
    done = ai.dump()
    ai.epoch()
    assert ai.task.dispatch(request) == result.data["receipt"]
    assert ai.dump() == done and not ai.ready


def test_proposal_waits_for_permission_and_checks_again(ai):
    feature = realm(ai)
    before = ai.dump()
    ai.task.dispatch(
        ai.request(
            [
                dict(
                    operation="update_map_feature",
                    **ai.ref("map_feature", feature.id),
                    geometry=box(0.3, 0.3),
                )
            ],
            "propose",
            "p",
        )
    )
    assert ai.dump() == before
    row = ai.native("list", "p")["rows"][0]
    change = row["maps"]["changes"][0]
    assert (change["before"], change["after"]) == (box(0.1, 0.1), box(0.3, 0.3))
    assert change["image_path"].endswith("coast.png") and not row["blocked"]
    ai.auth.set_policy("reviewed", ["create", "modify"])
    row = ai.native("list", "p")["rows"][0]
    assert row["blocked"] == "NOT_ALLOWED_IN_SETTINGS" and row["outcome"] == "proposed"
    with pytest.raises(McpFailure, match="PERMISSION_DENIED"):
        ai.native("apply", "p")
    assert ai.dump() == before
    ai.auth.set_policy("reviewed", AUTHORING_GROUPS)
    ai.native("apply", "p")
    ai.run()
    assert ai.db.get_marker(feature.id).geometry == box(0.3, 0.3)


def test_changed_map_makes_a_proposal_conflict(ai):
    feature = realm(ai)
    change = dict(
        operation="update_map_feature",
        **ai.ref("map_feature", feature.id),
        geometry=box(0.3, 0.3),
    )
    ai.task.dispatch(ai.request([change], "propose", "p"))
    current = ai.db.get_marker(feature.id)
    current.set_geometry(box(0.6, 0.6))
    ai.db.insert_marker(current)
    before = ai.dump()
    row = ai.native("list", "p")["rows"][0]
    assert row["maps"]["problem"] == "STALE_OBJECT"
    assert row["maps"]["changes"][0]["after"] == box(0.3, 0.3)
    assert ai.native("apply", "p")["outcome"] == "conflicted"
    assert ai.dump() == before and not ai.ready


def test_locked_features_are_protected(ai):
    feature = realm(ai)
    item = ai.db.get_map("m")
    next(n for n, _ in walk(item.layers) if n.id == feature.object_id).locked = True
    ai.db.insert_map(item)
    failure = ai.refused(
        dict(
            operation="update_map_feature",
            **ai.ref("map_feature", feature.id),
            label="Mine",
        )
    )
    assert failure.reason_code == "FEATURE_LOCKED"


# Dated states


def treaty(ai, **timing):
    return dict(
        operation="create_map_state",
        temp_id="s",
        geometry=box(0.4, 0.4),
        timing=timing,
    )


def test_treaty_moves_its_border_in_the_same_batch(ai):
    """A border starts exactly 90 seconds after an Event the batch creates."""
    feature = realm(ai)
    before = ai.dump()
    command, ids, _ = ai.commit(
        dict(
            operation="create_event",
            temp_id="treaty",
            name="Treaty",
            lore_date=100.5,
            lore_duration=2.0,
        ),
        dict(
            treaty(
                ai,
                event=dict(temp_id="treaty"),
                endpoint="end",
                offset_seconds=90,
            ),
            feature=ai.states_ref(feature.id),
        ),
    )
    row = states(ai, feature.id)[0]
    assert row["effective_date"] == pytest.approx(102.5 + 90 * SECOND, abs=1e-9)
    assert row["event_binding"]["event_id"] == ids["treaty"]
    done = ai.dump()
    ai.step(command, "undo")
    assert ai.dump() == before
    ai.step(command, "redo")
    assert ai.dump() == done


def test_retimed_event_and_new_state_use_the_final_date(ai):
    feature = realm(ai)
    event = Event("Treaty", 10.0)
    ai.db.insert_event(event)
    link = EventBinding(event.id, "start", 0)
    ai.dated(
        FeatureGeometryState(
            feature.id, 10.0, box(0.3, 0.3), 0.4, 0.4, event_binding=link
        )
    )
    before = ai.dump()
    ops = [
        dict(operation="update_event", **ai.ref("event", event.id), lore_date=20.0),
        dict(
            treaty(
                ai,
                event=ai.ref("event", event.id),
                endpoint="start",
                offset_seconds=60,
            ),
            feature=ai.states_ref(feature.id),
        ),
    ]
    check = ai.request(ops)
    check["tool"] = "validate_changeset"
    checked = ai.task.dispatch(check)
    assert checked["map_changes"][0]["change"] == "new_state"
    # The solver names the world by its database path, which stays local.
    assert "world_id" not in checked["timing"]
    assert json.dumps(str(ai.db.db_path))[1:-1] not in json.dumps(checked)
    command, ids, result = ai.commit(
        *ops, confirmation=checked["timing"]["fingerprint"]
    )
    assert [row["effective_date"] for row in states(ai, feature.id)] == pytest.approx(
        [20.0, 20.0 + 60 * SECOND]
    )
    assert any(e["object_id"] == event.id for e in result.data["lore_effects"])
    ai.step(command, "undo")
    assert ai.dump() == before


def test_colliding_retime_keeps_the_border_date(ai):
    """An Event change is never refused because of a border."""
    feature = realm(ai)
    event = Event("Treaty", 10.0)
    ai.db.insert_event(event)
    link = EventBinding(event.id, "start", 0)
    for day, binding in ((10.0, link), (20.0, None)):
        ai.dated(
            FeatureGeometryState(
                feature.id, day, box(0.3, 0.3), 0.4, 0.4, event_binding=binding
            )
        )
    ops = [dict(operation="update_event", **ai.ref("event", event.id), lore_date=20.0)]
    ai.task.dispatch(ai.request(ops, "propose", "p"))
    row = ai.native("list", "p")["rows"][0]
    borders = [c for c in row["timing"]["consequences"] if c.get("kind") == "border"]
    assert borders and borders[0]["before_text"]
    ai.native("apply", "p")
    _, result = ai.run()
    assert result.success and result.data["receipt"]["border_notices"]
    assert ai.db.get_event(event.id).lore_date == 20.0
    assert [r["effective_date"] for r in states(ai, feature.id)] == [10.0, 20.0]


def test_without_maps_read_access_no_map_or_feature_is_named(ai):
    """A border still follows its Event, but its map stays private."""
    feature = realm(ai, name="Hidden Realm")
    event = Event("Treaty", 10.0)
    ai.db.insert_event(event)
    link = EventBinding(event.id, "start", 0)
    ai.dated(
        FeatureGeometryState(
            feature.id, 10.0, box(0.3, 0.3), 0.4, 0.4, event_binding=link
        )
    )
    ai.auth.set_policy("direct", ["modify"])
    ai.auth.set_scopes(())
    op = dict(operation="update_event", **ai.ref("event", event.id), lore_date=20.0)

    def answer(request):
        found = []
        # Validation and status calls are spaced apart, as from a real client.
        caller = ai.auth.sessions["sid"]
        caller.last_validation = caller.last_status = 0
        ai.task.finished.connect(found.append)
        ai.task.run(dict(request, request_id="r"))
        ai.task.finished.disconnect(found.append)
        return found[0]["result"]["data"]

    check = ai.request([op])
    check["tool"] = "validate_changeset"
    checked = answer(check)
    text = json.dumps(checked)
    assert "Coast" not in text and "Hidden Realm" not in text
    assert "Maps" in checked["timing"]["map_notice"]
    ai.auth.set_scopes(("maps",))
    check = ai.request([op])
    check["tool"] = "validate_changeset"
    assert "Hidden Realm" in json.dumps(answer(check))
    ai.auth.set_scopes(())
    _, _, result = ai.commit(op, confirmation=checked["timing"]["fingerprint"])
    assert states(ai, feature.id)[0]["effective_date"] == 20.0
    # The stored receipt stays complete; only what is sent is reduced.
    receipt = result.data["receipt"]
    assert "Hidden Realm" in receipt["border_notices"][0]
    sent = json.dumps(without_map_details(receipt))
    assert "Coast" not in sent and "Hidden Realm" not in sent
    replay = ai.request([], "commit")
    replay["tool"] = "get_changeset_status"
    replay["arguments"] = dict(world_id="w", idempotency_key="k3")
    text = json.dumps(answer(replay))
    assert "border_notices" in text and "Hidden Realm" not in text


def test_delivery_rechecks_maps_read_access():
    """Access can narrow after the worker has already answered."""
    from src.app.coordinators.mcp_coordinator import McpCoordinator

    data = {"map_changes": [{"name": "Hidden Realm"}], "border_notices": ["Coast"]}
    result = {"status": "OK", "data": data}
    narrowed = SimpleNamespace(_scopes=())
    McpCoordinator._withhold_maps(narrowed, "submit_changeset", result)
    text = json.dumps(result)
    assert "Hidden Realm" not in text and "Coast" not in text


def test_taken_time_names_the_other_state(ai):
    feature = realm(ai)
    other = FeatureGeometryState(feature.id, 5.0, box(0.3, 0.3), 0.4, 0.4)
    ai.dated(other)
    failure = ai.refused(
        dict(
            treaty(ai, lore_date=5.0 + SECOND / 10),
            feature=ai.states_ref(feature.id),
        )
    )
    assert failure.reason_code == "STATE_TIME_TAKEN"
    assert failure.conflicts[0]["id"] == other.id
    assert "starts on" in failure.explanation


@pytest.mark.parametrize(
    ("timing", "reason"),
    [
        ({}, "STATE_TIMING"),
        (dict(lore_date=1.0, endpoint="start"), "STATE_TIMING"),
        (dict(lore_date=1e300), "STATE_TIMING"),
        (dict(lore_date=True), "STATE_TIMING"),
        (dict(event=dict(id="x"), endpoint="start"), "STATE_TIMING"),
        (dict(event=dict(temp_id="none"), endpoint="start"), "INVALID_REFERENCE"),
    ],
)
def test_ambiguous_timing_is_refused(ai, timing, reason):
    feature = realm(ai)
    failure = ai.refused(dict(treaty(ai, **timing), feature=ai.states_ref(feature.id)))
    assert failure.reason_code == reason


def test_event_link_rejects_bad_ends_and_offsets(ai):
    feature, event = realm(ai), Event("Treaty", 10.0)
    ai.db.insert_event(event)
    for extra in (
        dict(endpoint="middle"),
        dict(endpoint="start", offset_seconds=1.5),
    ):
        failure = ai.refused(
            dict(
                treaty(ai, event=ai.ref("event", event.id), **extra),
                feature=ai.states_ref(feature.id),
            )
        )
        assert failure.reason_code == "STATE_TIMING"


def test_state_correction_unlink_and_removal(ai):
    feature, event = realm(ai), Event("Treaty", 10.0)
    ai.db.insert_event(event)
    linked = FeatureGeometryState(
        feature.id,
        10.0,
        box(0.3, 0.3),
        0.4,
        0.4,
        event_binding=EventBinding(event.id, "start", 0),
    )
    spare = FeatureGeometryState(feature.id, 30.0, box(0.5, 0.5), 0.6, 0.6)
    for row in (linked, spare):
        ai.dated(row)
    before = ai.dump()
    change = dict(
        operation="update_map_state",
        **ai.ref("map_state", linked.id),
        geometry=box(0.6, 0.6),
        timing=dict(lore_date=12.5),
    )
    assert ai.refused(change).reason_code == "STATES_REVISION_REQUIRED"
    change["expected_states_revision"] = ai.revision("map_feature_states", feature.id)
    command, _, _ = ai.commit(
        change, dict(operation="remove_map_state", **ai.ref("map_state", spare.id))
    )
    (row,) = states(ai, feature.id)
    assert (row["id"], row["effective_date"]) == (linked.id, 12.5)
    assert "event_binding" not in row and row["geometry"] == box(0.6, 0.6)
    done = ai.dump()
    ai.step(command, "undo")
    assert ai.dump() == before
    ai.step(command, "redo")
    assert ai.dump() == done


def test_point_features_have_no_dated_states(ai):
    marker = realm(ai, kind="point")
    failure = ai.refused(
        dict(treaty(ai, lore_date=1.0), feature=ai.states_ref(marker.id))
    )
    assert failure.reason_code == "GEOMETRY_TYPE"


# Maps and layers


def exported(ai):
    """List the pictures that an exported copy of the world contains."""
    import zipfile

    from src.services.world_transfer import export_world

    archive = ai.root / "copy.krakenworld"
    archive.unlink(missing_ok=True)
    manifest = dict(id="w", name="Demo", db_filename="world.kraken")
    world = dict(path=str(ai.root), manifest=manifest)
    export_world(ai.db.require_connection(), world, archive, lambda: False)
    with zipfile.ZipFile(archive) as package:
        # Undone files stay in the history folder, as after any undo in Kraken.
        return {
            name
            for name in package.namelist()
            if name.startswith("assets/") and "/.history/" not in name
        }


def new_map(token, **fields):
    return dict(
        operation="create_map",
        temp_id="map",
        name="Söuth",
        staged_image_id=token,
        **fields,
    )


def test_map_from_a_picture_chosen_in_the_picker(ai, tmp_path):
    """The only route for a picture the assistant cannot save as a file."""
    data = picture()
    path = tmp_path / "generated.png"
    path.write_bytes(data)
    who = ("client", "sid", 1)
    media = ai.auth.media
    job = media.request(who, "request_image_selection", dict(purpose=MAP))
    media.start(job["import_id"], [path])

    def status():
        return media.request(who, "get_image_import_status", job)

    deadline = time.monotonic() + 30
    while status()["state"] == "processing" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert status()["state"] == "ready"
    _, ids, _ = ai.commit(new_map(status()["images"][0]["staged_image_id"]))
    saved = ai.db.get_map(ids["map"])
    assert (ai.root / saved.image_path).read_bytes() == data


@pytest.mark.parametrize(
    ("form", "suffix"), [("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp")]
)
def test_map_from_an_unchanged_image(ai, form, suffix):
    data = picture(form)
    before = ai.dump()
    command, ids, result = ai.commit(
        new_map(ai.stage(data)),
        dict(
            operation="create_map_layer",
            temp_id="l",
            map=dict(temp_id="map"),
            name="Realms",
        ),
        dict(operation="create_entity", temp_id="a", name="A", type="T"),
        draw(
            ai,
            dict(kind="entity", temp_id="a"),
            map=dict(temp_id="map"),
            layer=dict(temp_id="l"),
        ),
    )
    item = ai.db.get_map(ids["map"])
    assert item.image_path.endswith(suffix)
    assert (ai.root / item.image_path).read_bytes() == data
    layer = next(n for n, _ in walk(item.layers) if n.id == ids["l"])
    assert [child.id for child in layer.children] == [ids["a"]]
    assert not list((ai.root / ".mcp-recovery").iterdir())
    assert exported(ai) == {"assets/maps/coast.png", item.image_path}
    done = ai.dump()
    ai.step(command, "undo")
    assert ai.dump() == before
    assert exported(ai) == {"assets/maps/coast.png"}
    ai.restart()
    ai.step(ai.recorded("redo"), "redo")
    assert ai.dump() == done
    ai.restart()
    assert ai.dump() == done


def test_reviewed_map_keeps_its_image_until_decided(ai):
    data = picture()
    token = ai.stage(data)
    ai.task.dispatch(ai.request([new_map(token)], "propose", "p"))
    ai.restart()
    row = ai.native("list", "p")["rows"][0]
    assert row["maps"]["changes"][0]["background"] == token
    assert list(ai.native("preview", "p")["previews"]) == [token]
    ai.native("apply", "p")
    _, result = ai.run()
    item = ai.db.get_map(result.data["receipt"]["ids"]["map"])
    assert (ai.root / item.image_path).read_bytes() == data
    assert (
        not ai.db.require_connection()
        .execute("SELECT COUNT(*) FROM mcp_media")
        .fetchone()[0]
    )


def test_failed_map_leaves_no_image_and_keeps_the_staged_one(ai, monkeypatch):
    token = ai.stage()
    before = ai.dump()
    ops = [
        new_map(token),
        dict(
            operation="create_map_layer",
            temp_id="l",
            map=dict(temp_id="map"),
            name="L",
        ),
    ]
    from src.commands.layer_commands import UpdateLayerTreeCommand

    with monkeypatch.context() as patch:

        def fail(self, db):
            raise OSError("disk")

        patch.setattr(UpdateLayerTreeCommand, "execute", fail)
        ai.task.dispatch(ai.request(ops))
        try:
            _, result = ai.run()
            assert not result.success
        except (OSError, ValueError):
            pass
    assert ai.dump() == before
    assert not [
        path
        for path in ai.root.rglob("*")
        if path.is_file()
        and path.suffix in (".png", ".map")
        and path.name != "coast.png"
    ]
    ai.commit(*ops)


def test_interrupted_map_image_is_removed_on_start(ai, monkeypatch):
    """The program ended after the image was written, before the map was saved."""
    from src.services.mcp_map_images import record_publication

    data = picture()
    before = ai.dump()
    monkeypatch.setattr("src.services.mcp_map_images.after_command", lambda *_: None)
    for name in ("lost", "coast"):
        path = f"assets/maps/{name}.png"
        record_publication(ai.root, name, path, data)
        (ai.root / path).write_bytes(data)
    ai.restart()
    # The second record names a file that a saved map uses.
    assert ai.dump() == before
    assert not list((ai.root / ".mcp-recovery").iterdir())


def test_image_purposes_stay_separate(ai):
    failure = ai.refused(new_map(ai.stage(purpose=GALLERY)))
    assert failure.code in ("CONFLICT", "NOT_FOUND", "INVALID_ARGUMENT")


def test_layer_changes(ai):
    feature = realm(ai)
    item = ai.db.get_map("m")
    root = item.layers
    group = MapLayerNode("Politics", "group", id="g", mutually_exclusive=True)
    group.children = [
        MapLayerNode("One", "group", id="one"),
        MapLayerNode("Two", "group", id="two", visible=False),
    ]
    root.children.insert(0, group)
    ai.db.insert_map(item)
    before = ai.dump()
    ref = ai.layers_ref()
    command, _, _ = ai.commit(
        dict(operation="update_map_layer", id="two", map=ref, visible=True),
        dict(operation="update_map_layer", id="g", map=ref, name="States", opacity=0.5),
        dict(
            operation="update_map_layer",
            id=feature.object_id,
            map=ref,
            parent=dict(id="two"),
        ),
    )
    nodes = {n.id: n for n, _ in walk(ai.db.get_map("m").layers)}
    assert nodes["two"].visible and not nodes["one"].visible
    assert (nodes["g"].name, nodes["g"].opacity) == ("States", 0.5)
    assert [n.id for n in nodes["two"].children] == [feature.object_id]
    ai.step(command, "undo")
    assert ai.dump() == before


@pytest.mark.parametrize(
    ("target", "change", "reason"),
    [
        ("root", dict(name="X"), "LAYER_PROTECTED"),
        ("basemap", dict(index=0), "LAYER_PROTECTED"),
        ("g", dict(parent=dict(id="one")), "INVALID_REFERENCE"),
        ("g", dict(parent=dict(id="none")), "MISSING_LAYER"),
        ("none", dict(name="X"), "MISSING_LAYER"),
        ("g", dict(opacity=2), "INVALID_OPERATION"),
        ("g", dict(locked=True), "INVALID_OPERATION"),
        ("feature", dict(name="X"), "LAYER_PROTECTED"),
        ("g", dict(parent=dict(id="basemap")), "LAYER_NOT_GROUP"),
        ("shut", dict(name="X"), "FEATURE_LOCKED"),
    ],
)
def test_refused_layer_changes(ai, target, change, reason):
    feature = realm(ai)
    item = ai.db.get_map("m")
    group = MapLayerNode("Politics", "group", id="g")
    group.children = [MapLayerNode("One", "group", id="one")]
    item.layers.children.insert(0, group)
    item.layers.children.insert(
        0, MapLayerNode("Shut", "group", id="shut", locked=True)
    )
    ai.db.insert_map(item)
    base = next(n for n, _ in walk(item.layers) if n.layer_type == "basemap").id
    ids = dict(root=item.layers.id, basemap=base, feature=feature.object_id)
    parent = change.get("parent")
    if parent:
        change = dict(change, parent=dict(id=ids.get(parent["id"], parent["id"])))
    failure = ai.refused(
        dict(
            operation="update_map_layer",
            id=ids.get(target, target),
            map=ai.layers_ref(),
            **change,
        )
    )
    assert failure.reason_code == reason


def test_published_schema_accepts_what_the_planner_accepts(ai):
    import jsonschema

    from src.integrations.mcp.changeset_schema import _CHANGESET

    feature = realm(ai)
    event = Event("Treaty", 10.0)
    ai.db.insert_event(event)
    ops = [
        new_map(ai.stage()),
        dict(
            operation="create_map_layer",
            temp_id="l",
            map=dict(temp_id="map"),
            name="L",
            opacity=0.5,
        ),
        draw(
            ai,
            ai.owner("entity", feature.object_id),
            map=dict(temp_id="map"),
            layer=dict(temp_id="l"),
        ),
        dict(
            operation="update_map_feature",
            **ai.ref("map_feature", feature.id),
            geometry={"outer": box(0.1, 0.1, 0.4), "holes": [box(0.2, 0.2, 0.1)]},
        ),
        dict(
            treaty(ai, event=ai.ref("event", event.id), endpoint="start"),
            feature=ai.states_ref(feature.id),
        ),
    ]
    request = ai.request(ops)
    changeset = request["arguments"]["changeset"]
    jsonschema.validate(changeset, _CHANGESET)
    ai.task.dispatch(request)
    assert ai.run()[1].success
    ops[1]["locked"] = True
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(changeset, _CHANGESET)


@pytest.mark.parametrize(
    ("draft", "strokes", "blocked"),
    [
        ([], False, False),
        ([{"map_id": "other"}], False, False),
        ([{"map_id": "m"}], False, True),
        # Work that does not say where it belongs counts as overlapping.
        ([{"label": "Neighbor"}], False, True),
        ([], True, True),
    ],
)
def test_unsaved_map_work_blocks_only_map_changes(draft, strokes, blocked):
    from types import SimpleNamespace

    from src.app.mcp_composition import map_draft_blocks

    window = SimpleNamespace(
        map_handler=SimpleNamespace(has_pending_raster_strokes=lambda: strokes),
        map_widget=SimpleNamespace(
            view=SimpleNamespace(
                has_active_raster_gesture=lambda: False,
                has_active_marker_drag=lambda: False,
            )
        ),
        app_coordinator=SimpleNamespace(
            map_edits=SimpleNamespace(drafts=lambda: draft)
        ),
    )
    assert map_draft_blocks(window, ["map:m", "entity"]) is blocked
    assert not map_draft_blocks(window, ["entity"])
