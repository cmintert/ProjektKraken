"""Layer upkeep during a marker refresh must not touch undo history (KRT-307)."""

from unittest.mock import MagicMock

import pytest

from src.app.command_coordinator import CommandCoordinator
from src.app.map_handler import MapHandler
from src.commands.base_command import BaseCommand, CommandResult
from src.commands.layer_commands import UpdateLayerTreeCommand
from src.gui.widgets.map_widget import MapWidget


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


def stored_names(command: BaseCommand) -> list[str]:
    """List the feature names in the tree a layer command saves."""
    default = command.layer_tree_dict["children"][0]
    return [node["name"] for node in default["children"]]


def test_refresh_after_undo_keeps_redo(screen) -> None:
    """A feature removed by undo must not record a new step or clear redo."""
    widget, handler, history, sent = screen
    handler.on_markers_ready("map", [marker("volcano")])
    undone = MagicMock()
    history.redo_stack.append(undone)

    handler.on_markers_ready("map", [])

    assert history.redo_stack == [undone]
    assert history.undo_stack == []
    assert stored_names(sent[-1]) == []


@pytest.mark.parametrize("same_map", [True, False])
def test_refresh_saves_new_feature_without_a_step(screen, same_map) -> None:
    """Both refresh paths save the added layer outside the undo history."""
    widget, handler, history, sent = screen
    if same_map:
        handler.on_markers_ready("map", [])

    handler.on_markers_ready("map", [marker("volcano")])

    assert history.undo_stack == []
    assert stored_names(sent[-1]) == ["volcano"]


def test_layer_edit_after_refresh_is_still_undoable(screen) -> None:
    """The background rule must end with the refresh."""
    widget, handler, history, sent = screen
    handler.on_markers_ready("map", [marker("volcano")])
    model = widget.get_layer_model()

    model.set_node_visible(model.find_node_by_id("volcano"), False)

    assert [type(command) for command in history.undo_stack] == [UpdateLayerTreeCommand]
