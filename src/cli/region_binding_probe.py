"""Offline packaged probe for borders that follow an Event.

A region on each of two maps follows one Event. The probe moves the Event in one
reviewed step, deletes it, and undoes and redoes both. After every step it reopens
the database and compares each stored state exactly.
"""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from src.commands.base_command import BaseCommand, CommandResult
from src.commands.event_commands import DeleteEventCommand, UpdateEventCommand
from src.commands.event_timing_commands import ApplyEventTimingPlanCommand
from src.commands.event_timing_intents import request_for_command
from src.commands.feature_geometry_commands import (
    ReplaceFeatureGeometryStatesCommand,
)
from src.core.backup_config import BackupConfig
from src.core.event_binding import EventBinding
from src.core.events import Event
from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map
from src.core.marker import Marker
from src.core.region_geometry import RegionPolygon, feature_anchor
from src.services.backup_service import BackupService
from src.services.db_service import DatabaseService
from src.services.event_timing.planning import prepare_change
from src.services.event_timing.store import capture, register

_EVENT_ID = "package-probe-treaty"
_REGIONS = ("package-probe-bound-1", "package-probe-bound-2")
_EVENT_DATE = 100.0
_MOVED_DATE = 200.0
_DURATION = 10.0
# Two days, three hours and five seconds after the end of the Event.
_OFFSET_SECONDS = 2 * 86400 + 3 * 3600 + 5
_LINK = EventBinding(_EVENT_ID, "end", _OFFSET_SECONDS)
_BASE = RegionPolygon(((0.1, 0.1), (0.4, 0.1), (0.4, 0.4))).to_geometry()
_DATED = RegionPolygon(((0.1, 0.1), (0.7, 0.1), (0.7, 0.7))).to_geometry()

# Each region's stored states, as the repository snapshots them.
_States = dict[str, list[dict[str, Any]]]


@dataclass(frozen=True)
class _Snapshot:
    """The Event and every dated state, as read back from the database."""

    event: dict[str, Any] | None
    states: _States


def probe_event_bound_geometry() -> dict[str, object]:
    """Bind, move, delete, undo, redo, restore and reopen followed borders.

    Raises:
        RuntimeError: If any step loses a state, a date or a link.
    """
    with TemporaryDirectory(prefix="kraken-binding-probe-") as temp:
        db_path = Path(temp) / "bound.kraken"
        _create(db_path)
        bound = _read(db_path)
        _expect_dates(bound, _EVENT_DATE, linked=True, step="binding")

        backups = BackupService(BackupConfig(backup_dir=Path(temp) / "backups"))
        backup = backups.create_backup(db_path, description="binding probe")
        if backup is None or not backups.verify_backup(backup.backup_path):
            raise RuntimeError("Packaged binding backup failed.")

        retime = _retime(db_path)
        moved = _read(db_path)
        _expect_dates(moved, _MOVED_DATE, linked=True, step="moving the Event")
        _round_trip(db_path, retime, before=bound, after=moved, step="retime")

        delete = DeleteEventCommand(_EVENT_ID)
        _run(db_path, delete.execute, "deleting the Event")
        unlinked = _read(db_path)
        if unlinked.event is not None:
            raise RuntimeError("Packaged followed Event was not deleted.")
        _expect_dates(unlinked, _MOVED_DATE, linked=False, step="deletion")
        _round_trip(db_path, delete, before=moved, after=unlinked, step="deletion")

        if not backups.restore_backup(backup.backup_path, db_path):
            raise RuntimeError(
                f"Packaged binding restore failed: {backups.last_restore_result.error}"
            )
        _expect(db_path, bound, "backup restore")
    return {
        "maps": len(_REGIONS),
        "offset_seconds": _OFFSET_SECONDS,
        "moved_in_one_step": True,
        "undo_redo": True,
        "deletion_unlinked": True,
        "backup_restored": True,
    }


def _date_for(event_date: float) -> float:
    """Return the followed end plus the offset, converted to a number once."""
    return float(
        Fraction(event_date) + Fraction(_DURATION) + Fraction(_OFFSET_SECONDS, 86400)
    )


def _timing(start: float) -> dict[str, Any]:
    timing = {
        "start": {"kind": "manual", "instant": start},
        "end": {"kind": "manual", "instant": start + _DURATION},
        "end_mode": "independent",
    }
    return {"_temporal_v2": {"schema": 2, "timing": timing}}


def _create(db_path: Path) -> None:
    """Store one Event and a region on each of two maps that follows it."""
    x, y = feature_anchor(_DATED)
    with closing(DatabaseService(str(db_path))) as service:
        service.connect()
        service.insert_event(
            Event(
                id=_EVENT_ID,
                name="Probe treaty",
                lore_date=None,
                attributes=_timing(_EVENT_DATE),
            )
        )
        for region in _REGIONS:
            map_obj = Map(name=region, image_path="probe.png")
            service.insert_map(map_obj)
            base_x, base_y = feature_anchor(_BASE)
            service.insert_marker(
                Marker(
                    id=region,
                    map_id=map_obj.id,
                    object_id=region,
                    object_type="entity",
                    x=base_x,
                    y=base_y,
                    feature_type="region",
                    geometry=_BASE,
                )
            )
            state = FeatureGeometryState(
                region,
                _date_for(_EVENT_DATE),
                _DATED,
                x,
                y,
                id=f"{region}-state",
                event_binding=_LINK,
            )
            command = ReplaceFeatureGeometryStatesCommand(
                map_obj.id, region, [], [state.to_dict()]
            )
            result = command.execute(service)
            if not result.success:
                raise RuntimeError(f"Packaged binding failed: {result.message}")


def _retime(db_path: Path) -> ApplyEventTimingPlanCommand:
    """Move the Event through the same reviewed plan the application uses."""
    update = UpdateEventCommand(_EVENT_ID, {"attributes": _timing(_MOVED_DATE)})
    with closing(DatabaseService(str(db_path))) as service:
        service.connect()
        snapshot = capture(service)
        plan = prepare_change(snapshot, request_for_command(update, snapshot))
        borders = {
            item["border"]["marker_id"]: item["border"]["outcome"]
            for item in plan.consequences
            if item["kind"] == "border"
        }
        if plan.errors or borders != dict.fromkeys(_REGIONS, "moves"):
            raise RuntimeError(f"Packaged retime review failed: {borders}")
        register(service, plan)
        command = ApplyEventTimingPlanCommand(update, plan.identity, plan.fingerprint)
        result = command.execute(service)
    if not result.success:
        raise RuntimeError(f"Packaged retime failed: {result.message}")
    return command


def _round_trip(
    db_path: Path,
    command: ApplyEventTimingPlanCommand | DeleteEventCommand,
    *,
    before: _Snapshot,
    after: _Snapshot,
    step: str,
) -> None:
    """Undo and redo through stored history, then leave the change applied."""
    command = _stored(command)
    _run(db_path, command.undo, f"undoing {step}")
    _expect(db_path, before, f"undoing {step}")
    command = _stored(command)
    _run(db_path, command.execute, f"redoing {step}")
    _expect(db_path, after, f"redoing {step}")


def _stored[C: BaseCommand](command: C) -> C:
    """Rebuild a command from what history keeps of it."""
    restored = cast("C", type(command).from_dict(command.to_dict()))
    restored.restore_base_state(command.base_state_dict())
    return restored


def _run(
    db_path: Path,
    action: Callable[[DatabaseService], CommandResult | None],
    step: str,
) -> None:
    with closing(DatabaseService(str(db_path))) as service:
        service.connect()
        result = action(service)
    if result is not None and not result.success:
        raise RuntimeError(f"Packaged {step} failed: {result.message}")


def _read(db_path: Path) -> _Snapshot:
    """Reopen read-only, so nothing comes from the writing connection."""
    with closing(DatabaseService(str(db_path), read_only=True)) as service:
        service.connect()
        event = service.get_event(_EVENT_ID)
        repo = service.feature_geometry_repo
        states = {region: repo.snapshot_by_marker(region) for region in _REGIONS}
    return _Snapshot(event.to_dict() if event else None, states)


def _expect(db_path: Path, expected: _Snapshot, step: str) -> None:
    if _read(db_path) != expected:
        raise RuntimeError(f"Packaged followed borders changed after {step}.")


def _expect_dates(
    snapshot: _Snapshot, event_date: float, *, linked: bool, step: str
) -> None:
    """Check each region's one state: its date, outline and link."""
    link = _LINK.to_dict() if linked else None
    for region in _REGIONS:
        rows = snapshot.states[region]
        if (
            len(rows) != 1
            or rows[0]["effective_date"] != _date_for(event_date)
            or rows[0]["geometry"] != _DATED
            or rows[0].get("event_binding") != link
        ):
            raise RuntimeError(f"Packaged followed border is wrong after {step}.")
