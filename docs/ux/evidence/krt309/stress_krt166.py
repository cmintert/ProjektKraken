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
from src.gui.widgets.map_widget import MapWidget

ROUNDS = 4_000
GROUPS, SITES = 8, 60


def tree(rng: random.Random) -> MapLayerNode:
    """Build nested groups whose features appear and vanish at many dates."""
    groups = []
    for g in range(GROUPS):
        children = []
        for i in range(SITES):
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


def load(widget: MapWidget, rng: random.Random) -> list[str]:
    """Replace the layer tree and give every row its marker on the map."""
    widget.rebuild_layer_model(tree(rng))
    ids = [f"f{g}-{i}" for g in range(GROUPS) for i in range(SITES)]
    with widget.batched_marker_load():
        for key in ids:
            widget.add_marker(key, "entity", key, rng.random(), rng.random())
    return ids


def main() -> None:
    """Scrub across boundaries while filtering, selecting and editing the tree."""
    app = QApplication.instance() or QApplication([])
    rng = random.Random(166)
    widget = MapWidget()
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    widget.resize(1200, 800)
    widget.show()
    ids = load(widget, rng)
    panel = widget.layer_panel
    panel._tree.expandAll()
    filtered = 0
    for step in range(ROUNDS):
        # The same call that dragging the Timeline playhead makes.
        widget.on_time_changed(rng.uniform(0, 1_100))
        if step % 11 == 0:
            panel.select_node(rng.choice(ids))
        # Selecting a hidden layer turns the filter off, so turn it back on.
        if step % 7 == 0:
            panel.set_temporal_filter_enabled(step % 140 != 0)
        if step % 53 == 0:
            panel._tree.expandAll() if rng.getrandbits(1) else panel._tree.collapseAll()
        if step % 97 == 0:
            ids = load(widget, rng)
        app.processEvents()
        filtered += panel._temporal_count_button.isChecked()
        if step % 500 == 0:
            widget.grab()
            sys.stdout.write(f"step {step}, filter on in {filtered}\n")
            sys.stdout.flush()
    sys.stdout.write(
        f"completed {ROUNDS} steps on {app.platformName()}, filter on in {filtered}\n"
    )


if __name__ == "__main__":
    main()
