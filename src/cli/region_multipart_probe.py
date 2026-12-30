"""Offline packaged probe for a region with a lake, an island and an islet."""

from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from src.commands.base_command import CommandResult
from src.commands.feature_geometry_commands import UpdateFeatureBaseGeometryCommand
from src.core.backup_config import BackupConfig
from src.core.feature_geometry_state import FeatureGeometryState
from src.core.map import Map
from src.core.marker import Marker
from src.core.region_geometry import Geometry, RegionPolygon, feature_anchor
from src.core.region_multipart import RegionGeometry
from src.core.spatial_geometry import SpatialGeometry, relate_geometries
from src.services.backup_service import BackupService
from src.services.db_service import DatabaseService

_REGION_ID = "package-probe-multipart"
_STATE_DATE = 1220.0


def _box(x0: float, y0: float, x1: float, y1: float) -> RegionPolygon:
    return RegionPolygon(((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


_MAINLAND = _box(0.05, 0.05, 0.65, 0.65)
_LAKE = _box(0.15, 0.15, 0.55, 0.55)
_ISLAND = _box(0.3, 0.3, 0.4, 0.4)
_ISLET = _box(0.8, 0.8, 0.9, 0.9)
# Neither position nor size sorts this way, so a reordered result shows up.
_MULTIPART = RegionGeometry(
    (_ISLET, RegionPolygon(_MAINLAND.outer, (_LAKE.outer,)), _ISLAND)
).to_geometry()
_ONE_PART = _MAINLAND.to_geometry()


def probe_multipart_region() -> dict[str, object]:
    """Save, reopen, undo, redo and restore a multipart region from a backup.

    Raises:
        RuntimeError: If any step loses the region, its ID or its part order.
    """
    with TemporaryDirectory(prefix="kraken-multipart-probe-") as temp:
        db_path = Path(temp) / "parts.kraken"
        command = _create(db_path)
        _run(db_path, command.execute)
        _expect(db_path, _MULTIPART, "saving and reopening")

        backups = BackupService(BackupConfig(backup_dir=Path(temp) / "backups"))
        backup = backups.create_backup(db_path, description="multipart probe")
        if backup is None or not backups.verify_backup(backup.backup_path):
            raise RuntimeError("Packaged multipart backup failed.")

        command = UpdateFeatureBaseGeometryCommand.from_dict(command.to_dict())
        _run(db_path, command.undo)
        _expect(db_path, _ONE_PART, "undo")
        _run(db_path, command.execute)
        _expect(db_path, _MULTIPART, "redo")

        _run(db_path, command.undo)
        if not backups.restore_backup(backup.backup_path, db_path):
            raise RuntimeError(
                f"Packaged multipart restore failed: {backups.last_restore_result.error}"
            )
        relations = _expect(db_path, _MULTIPART, "backup restore")
    return {
        "parts": len(RegionGeometry.from_geometry(_MULTIPART).parts),
        "same_id_and_part_order": True,
        "undo_redo": True,
        "backup_restored": True,
        "relations": relations,
    }


def _create(db_path: Path) -> UpdateFeatureBaseGeometryCommand:
    """Store a region of one part and return the edit that adds the others."""
    x, y = feature_anchor(_ONE_PART)
    with closing(DatabaseService(str(db_path))) as service:
        service.connect()
        map_obj = Map(name="Multipart probe", image_path="probe.png")
        service.insert_map(map_obj)
        service.insert_marker(
            Marker(
                id=_REGION_ID,
                map_id=map_obj.id,
                object_id=_REGION_ID,
                object_type="entity",
                x=x,
                y=y,
                feature_type="region",
                geometry=_ONE_PART,
            )
        )
        new_x, new_y = feature_anchor(_MULTIPART)
        service.feature_geometry_repo.replace_marker_states(
            _REGION_ID,
            [FeatureGeometryState(_REGION_ID, _STATE_DATE, _MULTIPART, new_x, new_y)],
        )
    return UpdateFeatureBaseGeometryCommand(
        _REGION_ID,
        {"geometry": _ONE_PART, "x": x, "y": y},
        {"geometry": _MULTIPART, "x": new_x, "y": new_y},
    )


def _run(db_path: Path, action: Callable[[DatabaseService], CommandResult]) -> None:
    with closing(DatabaseService(str(db_path))) as service:
        service.connect()
        result = action(service)
    if not result.success:
        raise RuntimeError(f"Packaged multipart edit failed: {result.message}")


def _expect(db_path: Path, geometry: Geometry, step: str) -> dict[str, str]:
    """Reopen read-only and compare the Base and dated outlines exactly."""
    with closing(DatabaseService(str(db_path), read_only=True)) as service:
        service.connect()
        marker = service.get_marker(_REGION_ID)
        states = service.feature_geometry_repo.get_states(_REGION_ID)
    if marker is None or marker.geometry != geometry:
        raise RuntimeError(f"Packaged multipart region changed after {step}.")
    if [state.geometry for state in states] != [_MULTIPART]:
        raise RuntimeError(f"Packaged dated multipart region changed after {step}.")
    region = SpatialGeometry.from_feature(
        marker.feature_type, marker.x, marker.y, marker.geometry
    )
    if region is None:
        raise RuntimeError(f"Packaged multipart region is unreadable after {step}.")
    relations: dict[str, str] = {
        name: relate_geometries(SpatialGeometry("point", (point,)), region).kind
        for name, point in (
            ("lake", (0.2, 0.2)),
            ("island", (0.35, 0.35)),
            ("islet", (0.85, 0.85)),
        )
    }
    if geometry == _MULTIPART and relations != {
        "lake": "separate",
        "island": "inside",
        "islet": "inside",
    }:
        raise RuntimeError(f"Packaged island in a lake failed after {step}.")
    return relations
