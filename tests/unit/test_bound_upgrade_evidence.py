"""The schema 12 upgrade comparison cannot pass on the wrong input or lost states."""

import hashlib
import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from src.services.migrations import runner, steps
from tests.helpers.older_worlds import remove_event_links

pytestmark = pytest.mark.ci_fast

_FOLDER = Path(__file__).parents[2] / "docs/ux/evidence/krt290"


def _load(name):
    spec = importlib.util.spec_from_file_location(
        f"krt290_{name}", _FOLDER / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evidence = _load("old_world")
fictional = _load("fictional_world")


def _rows(database):
    with closing(sqlite3.connect(database)) as conn:
        conn.row_factory = sqlite3.Row
        return [
            dict(row) for row in conn.execute("SELECT * FROM feature_geometry_states")
        ]


def _downgrade(database):
    """Rewrite a current world, states included, as schema 12 stored it."""
    rows = _rows(database)
    columns = [name for name in rows[0] if not name.startswith("anchor_event")]
    columns = [n for n in columns if n not in evidence._LINK_COLUMNS]
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("DELETE FROM feature_geometry_states")
        remove_event_links(conn)
        conn.executemany(
            f"INSERT INTO feature_geometry_states ({','.join(columns)}) "
            f"VALUES ({','.join('?' * len(columns))})",
            [[row[name] for name in columns] for row in rows],
        )
        conn.execute("DELETE FROM migration_history")
        runner._stamp(
            conn,
            steps.EVENT_BOUND_GEOMETRY_VERSION - 1,
            "created_current",
            "created",
        )
        conn.commit()
        conn.execute("PRAGMA journal_mode=DELETE")


def _files(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).digest()
        for path in root.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    root = fictional.build(tmp_path / "external" / fictional.WORLD_NAME)
    database = root / f"{fictional.WORLD_NAME}.kraken"
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
    return root


def test_a_schema_12_world_upgrades_with_every_state_unchanged(world, tmp_path, qapp):
    database = world / f"{fictional.WORLD_NAME}.kraken"
    _downgrade(database)
    before = _files(world)

    report = evidence.upgrade(world, tmp_path / "out", keep=tmp_path / "kept")

    assert report["upgraded_from"] == 12
    assert report["upgraded_to"] == steps.CURRENT_VERSION
    assert report["states"] == 6
    assert report["states_unchanged"] and report["bundle_matches_original"]
    assert _files(world) == before
    assert len(_rows(tmp_path / "kept" / database.name)) == 6


def test_a_world_that_is_already_upgraded_is_refused(world, tmp_path):
    with pytest.raises(SystemExit, match="not a schema 12 world"):
        evidence.upgrade(world, tmp_path / "out")


def test_a_schema_12_stamp_on_new_columns_is_refused(world, tmp_path):
    with closing(sqlite3.connect(world / f"{fictional.WORLD_NAME}.kraken")) as conn:
        conn.execute("UPDATE system_meta SET value='12' WHERE key='schema_version'")
        conn.execute("UPDATE migration_history SET version=12")
        conn.commit()
    with pytest.raises(SystemExit, match="not a schema 12 world"):
        evidence.upgrade(world, tmp_path / "out")


def test_a_world_without_dated_states_is_refused(world, tmp_path):
    database = world / f"{fictional.WORLD_NAME}.kraken"
    _downgrade(database)
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("DELETE FROM feature_geometry_states")
        conn.commit()
    with pytest.raises(SystemExit, match="no dated states"):
        evidence.upgrade(world, tmp_path / "out")


_STATE = {"id": "a", "effective_date": 1.0, "geometry": "[]"}
_UPGRADED = {**_STATE, **dict.fromkeys(evidence._LINK_COLUMNS, None)}


def test_identical_states_pass():
    evidence.compare_states({"a": _STATE}, {"a": _UPGRADED})


@pytest.mark.parametrize(
    "after",
    [
        {},
        {"a": _UPGRADED, "b": _UPGRADED},
        {"a": {**_UPGRADED, "effective_date": 2.0}},
        {"a": {**_UPGRADED, "geometry": "[1]"}},
        {"a": {**_UPGRADED, "anchor_event_id": "event"}},
    ],
    ids=["missing", "added", "date", "geometry", "linked"],
)
def test_a_lost_or_changed_state_fails(after):
    with pytest.raises(SystemExit, match="Dated states differ"):
        evidence.compare_states({"a": _STATE}, after)


def test_refusal_fails_when_the_build_opens_the_world(world):
    with pytest.raises(SystemExit, match="opened the upgraded world"):
        evidence.refuse(world / f"{fictional.WORLD_NAME}.kraken")
