"""Draw every map of an upgraded world copy, then compare two such drawings.

``draw`` only reads the given world. It upgrades and draws a disposable copy, and
keeps the recovery bundle in the same temporary folder. Close the world in Kraken
first. Run the script from the root of each source tree to compare builds::

    python old_world.py draw <closed world> <output folder>
    python old_world.py compare <old output> <new output>
"""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.getcwd())

# Changed by the upgrade itself; the recovery bundle keeps their old content.
_LEDGER_TABLES = {"migration_history", "system_meta", "command_history"}


def _open(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)


def _content(database: Path) -> str:
    """Digest the whole schema and every row."""
    with closing(_open(database)) as conn:
        return hashlib.sha256("\n".join(conn.iterdump()).encode()).hexdigest()


def _rows(database: Path) -> dict[str, list[str]]:
    with closing(_open(database)) as conn:
        conn.row_factory = sqlite3.Row
        tables = [
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            table: sorted(
                json.dumps(dict(row), sort_keys=True, default=str)
                for row in conn.execute(f'SELECT * FROM "{table}"')
            )
            for table in tables
            if table not in _LEDGER_TABLES
        }


def draw(world: Path, output: Path) -> dict[str, Any]:
    """Draw a disposable copy of a closed world; never open the world itself."""
    databases = list(world.glob("*.kraken"))
    if len(databases) != 1:
        raise SystemExit("The folder must hold exactly one world database.")
    if any(
        Path(f"{databases[0]}{suffix}").exists()
        for suffix in ("-wal", "-shm", "-journal")
    ):
        raise SystemExit("The world may be in use. Close it in Kraken first.")
    with tempfile.TemporaryDirectory(prefix="kraken-old-world-") as temp:
        copied = Path(shutil.copytree(world, Path(temp) / "world")).resolve()
        roaming = Path(temp) / "roaming"
        roaming.mkdir()
        with patch.dict(os.environ, {"APPDATA": str(roaming)}):
            return _draw_copy(copied, output)


def _draw_copy(world: Path, output: Path) -> dict[str, Any]:
    """Upgrade the copy if needed and save one picture per map and date."""
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from src.core.feature_geometry_state import resolve_feature_geometry
    from src.gui.widgets.map.map_graphics_view import MapGraphicsView
    from src.services.db_service import DatabaseService

    output.mkdir(parents=True)
    (database,) = world.glob("*.kraken")
    before, original = _rows(database), _content(database)
    app = QApplication.instance() or QApplication([])
    pictures = 0
    regions = 0
    with closing(DatabaseService(str(database))) as service:
        service.connect()
        status = dict(service.migration_status)
        for number, map_obj in enumerate(service.get_all_maps()):
            markers = service.get_markers_for_map(map_obj.id)
            states = {
                marker.id: service.feature_geometry_repo.get_states(marker.id)
                for marker in markers
            }
            dates: list[float | None] = [None]
            dates += sorted(
                {s.effective_date for group in states.values() for s in group}
            )
            regions += sum(marker.feature_type == "region" for marker in markers)
            for index, date in enumerate(dates):
                view = MapGraphicsView()
                if not view.load_map(str(world / map_obj.image_path)):
                    raise SystemExit(f"Map {number} has no readable image.")
                for marker in markers:
                    geometry, x, y = marker.geometry, marker.x, marker.y
                    if date is not None and marker.feature_type != "point":
                        shown = resolve_feature_geometry(
                            marker, states[marker.id], date
                        )
                        geometry = shown.geometry
                        x, y = shown.anchor_x, shown.anchor_y
                    view.add_marker(
                        marker.object_id,
                        marker.object_type,
                        marker.label,
                        x,
                        y,
                        feature_type=marker.feature_type,
                        geometry=geometry,
                        style=marker.style,
                    )
                image = QImage(1600, 1200, QImage.Format.Format_ARGB32)
                image.fill(0)
                painter = QPainter(image)
                view.graphics_scene.render(painter)
                painter.end()
                assert image.save(str(output / f"map{number}-{index}.png"))
                pictures += 1
                view.deleteLater()
                app.processEvents()
    after = _rows(database)
    recovery = status.get("recovery_path")
    changed = sorted(
        table
        for table in before
        if json.dumps(before[table]) != json.dumps(after.get(table))
    )
    report = {
        "upgraded_from": status.get("upgraded_from"),
        "bundle_matches_original": (
            _content(Path(recovery).resolve() / "database.kraken") == original
            if recovery
            else None
        ),
        "pictures": pictures,
        "regions": regions,
        "tables": len(before),
        "changed_tables": changed,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2))
    return report


def compare(old: Path, new: Path) -> dict[str, int]:
    """Count pictures and the pixels that differ between them."""
    import numpy as np
    from PIL import Image

    names = sorted(path.name for path in old.glob("*.png"))
    if not names:
        raise SystemExit("There are no pictures to compare.")
    if names != sorted(path.name for path in new.glob("*.png")):
        raise SystemExit("The builds drew different maps or dates.")
    different = 0
    for name in names:
        first, second = (np.asarray(Image.open(side / name)) for side in (old, new))
        if first.shape != second.shape:
            raise SystemExit(f"The builds drew {name} in different sizes.")
        different += int((first != second).any(axis=-1).sum())
    return {"pictures": len(names), "different_pixels": different}


def main() -> None:
    """Run one step and print its result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("draw", "compare"))
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    options = parser.parse_args()
    action = draw if options.step == "draw" else compare
    result = action(options.first.resolve(), options.second.resolve())
    sys.stdout.write(json.dumps(result) + "\n")


if __name__ == "__main__":
    main()
