"""The old-world comparison never touches its source and never passes vacuously."""

import hashlib
import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image

from src.core.map import Map
from src.core.marker import Marker
from src.core.region_geometry import RegionPolygon
from src.services.db_service import DatabaseService
from src.services.migrations import CURRENT_VERSION, runner
from tests.helpers.older_worlds import remove_event_links

pytestmark = pytest.mark.ci_fast

_SCRIPT = Path(__file__).parents[2] / "docs/ux/evidence/krt283/old_world.py"
_SPEC = importlib.util.spec_from_file_location("krt283_old_world", _SCRIPT)
old_world = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(old_world)


def _files(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).digest()
        for path in root.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def world(tmp_path):
    """A world of the previous schema, registered outside the checkout."""
    root = tmp_path / "external" / "World"
    root.mkdir(parents=True)
    Image.new("RGB", (80, 60), "white").save(root / "map.png")
    database = root / "World.kraken"
    with closing(DatabaseService(str(database))) as service:
        service.connect()
        service.insert_map(Map(id="map", name="Map", image_path="map.png"))
        outline = RegionPolygon(((0.1, 0.1), (0.8, 0.1), (0.8, 0.8)))
        service.insert_marker(
            Marker(
                id="marker",
                map_id="map",
                object_id="object",
                object_type="entity",
                x=0.5,
                y=0.3,
                feature_type="region",
                geometry=outline.to_geometry(),
            )
        )
    with closing(sqlite3.connect(database)) as conn:
        remove_event_links(conn)
        conn.execute("DELETE FROM migration_history")
        runner._stamp(conn, CURRENT_VERSION - 1, "created_current", "created")
        conn.commit()
        conn.execute("PRAGMA journal_mode=DELETE")
    return root


def test_draw_upgrades_only_its_own_copy(world, tmp_path, monkeypatch, qapp):
    roaming = tmp_path / "roaming"
    monkeypatch.setenv("APPDATA", str(roaming))
    before = _files(world)
    report = old_world.draw(world, tmp_path / "out")
    assert report["upgraded_from"] == CURRENT_VERSION - 1
    assert report["bundle_matches_original"] is True
    assert report["pictures"] == 1
    assert report["regions"] == 1
    assert report["changed_tables"] == []
    assert _files(world) == before
    assert not roaming.exists()


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_draw_refuses_a_world_that_is_in_use(world, tmp_path, suffix):
    sidecar = world / f"World.kraken{suffix}"
    sidecar.write_bytes(b"in use")
    before = _files(world)
    with pytest.raises(SystemExit, match="in use"):
        old_world.draw(world, tmp_path / "out")
    assert _files(world) == before


def _pictures(folder, *sizes):
    folder.mkdir()
    for index, size in enumerate(sizes):
        Image.new("RGBA", size, "white").save(folder / f"map{index}-0.png")
    return folder


def test_compare_refuses_empty_folders(tmp_path):
    old, new = _pictures(tmp_path / "old"), _pictures(tmp_path / "new")
    with pytest.raises(SystemExit, match="no pictures"):
        old_world.compare(old, new)


@pytest.mark.parametrize("size", [(1, 1), (8, 1), (1, 6), (6, 8)])
def test_compare_refuses_different_dimensions(tmp_path, size):
    old = _pictures(tmp_path / "old", (8, 6))
    new = _pictures(tmp_path / "new", size)
    with pytest.raises(SystemExit, match="sizes"):
        old_world.compare(old, new)


def test_compare_refuses_unmatched_pictures(tmp_path):
    old = _pictures(tmp_path / "old", (8, 6), (8, 6))
    new = _pictures(tmp_path / "new", (8, 6))
    with pytest.raises(SystemExit, match="different maps"):
        old_world.compare(old, new)


def test_compare_counts_changed_pixels(tmp_path):
    old = _pictures(tmp_path / "old", (8, 6))
    new = _pictures(tmp_path / "new", (8, 6))
    assert old_world.compare(old, new) == {"pictures": 1, "different_pixels": 0}
    image = Image.open(new / "map0-0.png")
    image.putpixel((3, 2), (0, 0, 0, 255))
    image.save(new / "map0-0.png")
    assert old_world.compare(old, new) == {"pictures": 1, "different_pixels": 1}
