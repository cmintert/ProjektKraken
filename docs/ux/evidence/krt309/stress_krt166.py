"""Try to reproduce KRT-166: scrub the playhead with layer filtering on.

Run from the repository root; set QT_QPA_PLATFORM to choose the platform::

    python -X faulthandler docs/ux/evidence/krt309/stress_krt166.py

A native crash ends the process with a non-zero exit code and a fault stack.
"""

import random
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.core.map import MapLayerNode
from src.gui.widgets.map.map_graphics_view import MapGraphicsView
from src.gui.widgets.map.map_layer_model import MapLayerModel
from src.gui.widgets.map.map_layer_panel import MapLayerPanel

ROUNDS = 4_000


def tree(rng: random.Random) -> MapLayerNode:
    """Build nested groups whose features appear and vanish at many dates."""
    groups = []
    for g in range(8):
        children = []
        for i in range(60):
            start = rng.uniform(0, 900)
            children.append(
                MapLayerNode(
                    id=f"f{g}-{i}",
                    name=f"Site {g}-{i}",
                    layer_type="marker",
                    start_date=start,
                    end_date=start + rng.uniform(1, 200),
                )
            )
        groups.append(
            MapLayerNode(
                id=f"g{g}", name=f"Group {g}", layer_type="group", children=children
            )
        )
    return MapLayerNode(name="Root", layer_type="group", children=groups)


def main() -> None:
    """Scrub across boundaries while filtering, selecting and editing the tree."""
    app = QApplication.instance() or QApplication([])
    rng = random.Random(166)
    model = MapLayerModel(tree(rng))
    view, panel = MapGraphicsView(), MapLayerPanel()
    for widget in (view, panel):
        widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        widget.resize(600, 800)
        widget.show()
    view.set_layer_model(model)
    panel.set_model(model)
    panel._tree.expandAll()
    ids = [f"f{g}-{i}" for g in range(8) for i in range(60)]
    for step in range(ROUNDS):
        time = rng.uniform(0, 1_100)
        view.set_playhead_time(time)
        panel.set_playhead_time(time)
        if step % 7 == 0:
            panel.set_temporal_filter_enabled(bool(rng.getrandbits(1)))
        if step % 11 == 0:
            panel.select_node(rng.choice(ids))
        if step % 53 == 0:
            panel._tree.expandAll() if rng.getrandbits(1) else panel._tree.collapseAll()
        if step % 97 == 0:
            model = MapLayerModel(tree(rng))
            view.set_layer_model(model)
            panel.set_model(model)
        app.processEvents()
        if step % 500 == 0:
            panel.grab()
            sys.stdout.write(f"step {step}\n")
            sys.stdout.flush()
    sys.stdout.write(f"completed {ROUNDS} steps on {app.platformName()}\n")


if __name__ == "__main__":
    main()
