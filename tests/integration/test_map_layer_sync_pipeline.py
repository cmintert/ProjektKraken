"""Panel and saved layer tree must agree through the real worker (KRT-307)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Q_ARG, Qt, QThread
from PySide6.QtGui import QImage

from src.app.command_coordinator import CommandCoordinator
from src.app.data_handler import DataHandler
from src.app.map_handler import MapHandler
from src.app.mcp_composition import _connect_map_refresh
from src.app.qt_invocation import invoke_queued
from src.commands.layer_commands import UpdateLayerTreeCommand
from src.commands.marker_commands import CreateMarkerCommand
from src.commands.mcp_changes import McpChangesCommand, StrictChanges
from src.commands.registry import get_command_types
from src.core.entities import Entity
from src.core.map import Map, MapLayerNode
from src.gui.widgets.map_widget import MapWidget
from src.services.db_service import DatabaseService
from src.services.worker import DatabaseWorker

QUEUED = Qt.ConnectionType.QueuedConnection
# The worker is driven across threads, so Qt invocation must not be mocked.
pytestmark = pytest.mark.real_qt_invoke


class Session:
    """One application run over a saved world, wired as the app wires it."""

    def __init__(self, qtbot, path: str) -> None:
        self.qtbot, self.path = qtbot, path
        self.widget = MapWidget()
        qtbot.addWidget(self.widget)
        self.thread = QThread()
        self.worker = worker = DatabaseWorker(path, get_command_types())
        worker.moveToThread(self.thread)
        self.handler = handler = MapHandler(
            map_widget=self.widget,
            worker=worker,
            db_path_accessor=lambda: path,
            navigation_set_selection=MagicMock(),
        )
        self.data = data = DataHandler()
        self.history = history = CommandCoordinator(SimpleNamespace(current_world=None))
        self.finished: list[str] = []

        worker.entities_loaded.connect(data.on_entities_loaded, QUEUED)
        worker.events_loaded.connect(data.on_events_loaded, QUEUED)
        worker.maps_loaded.connect(data.on_maps_loaded, QUEUED)
        worker.markers_loaded.connect(data.on_markers_loaded, QUEUED)
        worker.command_finished.connect(data.on_command_finished, QUEUED)
        worker.command_finished.connect(history.on_command_result, QUEUED)
        worker.command_finished.connect(self._finished, QUEUED)
        worker.history_loaded.connect(history.load_history_payloads, QUEUED)
        _connect_map_refresh(SimpleNamespace(worker=worker, data_handler=data))
        history.command_requested.connect(worker.run_command, QUEUED)
        history.undo_requested.connect(worker.run_undo, QUEUED)
        history.redo_requested.connect(worker.run_redo, QUEUED)
        handler.command_requested.connect(history.execute_command)
        data.maps_ready.connect(handler.on_maps_ready)
        data.markers_ready.connect(handler.on_markers_ready)
        data.reload_maps.connect(handler.load_maps)
        data.reload_markers.connect(handler.reload_markers)
        data.reload_markers_for_current_map.connect(
            handler.reload_markers_for_current_map
        )
        data.reload_events.connect(lambda: invoke_queued(worker, "load_events"))
        data.reload_entities.connect(lambda: invoke_queued(worker, "load_entities"))
        self.widget.map_selected.connect(handler.on_map_selected)
        self.widget.layer_tree_changed.connect(handler.on_layer_tree_changed)

        ready: list[bool] = []
        worker.initialized.connect(ready.append, QUEUED)
        self.thread.started.connect(worker.initialize_db)
        self.thread.start()
        qtbot.waitUntil(lambda: ready == [True])
        invoke_queued(worker, "initialize_history", Q_ARG(str, "world"))
        invoke_queued(worker, "load_events")
        invoke_queued(worker, "load_entities")
        handler.load_maps()
        self.settle()
        self.widget.select_map("m1")
        self.settle()

    def _finished(self, result) -> None:
        assert result.success, result.message
        self.finished.append(result.command_name)

    def settle(self) -> None:
        self.qtbot.wait(400)

    def run(self, command) -> None:
        self.history.execute_command(command)
        self.settle()

    def step(self, action: str) -> None:
        getattr(self.history, action)()
        self.settle()

    def switch_away_and_back(self) -> None:
        for map_id in ("m2", "m1"):
            self.widget.select_map(map_id)
            self.settle()

    def saved(self) -> dict:
        db = DatabaseService(self.path)
        db.connect()
        try:
            return groups(db.get_map("m1").layers)
        finally:
            db.close()

    def shown(self) -> dict:
        return groups(self.widget.get_layer_model().root)

    def stop(self) -> None:
        invoke_queued(self.worker, "cleanup")
        self.qtbot.wait(100)
        self.thread.quit()
        self.thread.wait()


def groups(root: MapLayerNode) -> dict:
    """Return the feature names of each group of a layer tree."""
    return {
        node.name: sorted(child.name for child in node.children)
        for node in root.children
        if node.layer_type == "group"
    }


def layer_tree() -> MapLayerNode:
    return MapLayerNode(
        name="Root",
        children=[
            MapLayerNode(name="Fire", id="fire"),
            MapLayerNode(name="Default", id="default"),
        ],
    )


def marker(name: str) -> CreateMarkerCommand:
    return CreateMarkerCommand(
        dict(
            map_id="m1", object_id=name, object_type="entity", x=0.5, y=0.5, label=name
        )
    )


def moved_to_fire() -> MapLayerNode:
    tree = layer_tree()
    node = MapLayerNode(name="volcano", layer_type="marker", id="volcano")
    next(child for child in tree.children if child.name == "Fire").children = [node]
    return tree


def assistant_layer_with_marker() -> McpChangesCommand:
    tree = layer_tree()
    node = MapLayerNode(name="volcano", layer_type="marker", id="volcano")
    tree.children[0:0] = [MapLayerNode(name="New", id="new", children=[node])]
    default = next(child for child in tree.children if child.name == "Default")
    default.children.append(MapLayerNode(name="city", layer_type="marker", id="city"))
    command = McpChangesCommand("batch")
    command.effect = StrictChanges(
        [marker("volcano"), UpdateLayerTreeCommand("m1", tree.to_dict())], "batch"
    )
    return command


@pytest.fixture
def open_world(qtbot, tmp_path):
    path = str(tmp_path / "world.kraken")
    db = DatabaseService(path)
    db.connect()
    image = QImage(64, 64, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.gray)
    assert image.save(str(tmp_path / "map.png"))
    for name in ("volcano", "city"):
        db.insert_entity(Entity(id=name, name=name, type="place"))
    for map_id in ("m1", "m2"):
        tree = layer_tree()
        db.insert_map(
            Map(map_id, "map.png", id=map_id, attributes={"layers": tree.to_dict()})
        )
    db.close()
    sessions: list[Session] = []

    def start() -> Session:
        sessions.append(Session(qtbot, path))
        return sessions[-1]

    yield start
    for session in sessions:
        if session.thread.isRunning():
            session.stop()


def agree(session: Session, **expected: list[str]) -> None:
    def check() -> None:
        assert session.shown() == expected
        assert session.saved() == expected

    # The panel can update before the worker has written the rows.
    session.qtbot.waitUntil(check, timeout=5000)


def test_new_marker_through_undo_redo_and_restart(open_world):
    session = open_world()
    empty = dict(Fire=[], Default=[])
    created = dict(Fire=[], Default=["volcano"])

    session.run(marker("volcano"))
    agree(session, **created)
    session.step("undo")
    agree(session, **empty)
    session.step("redo")
    agree(session, **created)
    assert not session.history.can_redo()
    session.switch_away_and_back()
    agree(session, **created)

    session.stop()
    again = open_world()
    agree(again, **created)
    again.step("undo")
    agree(again, **empty)
    again.step("redo")
    agree(again, **created)


def test_deleting_a_marker_is_one_undo_step(open_world):
    session = open_world()
    session.run(marker("volcano"))
    session.run(UpdateLayerTreeCommand("m1", moved_to_fire().to_dict()))
    placed = dict(Fire=["volcano"], Default=[])
    gone = dict(Fire=[], Default=[])
    agree(session, **placed)
    steps = len(session.history.undo_stack)

    session.handler.delete_marker("volcano")
    session.settle()
    agree(session, **gone)
    assert len(session.history.undo_stack) == steps + 1
    session.step("undo")
    agree(session, **placed)
    session.step("redo")
    agree(session, **gone)

    session.stop()
    again = open_world()
    agree(again, **gone)
    again.step("undo")
    agree(again, **placed)


def test_an_early_layer_edit_cannot_leave_a_marker_without_a_row(open_world):
    session = open_world()
    session.run(marker("volcano"))
    # An edit made before the panel had the new row saves a tree without it.
    session.run(UpdateLayerTreeCommand("m1", layer_tree().to_dict()))
    agree(session, Fire=[], Default=["volcano"])
    session.step("undo")
    agree(session, Fire=[], Default=["volcano"])


def test_assistant_layer_is_not_overwritten_by_the_refresh(open_world):
    session = open_world()
    session.run(marker("city"))
    before = dict(Fire=[], Default=["city"])
    after = dict(New=["volcano"], Fire=[], Default=["city"])

    session.run(assistant_layer_with_marker())
    agree(session, **after)
    session.step("undo")
    agree(session, **before)
    session.step("redo")
    agree(session, **after)

    session.stop()
    agree(open_world(), **after)
