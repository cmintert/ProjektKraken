"""Assistant map changes appear in a real window, also after undo and redo."""

import os
import subprocess
import sys

_SCRIPT = r"""
import io, sys, time, traceback
from pathlib import Path
from PySide6 import QtCore

root = Path(sys.argv[1])
Native = QtCore.QSettings
class IsolatedSettings(Native):
    def __init__(self, *args, **kwargs):
        super().__init__(str(root / "settings.ini"), Native.Format.IniFormat)
QtCore.QSettings = IsolatedSettings

from PIL import Image
from PySide6.QtWidgets import QApplication
from src.app import entry, main_window
from src.core.mcp_access import AUTHORING_GROUPS
from src.services.mcp_media import MAP, Job, map_background
from src.services.mcp_session import McpSession

def box(x, y, size=0.2):
    return [dict(x=x, y=y), dict(x=x + size, y=y),
            dict(x=x + size, y=y + size), dict(x=x, y=y + size)]

def wait(condition, what):
    end = time.monotonic() + 8
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("Timed out: " + what)
        QApplication.processEvents()
        time.sleep(0.005)

def scenario(window):
    mcp = window.app_coordinator.mcp
    world = mcp._context()
    session = McpSession(world, lambda _: None, ("maps",), "direct", AUTHORING_GROUPS)
    session.authority.admit("client", "sid")
    session.expired = lambda _: False
    answers = []
    session.complete = answers.append
    mcp._session = session
    data = io.BytesIO()
    Image.new("RGB", (300, 200), "teal").save(data, "PNG")
    job = Job(("client", "sid", 1), "ready", purpose=MAP)
    job.images = dict(token=map_background(data.getvalue()))
    session.authority.media.jobs["job"] = job

    def ask(tool, **arguments):
        session.authority.sessions["sid"].last_call = 0
        answers.clear()
        mcp.authoring.emit(dict(
            world, request_id=str(time.monotonic()), generation=session.generation,
            client="client", sid="sid", epoch=1, tool=tool, arguments=arguments,
            deadline=time.monotonic() + 10, creation_tags=[],
        ))
        wait(lambda: answers, tool)
        return answers[0]["result"]

    def commit(key, *ops):
        return ask("submit_changeset", mode="commit", changeset=dict(
            version=1, world_id=world["world_id"], title=key, idempotency_key=key,
            operations=list(ops)))

    widget = window.map_widget
    commands = window.command_coordinator
    view = widget.view
    first = commit(
        "first",
        dict(operation="create_entity", temp_id="land", name="Land", type="Realm"),
        dict(operation="create_map", temp_id="map", name="Coast",
             staged_image_id="token"),
        dict(operation="create_map_layer", temp_id="layer", map=dict(temp_id="map"),
             name="Realms"),
        dict(operation="create_map_feature", temp_id="region",
             map=dict(temp_id="map"), object=dict(kind="entity", temp_id="land"),
             feature_type="region", geometry=box(0.1, 0.1),
             layer=dict(temp_id="layer")),
    )
    assert first["status"] == "OK", first
    ids = first["data"]["ids"]
    revisions = {row["kind"]: row for row in first["data"]["objects"]}
    wait(lambda: any(m.id == ids["map"] for m in widget.maps_data), "new map")
    widget.select_map(ids["map"])
    window.map_handler.on_map_selected(ids["map"])
    wait(lambda: ids["land"] in view.feature_items, "new region")
    names = lambda: [n["name"] for n in
                     widget.get_layer_model().root.to_dict()["children"]]
    wait(lambda: "Realms" in names(), "new layer")

    region = view.feature_items[ids["land"]]
    shown = lambda: view.feature_items[ids["land"]].sceneBoundingRect().center().x()
    start = shown()
    second = commit(
        "second",
        dict(operation="update_map_feature", id=ids["region"], label="Moved",
             expected_revision=revisions["map_feature"]["expected_revision"],
             geometry=box(0.6, 0.6)),
    )
    assert second["status"] == "OK", second
    wait(lambda: abs(shown() - start) > 50, "corrected region")

    def settled(action):
        action()
        wait(lambda: not commands.history_operation_pending, "history")

    settled(commands.undo)
    wait(lambda: abs(shown() - start) < 1, "region after undo")
    settled(commands.redo)
    wait(lambda: abs(shown() - start) > 50, "region after redo")
    settled(commands.undo)
    wait(lambda: abs(shown() - start) < 1, "region after second undo")

    # An open shape edit on this map blocks an assistant's change to it.
    real = window.app_coordinator.map_edits.drafts
    window.app_coordinator.map_edits.drafts = lambda: [dict(map_id=ids["map"])]
    blocked = commit(
        "blocked",
        dict(operation="update_map_feature", id=ids["region"], label="Moved",
             expected_revision=revisions["map_feature"]["expected_revision"]),
    )
    assert blocked["reason_code"] == "RESOLVE_LOCAL_DRAFT_OR_PENDING_COMMAND", blocked
    window.app_coordinator.map_edits.drafts = real

    # A real edit session on the map reaches the worker's final check.
    drafts = mcp.author_task.drafts
    version = drafts.version()
    window.app_coordinator.feature_geometry.start_edit_at_playhead(ids["land"])
    wait(lambda: drafts.changes.get("map:" + ids["map"], 0) > version, "edit start")
    window.app_coordinator.feature_geometry.cancel_edit()

    settled(commands.undo)
    wait(lambda: not widget.maps_data, "no map after undo")
    print("SCENARIO PASSED")

Real = main_window.MainWindow
class ScenarioWindow(Real):
    def __init__(self):
        super().__init__()
        self.startup_completed.connect(
            lambda _: QtCore.QTimer.singleShot(0, self.play))

    def play(self):
        try:
            scenario(self)
        except BaseException:
            traceback.print_exc()
        self.app_coordinator.mcp._session = None
        self.close()

main_window.MainWindow = ScenarioWindow
sys.argv = ["kraken-map-test"]
entry.main()
"""


def test_map_changes_show_and_undo_in_the_window(tmp_path):
    environment = os.environ.copy()
    environment.update(
        QT_QPA_PLATFORM=os.environ.get("KRAKEN_TEST_QPA_PLATFORM", "offscreen"),
        QTWEBENGINE_DISABLE_SANDBOX="1",
        QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox",
        PROJEKTKRAKEN_PERFORMANCE_WORLDS_DIR=str(tmp_path / "worlds"),
        PROJEKTKRAKEN_PERFORMANCE_LOG_DIR=str(tmp_path / "logs"),
    )
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT, str(tmp_path)],
        capture_output=True,
        text=True,
        env=environment,
        timeout=90,
        check=False,
    )
    output = result.stdout + result.stderr
    assert "SCENARIO PASSED" in result.stdout, output[-6000:]
    assert "Traceback" not in result.stderr, output[-6000:]
