"""Prove that a schema 12 world upgrades with unchanged geometry and dates.

``upgrade`` only reads the given world. It upgrades and draws a disposable copy and
fails unless the input is genuinely at schema 12 and every dated state survives.
``refuse`` checks that the source tree it runs from cannot open an upgraded world.
Run each step from the root of the tree it tests::

    python old_world.py upgrade <closed schema 12 world> <pictures> --keep <folder>
    python old_world.py refuse <folder>/<name>.kraken

Pictures of the old build come from ``../krt283/old_world.py draw``, and its
``compare`` counts the pixels that differ.
"""

import argparse
import hashlib
import importlib.util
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

sys.path.insert(0, os.getcwd())

_SHARED = Path(__file__).parents[1] / "krt283" / "old_world.py"
_SPEC = importlib.util.spec_from_file_location("krt283_old_world", _SHARED)
shared = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(shared)

_INPUT_SCHEMA = 12
_STATES = "feature_geometry_states"
_LINK_COLUMNS = ("anchor_event_id", "anchor_endpoint", "anchor_offset_seconds")


def _database(world: Path) -> Path:
    databases = list(world.glob("*.kraken"))
    if len(databases) != 1:
        raise SystemExit("The folder must hold exactly one world database.")
    if any(
        Path(f"{databases[0]}{suffix}").exists()
        for suffix in ("-wal", "-shm", "-journal")
    ):
        raise SystemExit("The world may be in use. Close it in Kraken first.")
    return databases[0]


def _states(database: Path) -> tuple[int, dict[str, dict[str, Any]]]:
    """Return the stamped schema version and every dated state by ID."""
    with closing(shared._open(database)) as conn:
        conn.row_factory = sqlite3.Row
        version = conn.execute(
            "SELECT value FROM system_meta WHERE key='schema_version'"
        ).fetchone()
        rows = conn.execute(f"SELECT * FROM {_STATES}").fetchall()
    return int(version[0]) if version else 0, {row["id"]: dict(row) for row in rows}


def _require_schema_12(database: Path) -> dict[str, dict[str, Any]]:
    """Refuse an input that would make the comparison meaningless."""
    version, states = _states(database)
    with closing(shared._open(database)) as conn:
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({_STATES})")}
        ledger = conn.execute("SELECT MAX(version) FROM migration_history").fetchone()
    if (
        version != _INPUT_SCHEMA
        or ledger[0] != _INPUT_SCHEMA
        or columns & set(_LINK_COLUMNS)
    ):
        raise SystemExit(f"The world is not a schema 12 world; it says {version}.")
    if not states:
        raise SystemExit("The world has no dated states to compare.")
    return states


def compare_states(
    before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]]
) -> None:
    """Fail unless every state survives unchanged and without a link.

    Raises:
        SystemExit: Naming the states that are missing, added or changed.
    """
    missing = sorted(before.keys() - after.keys())
    added = sorted(after.keys() - before.keys())
    changed = sorted(
        identity
        for identity in before.keys() & after.keys()
        if after[identity] != {**before[identity], **dict.fromkeys(_LINK_COLUMNS, None)}
    )
    if missing or added or changed:
        raise SystemExit(
            f"Dated states differ. Missing: {missing}; added: {added}; "
            f"changed or linked: {changed}."
        )


def upgrade(world: Path, output: Path, keep: Path | None = None) -> dict[str, Any]:
    """Upgrade and draw a disposable copy; never open the world itself."""
    database = _database(world)
    with tempfile.TemporaryDirectory(prefix="kraken-bound-world-") as temp:
        copied = Path(shutil.copytree(world, Path(temp) / "world")).resolve()
        before = _require_schema_12(copied / database.name)
        roaming = Path(temp) / "roaming"
        roaming.mkdir()
        with patch.dict(os.environ, {"APPDATA": str(roaming)}):
            report = shared._draw_copy(copied, output)
        version, after = _states(copied / database.name)
        compare_states(before, after)
        other = [table for table in report["changed_tables"] if table != _STATES]
        if other:
            raise SystemExit(f"The upgrade changed other content: {other}")
        if not report["bundle_matches_original"]:
            raise SystemExit("There is no recovery bundle matching the original.")
        if keep is not None:
            shutil.copytree(copied, keep)
    report |= {"upgraded_to": version, "states": len(after), "states_unchanged": True}
    (output / "report.json").write_text(json.dumps(report, indent=2))
    return report


def refuse(database: Path) -> dict[str, Any]:
    """Check that this tree rejects an upgraded database and leaves it alone."""
    from src.services.db_service import DatabaseService

    with tempfile.TemporaryDirectory(prefix="kraken-refusal-") as temp:
        copied = Path(shutil.copy2(database, Path(temp) / database.name))
        before = hashlib.sha256(copied.read_bytes()).hexdigest()
        message = ""
        with (
            patch.dict(os.environ, {"APPDATA": temp}),
            closing(DatabaseService(str(copied))) as service,
        ):
            try:
                service.connect()
            except Exception as exc:  # the refusal is the evidence
                message = str(exc)
        unchanged = hashlib.sha256(copied.read_bytes()).hexdigest() == before
    if not message:
        raise SystemExit("This build opened the upgraded world.")
    if not unchanged:
        raise SystemExit("This build changed the world while refusing it.")
    return {"refused": message, "unchanged": True}


def main() -> None:
    """Run one step and print its result."""
    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)
    first = steps.add_parser("upgrade")
    first.add_argument("world", type=Path)
    first.add_argument("output", type=Path)
    first.add_argument("--keep", type=Path)
    steps.add_parser("refuse").add_argument("database", type=Path)
    options = parser.parse_args()
    if options.step == "upgrade":
        keep = options.keep.resolve() if options.keep else None
        result = upgrade(options.world.resolve(), options.output.resolve(), keep)
    else:
        result = refuse(options.database.resolve())
    sys.stdout.write(json.dumps(result) + "\n")


if __name__ == "__main__":
    main()
