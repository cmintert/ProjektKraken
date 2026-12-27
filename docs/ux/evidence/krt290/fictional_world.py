"""Write the fictional "Northwatch Treaty" world used by the KRT-290 acceptance.

Every dated border and path has a fixed date, so the script runs under a schema 12
source tree as well as the current one. Run it from the root of the tree whose
schema the world should have::

    python fictional_world.py <folder that does not exist yet>
"""

import argparse
import json
import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

sys.path.insert(0, os.getcwd())

WORLD_NAME = "Northwatch Treaty"
TREATY = "Treaty of Northwatch"
_SEA, _LAND, _INK = (150, 180, 200), (214, 204, 170), (120, 105, 80)


def build(folder: Path) -> Path:
    """Create the world in a new folder and return that folder."""
    from src.core.calendar import CalendarConfig, CalendarConverter
    from src.core.world import World, WorldManifest
    from src.services.db_service import DatabaseService

    folder.mkdir(parents=True, exist_ok=False)
    now = time.time()
    manifest = WorldManifest(
        id=str(uuid.uuid4()),
        name=WORLD_NAME,
        description="Fictional world for the Event-bound geometry acceptance.",
        created_at=now,
        modified_at=now,
        db_filename=f"{WORLD_NAME}.kraken",
    )
    world = World(path=folder, manifest=manifest)
    (folder / "world.json").write_text(
        json.dumps(manifest.to_dict(), indent=2), encoding="utf-8"
    )
    world.assets_path.mkdir()
    _draw_map(world.assets_path / "march.png", coast_x=1500)
    _draw_map(world.assets_path / "coast.png", coast_x=900)

    calendar = CalendarConfig.create_default()
    calendar.name = "Northwatch Calendar"
    with closing(DatabaseService(str(world.db_path))) as db:
        db.connect()
        db.insert_calendar_config(calendar)
        db.set_active_calendar_config(calendar.id)
        _populate(db, CalendarConverter(calendar))
    return folder


def _draw_map(path: Path, *, coast_x: int) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1600, 1200), _SEA)
    draw = ImageDraw.Draw(image)
    draw.polygon(
        [
            (80, 90),
            (coast_x - 60, 140),
            (coast_x, 620),
            (coast_x - 90, 1110),
            (110, 1080),
        ],
        fill=_LAND,
        outline=_INK,
    )
    draw.line([(420, 130), (520, 520), (430, 760), (560, 1080)], fill=_SEA, width=26)
    image.save(path)


def _shape(*points: tuple[float, float]) -> list[dict[str, float]]:
    return [{"x": x, "y": y} for x, y in points]


def _box(x0: float, y0: float, x1: float, y1: float) -> list[dict[str, float]]:
    return _shape((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _populate(db: Any, calendar: Any) -> None:
    from src.core.entities import Entity
    from src.core.events import Event
    from src.core.map import Map

    def day(month: int, number: int) -> float:
        return calendar.start_of_day(1, month, number)

    db.insert_event(
        Event(
            name=TREATY,
            lore_date=day(3, 10),
            lore_duration=5.0,
            type="Political",
            description="Negotiated from 10 to 15 March of year 1.",
        )
    )
    realms = {}
    for name in ("Ashford March", "Coastal Holdings", "King's Road"):
        realms[name] = Entity(name=name, type="Location")
        db.insert_entity(realms[name])
    march = Map(name="The March", image_path="assets/march.png")
    coast = Map(name="The Coast", image_path="assets/coast.png")
    db.insert_map(march)
    db.insert_map(coast)

    _feature(
        db,
        march,
        realms["Ashford March"],
        "region",
        _box(0.12, 0.2, 0.4, 0.6),
        [
            (day(2, 1), _box(0.12, 0.2, 0.5, 0.6)),
            (day(3, 20), _box(0.12, 0.2, 0.62, 0.66)),
            # Two days, 3 hours and 5 seconds after an end on 30 March.
            (day(4, 1) + (3 * 3600 + 5) / 86400, _box(0.12, 0.2, 0.7, 0.72)),
        ],
    )
    _feature(
        db,
        coast,
        realms["Coastal Holdings"],
        "region",
        _box(0.1, 0.3, 0.3, 0.6),
        [
            (day(2, 1), _box(0.1, 0.3, 0.38, 0.66)),
            (day(3, 20), _box(0.1, 0.3, 0.5, 0.74)),
        ],
    )
    _feature(
        db,
        march,
        realms["King's Road"],
        "path",
        _shape((0.15, 0.8), (0.4, 0.75), (0.7, 0.85)),
        [(day(2, 1), _shape((0.15, 0.8), (0.4, 0.9), (0.7, 0.85)))],
    )
    db.set_current_time(day(1, 15))


def _feature(
    db: Any, map_obj: Any, entity: Any, kind: str, base: list, dated: list
) -> None:
    from src.core.feature_geometry_state import (
        FeatureGeometryState,
        calculate_feature_anchor,
    )
    from src.core.marker import Marker

    # Paths take their anchor differently from regions.
    x, y = base[0]["x"], base[0]["y"]
    if kind == "region":
        x, y = calculate_feature_anchor(base)
    marker = Marker(
        map_id=map_obj.id,
        object_id=entity.id,
        object_type="entity",
        x=x,
        y=y,
        label=entity.name,
        feature_type=kind,
        geometry=base,
    )
    db.insert_marker(marker)
    states = []
    for date, geometry in dated:
        anchor = (geometry[0]["x"], geometry[0]["y"])
        if kind == "region":
            anchor = calculate_feature_anchor(geometry)
        states.append(FeatureGeometryState(marker.id, date, geometry, *anchor))
    db.feature_geometry_repo.replace_marker_states(marker.id, states)


def main() -> None:
    """Build the world and print where it is."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    sys.stdout.write(f"{build(parser.parse_args().folder.resolve())}\n")


if __name__ == "__main__":
    main()
