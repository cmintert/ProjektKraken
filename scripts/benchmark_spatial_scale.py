"""Measure spatial workloads on disposable worlds, varying one size at a time.

Run from the repository root::

    python -m scripts.benchmark_spatial_scale --report <file.json>

Database work runs on the worker thread in the app, so it counts against the
assistant deadline. View work runs on the interface thread, so it counts against
the freeze limit. View timings without ``--visible`` use the offscreen platform
and do not include presentation on a monitor.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
import platform
import tempfile
import time
import tracemalloc
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PIL import Image
from PySide6.QtWidgets import QApplication

from src.commands.mcp_authoring import AuthoringTask
from src.commands.mcp_changes import McpChangesCommand
from src.commands.registry import get_command_types
from src.core.entities import Entity
from src.core.feature_geometry_state import (
    FeatureGeometryState,
    resolve_feature_geometry,
    validate_feature_geometry,
)
from src.core.map import Map
from src.core.map_layer_tree import feature_node, new_layer_tree
from src.core.marker import MapFeature
from src.core.mcp_access import AUTHORING_GROUPS, MAX_REQUEST_BYTES, McpFailure
from src.gui.widgets.map_widget import MapWidget
from src.services.command_execution import execute_with_history
from src.services.db_service import DatabaseService
from src.services.history_service import HistoryService
from src.services.mcp_authority import Authority
from src.services.mcp_baselines import baseline

logger = logging.getLogger(__name__)

VERTICES = (100, 1_000, 5_000, 10_000)
PARTS = (1, 10, 100, 500)
HOLES = (0, 10, 100, 500)
FEATURES = (100, 500, 1_000, 2_000)
STATES = (1_000, 10_000, 50_000)
_FEATURES_FOR_STATES = 100

Shape = Any


@contextmanager
def timed(into: dict[str, Any], key: str) -> Iterator[None]:
    """Record elapsed milliseconds under one key."""
    start = time.perf_counter()
    try:
        yield
    finally:
        into[key] = round((time.perf_counter() - start) * 1000, 1)


def circle(cx: float, cy: float, radius: float, count: int) -> list[dict[str, float]]:
    """Return a simple ring with the requested number of vertices."""
    return [
        {
            "x": round(cx + radius * math.cos(2 * math.pi * i / count), 9),
            "y": round(cy + radius * math.sin(2 * math.pi * i / count), 9),
        }
        for i in range(count)
    ]


def parts_shape(count: int) -> Shape:
    """Return separate square parts on a grid."""
    side = math.ceil(math.sqrt(count))
    step = 0.9 / side
    polygons = [
        {
            "outer": circle(
                0.05 + step * (i % side + 0.5),
                0.05 + step * (i // side + 0.5),
                step * 0.3,
                4,
            ),
            "holes": [],
        }
        for i in range(count)
    ]
    if count == 1:
        return polygons[0]["outer"]
    return {"polygons": polygons}


def holes_shape(count: int) -> Shape:
    """Return one square region with holes on a grid."""
    outer = [
        {"x": 0.02, "y": 0.02},
        {"x": 0.98, "y": 0.02},
        {"x": 0.98, "y": 0.98},
        {"x": 0.02, "y": 0.98},
    ]
    if not count:
        return outer
    side = math.ceil(math.sqrt(count))
    step = 0.9 / side
    holes = [
        circle(
            0.05 + step * (i % side + 0.5),
            0.05 + step * (i // side + 0.5),
            step * 0.3,
            4,
        )
        for i in range(count)
    ]
    return {"outer": outer, "holes": holes}


class World:
    """A disposable world with one map, driven as an assistant would drive it."""

    def __init__(self, root: Path) -> None:
        """Create the database, map and a direct-mode assistant."""
        self.root = root
        (root / "assets" / "maps").mkdir(parents=True)
        picture = io.BytesIO()
        Image.new("RGB", (2048, 2048), "teal").save(picture, "PNG")
        self.image = root / "assets" / "maps" / "base.png"
        self.image.write_bytes(picture.getvalue())
        self.auth = Authority()
        self.auth.set_policy("direct", AUTHORING_GROUPS)
        self.auth.set_scopes(("maps",))
        self.auth.admit("client", "sid")
        self.keys = 0
        self.open()
        self.db.insert_map(Map("Scale", "assets/maps/base.png", id="m"))

    def open(self) -> None:
        """Connect to the world and rebuild history, as after a restart."""
        self.db = DatabaseService(str(self.root / "world.kraken"))
        self.db.connect()
        self.history = HistoryService(self.db, "w")
        for name, cls in get_command_types().items():
            self.history.register_command_type(name, cls)
        self.task = AuthoringTask(lambda: self.db, lambda generation: self.auth)
        self.ready: list[dict[str, Any]] = []
        self.task.ready.connect(self.ready.append)

    def feature(self, index: int, geometry: Shape) -> MapFeature:
        """Add one region directly, without history."""
        entity = Entity(f"Realm {index}", "place")
        self.db.insert_entity(entity)
        feature = MapFeature(
            "m", entity.id, "entity", 0.5, 0.5, feature_type="region", label=entity.name
        )
        feature.set_geometry(geometry)
        self.db.insert_marker(feature)
        return feature

    def tree(self, features: list[MapFeature]) -> None:
        """Give every feature its layer row in one write."""
        item = self.db.get_map("m")
        assert item is not None
        item.layers = new_layer_tree()
        item.layers.children[0].children.extend(
            feature_node(feature, feature.label) for feature in features
        )
        self.db.insert_map(item)

    def revision(self, kind: str, key: str) -> str:
        """Return the revision an assistant would send back."""
        return str(baseline(self.db, "w", kind, key)["expected_revision"])

    def submit(self, operation: dict[str, Any]) -> dict[str, Any]:
        """Run one change through planning, history and receipt, and time it."""
        self.keys += 1
        changeset = dict(
            world_id="w",
            title="Scale",
            version=1,
            idempotency_key=f"k{self.keys}",
            operations=[operation],
        )
        result: dict[str, Any] = {"request_bytes": len(json.dumps(changeset))}
        result["fits_request_cap"] = result["request_bytes"] <= MAX_REQUEST_BYTES
        caller = self.auth.sessions["sid"]
        caller.last_call = 0
        request = dict(
            generation="g",
            world_id="w",
            database=str(self.db.db_path),
            client="client",
            sid="sid",
            epoch=caller.epoch,
            deadline=time.monotonic() + 600,
            tool="submit_changeset",
            arguments=dict(mode="commit", changeset=changeset),
        )
        try:
            with timed(result, "assistant_save_ms"):
                self.task.dispatch(request)
                queued = self.ready.pop()
                command = McpChangesCommand(queued["title"])
                command.restore_base_state(queued["base"])
                done = execute_with_history(self.db, self.history, command, "execute")
                if not done.success:
                    raise RuntimeError(done.message)
        except McpFailure as exc:
            result["refused"] = exc.reason_code or exc.code
            return result
        with timed(result, "undo_ms"):
            execute_with_history(self.db, self.history, command, "undo")
        with timed(result, "redo_ms"):
            execute_with_history(self.db, self.history, command, "redo")
        self.db.close()
        with timed(result, "reopen_and_load_history_ms"):
            self.open()
            self.history.load_stacks()
        return result


def shape_row(root: Path, shape: Shape) -> dict[str, Any]:
    """Measure one large shape: validation, save, undo, recovery and view."""
    world = World(root)
    try:
        row: dict[str, Any] = {}
        with timed(row, "validate_ms"):
            validate_feature_geometry("region", shape)
        with timed(row, "native_save_ms"):
            feature = world.feature(0, shape)
        world.tree([feature])
        tracemalloc.start()
        row.update(
            world.submit(
                dict(
                    operation="create_map_state",
                    temp_id="s",
                    feature=dict(
                        id=feature.id,
                        expected_states_revision=world.revision(
                            "map_feature_states", feature.id
                        ),
                    ),
                    geometry=shape,
                    timing=dict(lore_date=10.0),
                )
            )
        )
        row["peak_python_mib"] = round(tracemalloc.get_traced_memory()[1] / 2**20, 1)
        tracemalloc.stop()
        row.update(view_row(world, [world.db.get_marker(feature.id)], {}))
        return row
    finally:
        world.db.close()


def view_row(
    world: World,
    features: list[Any],
    states: dict[str, list[FeatureGeometryState]],
) -> dict[str, Any]:
    """Time the interface-thread work of the whole map widget.

    The layer panel is open, as in the app. Label placement runs shortly after a
    playhead change, so it is timed on its own.
    """
    row: dict[str, Any] = {}
    item = world.db.get_map("m")
    assert item is not None
    widget = MapWidget()
    widget.resize(1600, 900)
    widget.show()
    widget.view.load_map(str(world.image))
    with timed(row, "view_load_features_ms"):
        widget.rebuild_layer_model(item.layers)
        with widget.batched_marker_load():
            for feature in features:
                widget.add_marker(
                    feature.object_id,
                    "entity",
                    feature.label,
                    feature.x,
                    feature.y,
                    feature_type=feature.feature_type,
                    geometry=feature.geometry,
                )
    widget.layer_panel._tree.expandAll()
    with timed(row, "first_paint_ms"):
        widget.grab()
    widget.view._layout_debounce_timer.stop()
    with timed(row, "playhead_change_ms"):
        for feature in features:
            resolved = resolve_feature_geometry(
                feature, states.get(feature.id, []), 1e9
            )
            widget.view.update_feature_geometry(
                feature.object_id,
                resolved.geometry,
                resolved.anchor_x,
                resolved.anchor_y,
            )
        widget.on_time_changed(1e9)
        widget.grab()
    widget.view._layout_debounce_timer.stop()
    with timed(row, "label_layout_ms"):
        widget.view._execute_label_layout()
    widget.close()
    widget.deleteLater()
    QApplication.processEvents()
    return row


def feature_row(root: Path, count: int) -> dict[str, Any]:
    """Measure many small regions on one map."""
    world = World(root)
    try:
        side = math.ceil(math.sqrt(count))
        step = 0.9 / side
        features = [
            world.feature(
                i,
                circle(
                    0.05 + step * (i % side + 0.5),
                    0.05 + step * (i // side + 0.5),
                    step * 0.4,
                    8,
                ),
            )
            for i in range(count)
        ]
        world.tree(features)
        row: dict[str, Any] = {}
        with timed(row, "read_map_features_ms"):
            loaded = world.db.get_markers_for_map("m")
        row.update(
            world.submit(
                dict(
                    operation="update_map_feature",
                    id=features[0].id,
                    expected_revision=world.revision("map_feature", features[0].id),
                    label="Renamed",
                )
            )
        )
        row.update(view_row(world, loaded, {}))
        return row
    finally:
        world.db.close()


def state_row(root: Path, count: int) -> dict[str, Any]:
    """Measure many dated shapes spread over a fixed number of regions."""
    world = World(root)
    try:
        square = circle(0.5, 0.5, 0.1, 8)
        features = [world.feature(i, square) for i in range(_FEATURES_FOR_STATES)]
        world.tree(features)
        each = count // _FEATURES_FOR_STATES
        row: dict[str, Any] = {"states_per_feature": each}
        with timed(row, "seed_states_ms"), world.db.transaction():
            for feature in features:
                world.db.feature_geometry_repo.replace_marker_states(
                    feature.id,
                    [
                        FeatureGeometryState(feature.id, float(day), square, 0.5, 0.5)
                        for day in range(each)
                    ],
                )
        with timed(row, "read_states_ms"):
            raw = world.db.feature_geometry_repo.get_states_for_map("m")
        states: dict[str, list[FeatureGeometryState]] = {}
        with timed(row, "decode_states_ms"):
            for item in raw:
                state = FeatureGeometryState.from_dict(item)
                states.setdefault(state.marker_id, []).append(state)
        target = features[0]
        row.update(
            world.submit(
                dict(
                    operation="create_map_state",
                    temp_id="s",
                    feature=dict(
                        id=target.id,
                        expected_states_revision=world.revision(
                            "map_feature_states", target.id
                        ),
                    ),
                    geometry=square,
                    timing=dict(lore_date=each + 1.0),
                )
            )
        )
        row.update(view_row(world, world.db.get_markers_for_map("m"), states))
        return row
    finally:
        world.db.close()


def main() -> None:
    """Run the matrix and write one JSON report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--visible", action="store_true")
    parser.add_argument(
        "--only", choices=("vertices", "parts", "holes", "features", "states")
    )
    arguments = parser.parse_args()
    if not arguments.visible:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    logging.basicConfig(level=logging.ERROR, format="%(message)s")
    logger.setLevel(logging.INFO)
    app = QApplication.instance() or QApplication([])
    matrix: dict[str, tuple[tuple[int, ...], Callable[[Path, int], dict]]] = {
        "vertices": (
            VERTICES,
            lambda root, n: shape_row(root, circle(0.5, 0.5, 0.45, n)),
        ),
        "parts": (PARTS, lambda root, n: shape_row(root, parts_shape(n))),
        "holes": (HOLES, lambda root, n: shape_row(root, holes_shape(n))),
        "features": (FEATURES, feature_row),
        "states": (STATES, state_row),
    }
    report: dict[str, Any] = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "qt_platform": app.platformName(),
        },
        "results": {},
    }
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    for name, (sizes, measure) in matrix.items():
        if arguments.only and name != arguments.only:
            continue
        for size in sizes:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
                try:
                    row = measure(Path(root), size)
                except Exception as exc:  # one failed size must not end the run
                    logger.exception("%s=%s failed", name, size)
                    row = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            report["results"].setdefault(name, {})[str(size)] = row
            logger.info("%s=%s %s", name, size, json.dumps(row))
            arguments.report.write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )


if __name__ == "__main__":
    main()
