"""Layer upkeep during a marker refresh must not touch undo history (KRT-307)."""

from functools import partial
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QColor, QImage

from src.app.command_coordinator import CommandCoordinator
from src.app.map_handler import MapHandler
from src.commands.base_command import BaseCommand, CommandResult
from src.commands.layer_commands import (
    SyncFeatureLayersCommand,
    UpdateLayerTreeCommand,
)
from src.core.entities import Entity
from src.core.map import Map, MapLayerNode
from src.core.marker import Marker
from src.gui.widgets.map_widget import MapWidget

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def screen(qtbot):
    """Real map widget, handler and history, with commands reported as saved."""
    widget = MapWidget()
    qtbot.addWidget(widget)
    widget.get_selected_map_id = lambda: "map"
    widget.map_selector.addItem("Map", "map")
    handler = MapHandler(
        map_widget=widget,
        worker=MagicMock(),
        db_path_accessor=lambda: "world.kraken",
        navigation_set_selection=MagicMock(),
    )
    handler.load_raster_layers = MagicMock()
    history = CommandCoordinator(MagicMock())
    sent: list[BaseCommand] = []

    def saved(command: BaseCommand) -> None:
        sent.append(command)
        history.on_command_result(
            CommandResult(
                success=True,
                message="",
                command_name=type(command).__name__,
                data={"command": command},
            )
        )

    handler.command_requested.connect(saved)
    widget.layer_tree_changed.connect(handler.on_layer_tree_changed)
    widget.rebuild_layer_model()
    return widget, handler, history, sent


def marker(object_id: str) -> dict:
    """Return one processed point marker."""
    return {
        "id": f"row-{object_id}",
        "object_id": object_id,
        "object_type": "entity",
        "label": object_id,
        "x": 0.5,
        "y": 0.5,
        "color": None,
        "feature_type": "point",
    }


def test_refresh_after_undo_keeps_redo(screen) -> None:
    """A feature removed by undo must not record a new step or clear redo."""
    widget, handler, history, sent = screen
    handler.on_markers_ready("map", [marker("volcano")])
    undone = MagicMock()
    history.redo_stack.append(undone)

    handler.on_markers_ready("map", [])

    assert history.redo_stack == [undone]
    assert history.undo_stack == []
    assert isinstance(sent[-1], SyncFeatureLayersCommand)


@pytest.mark.parametrize("same_map", [True, False])
def test_refresh_asks_for_rows_instead_of_saving_the_view(screen, same_map) -> None:
    """Both refresh paths leave the saved tree to the worker."""
    widget, handler, history, sent = screen
    if same_map:
        handler.on_markers_ready("map", [])

    handler.on_markers_ready("map", [marker("volcano")])

    assert history.undo_stack == []
    assert [type(command) for command in sent] == [SyncFeatureLayersCommand]


def test_unchanged_features_ask_for_nothing(screen) -> None:
    """A repeated refresh must not keep syncing and reloading."""
    widget, handler, history, sent = screen
    handler.on_markers_ready("map", [marker("volcano")])
    sent.clear()

    handler.on_markers_ready("map", [marker("volcano")])

    assert sent == []


def test_sync_changes_only_feature_rows(db_service) -> None:
    """Placement, settings and other rows survive the sync."""
    kept = MapLayerNode(name="city", layer_type="marker", id="city", visible=False)
    ghost = MapLayerNode(name="gone", layer_type="region", id="gone")
    raster = MapLayerNode(name="Rain", layer_type="raster", id="rain")
    tree = MapLayerNode(
        name="Root",
        children=[MapLayerNode(name="Fire", id="fire", children=[kept, ghost, raster])],
    )
    db_service.insert_map(
        Map("Map", "map.png", id="map", attributes={"layers": tree.to_dict()})
    )
    for name in ("city", "volcano"):
        db_service.insert_marker(
            Marker("map", name, "entity", 0.5, 0.5, label=name, id=f"row-{name}")
        )

    assert SyncFeatureLayersCommand("map").execute(db_service).success

    fire, default = db_service.get_map("map").layers.children
    assert [(n.id, n.visible) for n in fire.children] == [
        ("city", False),
        ("rain", True),
    ]
    assert default.name == "Default"
    assert [n.id for n in default.children] == ["volcano"]


def test_sync_keeps_old_rows_and_uses_current_names(db_service) -> None:
    """A row keyed by feature ID keeps its settings; new rows are named."""
    old = MapLayerNode(name="city", layer_type="marker", id="row-city", visible=False)
    tree = MapLayerNode(name="Root", children=[old])
    db_service.insert_map(
        Map("Map", "map.png", id="map", attributes={"layers": tree.to_dict()})
    )
    db_service.insert_entity(Entity(id="volcano", name="Volcano", type="place"))
    for name in ("city", "volcano"):
        db_service.insert_marker(
            Marker("map", name, "entity", 0.5, 0.5, id=f"row-{name}")
        )

    assert SyncFeatureLayersCommand("map").execute(db_service).success

    city, default, *_ = db_service.get_map("map").layers.children
    assert (city.id, city.visible) == ("city", False)
    assert [n.name for n in default.children] == ["Volcano"]


def test_sync_keeps_one_row_when_old_and_new_rows_exist(db_service) -> None:
    """The row the panel shows wins over the one keyed by feature ID."""
    old = MapLayerNode(name="old", layer_type="marker", id="row-city", visible=False)
    new = MapLayerNode(name="new", layer_type="marker", id="city")
    group = MapLayerNode(name="Group", children=[new])
    tree = MapLayerNode(name="Root", children=[old, group])
    db_service.insert_map(
        Map("Map", "map.png", id="map", attributes={"layers": tree.to_dict()})
    )
    db_service.insert_marker(Marker("map", "city", "entity", 0.5, 0.5, id="row-city"))

    assert SyncFeatureLayersCommand("map").execute(db_service).success

    (kept,) = db_service.get_map("map").layers.children
    assert [(n.id, n.name, n.visible) for n in kept.children] == [("city", "new", True)]


def test_sync_repairs_repeated_rows(db_service) -> None:
    """Two saved rows for one feature become the first one."""
    rows = [
        MapLayerNode(name="first", layer_type="marker", id="city", visible=False),
        MapLayerNode(name="second", layer_type="marker", id="city"),
    ]
    tree = MapLayerNode(name="Root", children=rows)
    db_service.insert_map(
        Map("Map", "map.png", id="map", attributes={"layers": tree.to_dict()})
    )
    db_service.insert_marker(Marker("map", "city", "entity", 0.5, 0.5, id="row-city"))

    assert SyncFeatureLayersCommand("map").execute(db_service).success

    (kept,) = db_service.get_map("map").layers.children
    assert (kept.name, kept.visible) == ("first", False)


def test_sync_keeps_a_row_whose_feature_shares_its_object_id(db_service) -> None:
    """Such a row is already keyed correctly and keeps its settings."""
    row = MapLayerNode(name="city", layer_type="marker", id="city", visible=False)
    db_service.insert_map(
        Map(
            "Map",
            "map.png",
            id="map",
            attributes={"layers": MapLayerNode(name="Root", children=[row]).to_dict()},
        )
    )
    db_service.insert_marker(Marker("map", "city", "entity", 0.5, 0.5, id="city"))

    assert SyncFeatureLayersCommand("map").execute(db_service).success

    (kept,) = db_service.get_map("map").layers.children
    assert (kept.id, kept.visible) == ("city", False)


def test_sync_of_a_removed_map_is_not_an_error(db_service) -> None:
    """Undo can remove the open map before its last marker refresh."""
    assert SyncFeatureLayersCommand("gone").execute(db_service).success


def test_layer_edit_after_refresh_is_still_undoable(screen) -> None:
    """The background rule must end with the refresh."""
    widget, handler, history, sent = screen
    handler.on_markers_ready("map", [marker("volcano")])
    model = widget.get_layer_model()

    model.set_node_visible(model.find_node_by_id("volcano"), False)

    assert [type(command) for command in history.undo_stack] == [UpdateLayerTreeCommand]


def test_loading_markers_applies_layer_state_once(screen, tmp_path) -> None:
    """One pass per marker made loading a map quadratic."""
    widget, handler, _history, _sent = screen
    ids = [f"e{i}" for i in range(30)]
    rows = [MapLayerNode(id=key, name=key, layer_type="marker") for key in ids]
    rows[0].visible = False
    rows[1].locked = True
    widget._maps_data = [
        Map(
            id="map",
            name="Map",
            image_path="map.png",
            layers=MapLayerNode(name="Root", layer_type="group", children=rows),
        )
    ]
    view = widget.view
    image = QImage(64, 48, QImage.Format.Format_RGB32)
    image.fill(QColor("teal"))
    assert image.save(str(tmp_path / "map.png"))
    view.load_map(str(tmp_path / "map.png"))
    passes: list[None] = []
    view.effective_visibility_changed.connect(lambda: passes.append(None))

    handler._full_marker_rebuild("map", [marker(key) for key in ids])

    # Two passes for the rebuilt layer model and one after all the markers.
    assert len(passes) == 3
    assert len(view.markers) == len(ids)
    assert not view.markers["e0"].isVisible()
    assert view.markers["e2"].isVisible()
    assert view.markers["e1"].is_locked


def test_repeated_saved_rows_request_a_repair():
    rows = [MapLayerNode(id="a", name="A", layer_type="marker") for _ in range(2)]
    root = MapLayerNode(id="root", name="Root", layer_type="group", children=rows)
    handler = MagicMock()
    handler._requested_rows = None
    handler._map_widget.maps_data = [SimpleNamespace(id="map", layers=root)]
    handler._saved_feature_rows = partial(MapHandler._saved_feature_rows, handler)

    assert MapHandler._rows_need_sync(handler, "map", {"a"})
