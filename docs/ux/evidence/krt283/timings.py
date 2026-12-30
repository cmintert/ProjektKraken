"""Time multipart regions of rising size in disposable worlds; saves no world.

Run from the repository root: ``python docs/ux/evidence/krt283/timings.py``.
"""

import copy
import json
import logging
import math
import os
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from src.app.coordinators.feature_geometry_coordinator import (
    FeatureGeometryCoordinator,
)
from src.commands.feature_geometry_commands import UpdateFeatureBaseGeometryCommand
from src.core.map import Map
from src.core.marker import Marker
from src.core.region_geometry import RegionPolygon, feature_anchor
from src.core.region_multipart import RegionGeometry, merge_parts
from src.gui.widgets.map_widget import MapWidget
from src.services.db_service import DatabaseService
from tests.unit.test_feature_geometry_coordinator import _marker_snapshot, _Window

# (parts, vertices per part)
CASES = (
    (1, 100),
    (3, 100),
    (10, 100),
    (50, 100),
    (100, 100),
    (250, 40),
    (10, 1000),
    (1, 10000),
)
REPEATS = 7
MIN_REPEATS = 2
BUDGET_SECONDS = 2.0
SIZE = 2000


def region(parts: int, vertices: int, spread: float = 0.4) -> RegionGeometry:
    """Lay wavy islands on a grid; a spread above 0.5 makes neighbors overlap."""
    side = math.ceil(math.sqrt(parts))
    cell = 0.96 / side
    shapes = []
    for index in range(parts):
        cx = 0.02 + (index % side + 0.5) * cell
        cy = 0.02 + (index // side + 0.5) * cell
        ring = []
        for step in range(vertices):
            angle = 2 * math.pi * step / vertices
            radius = cell * spread * (0.95 + 0.05 * math.sin(7 * angle))
            ring.append(
                (
                    min(1.0, max(0.0, cx + radius * math.cos(angle))),
                    min(1.0, max(0.0, cy + radius * math.sin(angle))),
                )
            )
        shapes.append(RegionPolygon(tuple(ring)))
    return RegionGeometry(tuple(shapes))


def overlapping_pairs(parts: int, vertices: int) -> RegionGeometry:
    """Add a small copy on the border of each area, so that every pair merges."""
    base = region((parts + 1) // 2, vertices)
    twins = []
    for part in base.parts:
        (cx, cy) = part.outer[0]
        x0, y0, x1, y1 = RegionGeometry((part,)).bounds
        size = (x1 - x0) / 8
        twins.append(
            RegionPolygon(
                tuple(
                    (
                        min(1.0, max(0.0, cx + (x - (x0 + x1) / 2) * size / (x1 - x0))),
                        min(1.0, max(0.0, cy + (y - (y0 + y1) / 2) * size / (y1 - y0))),
                    )
                    for x, y in part.outer
                )
            )
        )
    return RegionGeometry((*base.parts, *twins)[:parts])


def sample(
    action: Callable[[], object], reset: Callable[[], object] | None = None
) -> dict[str, float]:
    """Return the median and worst time in milliseconds, leaving out the reset."""
    times: list[float] = []
    begun = time.perf_counter()
    while len(times) < REPEATS and (
        len(times) < MIN_REPEATS or time.perf_counter() - begun < BUDGET_SECONDS
    ):
        start = time.perf_counter()
        action()
        times.append((time.perf_counter() - start) * 1000)
        if reset is not None:
            reset()
    return {
        "median_ms": round(statistics.median(times), 2),
        "max_ms": round(max(times), 2),
        "samples": len(times),
    }


def time_saves(folder: Path, geometry: Any) -> dict[str, dict[str, float]]:
    """Time the real command against a database file,."""
    x, y = feature_anchor(geometry)
    before = RegionPolygon(((0.1, 0.1), (0.9, 0.1), (0.9, 0.9))).to_geometry()
    with closing(DatabaseService(str(folder / "timing.kraken"))) as service:
        service.connect()
        map_obj = Map(name="Timing", image_path="map.png")
        service.insert_map(map_obj)
        service.insert_marker(
            Marker(
                id="marker",
                map_id=map_obj.id,
                object_id="object",
                object_type="entity",
                x=0.5,
                y=0.5,
                feature_type="region",
                geometry=before,
            )
        )

        command = UpdateFeatureBaseGeometryCommand(
            "marker",
            {"geometry": before, "x": 0.5, "y": 0.5},
            {"geometry": geometry, "x": x, "y": y},
        )

        def save() -> None:
            # A redo skips validation, so every sample must be a first save.
            command._recorded = False
            assert command.execute(service).success

        return {"save": sample(save, lambda: command.undo(service))}


def time_editor(
    app: QApplication, folder: Path, geometry: Any
) -> dict[str, dict[str, float]]:
    """Time painting, opening the edit and one drag movement in the real widget."""
    window, widget = _Window(), MapWidget()
    widget.view.setViewport(QWidget())
    window.map_widget = widget
    pixmap = QPixmap(SIZE, SIZE)
    pixmap.fill(Qt.GlobalColor.white)
    image = folder / "map.png"
    assert pixmap.save(str(image)) and widget.view.load_map(str(image))
    widget.resize(1200, 900)
    widget.show()
    x, y = feature_anchor(geometry)
    widget.view.add_marker(
        "object", "entity", "Realm", x, y, feature_type="region", geometry=geometry
    )
    snapshot = {
        **_marker_snapshot(),
        "label": "Realm",
        "feature_type": "region",
        "geometry": geometry,
        "x": x,
        "y": y,
    }
    canvas = QImage(1200, 900, QImage.Format.Format_ARGB32_Premultiplied)

    def paint() -> None:
        painter = QPainter(canvas)
        widget.view.graphics_scene.render(painter)
        painter.end()

    results = {"paint": sample(paint)}
    with patch.object(widget, "get_selected_map_id", lambda: "map"):
        coordinator = FeatureGeometryCoordinator(window)
        coordinator.bind_ui()
        coordinator.on_markers_ready("map", [snapshot])
        coordinator.on_states_ready("map", [])
        begun = time.perf_counter()
        coordinator._start_session("map", "marker", snapshot, "base", {}, [])
        app.processEvents()
        elapsed = round((time.perf_counter() - begun) * 1000, 2)
        results["open_edit"] = {"median_ms": elapsed, "max_ms": elapsed, "samples": 1}
        results["paint_while_editing"] = sample(paint)
        editor = widget.view._vertex_editor
        start = editor._vertex_handles[0].pos()
        offsets = iter(range(1, 1000))
        widget.view._snapping_manager.enabled = False

        def drag() -> None:
            editor._on_vertex_moved(0, start + QPointF(next(offsets) * 0.05, 0))

        results["drag_step"] = sample(drag)
        coordinator.cancel_edit()
    widget.close()
    widget.deleteLater()
    app.processEvents()
    return results


def main() -> None:
    """Print one JSON report for all sizes."""
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory(prefix="kraken-krt283-") as temp:
        settings = Path(temp) / "settings"
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(settings)
        )
        app = QApplication([])
        report = []
        for index, (parts, vertices) in enumerate(CASES):
            folder = Path(temp) / str(index)
            folder.mkdir()
            shape = region(parts, vertices)
            geometry = shape.to_geometry()
            row: dict[str, Any] = {"parts": parts, "vertices": parts * vertices}
            row["validate"] = sample(
                lambda: RegionGeometry.from_geometry(geometry).validated()
            )
            row["merge_check"] = sample(lambda: merge_parts(shape))
            if parts > 1:
                pairs = overlapping_pairs(parts, vertices)
                assert merge_parts(pairs).merged
                row["merge_pairs"] = sample(lambda: merge_parts(pairs))
            row |= time_saves(folder, copy.deepcopy(geometry))
            row |= time_editor(app, folder, copy.deepcopy(geometry))
            report.append(row)
        sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
