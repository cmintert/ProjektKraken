"""Backup Service Module.

Handles automated backup operations, restoration, and retention policies.
"""

import logging
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, List, Optional

try:
    from PySide6.QtCore import QThread, QTimer, Signal

    HAS_QT = True
except ImportError:
    HAS_QT = False
    # logger not yet defined; use print for ImportError case
    print("Qt not available - backup service will run without auto-backup timer")

from src.core.backup_config import BackupConfig
from src.core.paths import get_backup_directory
from src.services import backup_catalog as catalog
from src.services.backup_catalog import (
    BackupMetadata as BackupMetadata,
)
from src.services.backup_catalog import (
    BackupType as BackupType,
)
from src.services.database_restore_service import (
    DatabaseRestoreService,
    RestoreResult,
    snapshot_database,
    verify_database,
)

logger = logging.getLogger(__name__)


if HAS_QT:

    class QtBackupWorker(QThread):
        """Background worker thread for backup operations.

        Prevents blocking the UI during backup/restore operations.
        """

        backup_completed = Signal(bool, str)  # success, message
        backup_progress = Signal(str)  # progress message

        def __init__(
            self,
            db_path: Path,
            backup_path: Path,
            operation: str = "backup",
        ) -> None:
            """Initializes the backup worker.

            Args:
                db_path: Path to the database file.
                backup_path: Path where backup will be saved or restored from.
                operation: Operation type ('backup' or 'restore').

            """
            super().__init__()
            self.db_path = db_path
            self.backup_path = backup_path
            self.operation = operation

        def run(self) -> None:
            """Runs the backup/restore operation in background thread."""
            try:
                if self.operation == "backup":
                    self._perform_backup()
                elif self.operation == "restore":
                    self._perform_restore()
                else:
                    raise ValueError(f"Unknown operation: {self.operation}")
            except Exception as e:
                logger.error(f"Backup operation failed: {e}", exc_info=True)
                self.backup_completed.emit(False, str(e))

        def _perform_backup(self) -> None:
            """Performs the backup operation."""
            self.backup_progress.emit("Creating backup...")

            # Create temporary file
            temp_path = self.backup_path.parent / f".{self.backup_path.name}.tmp"

            try:
                # Copy database file
                snapshot_database(self.db_path, temp_path)

                # Atomically rename temp file to final backup
                temp_path.replace(self.backup_path)

                self.backup_progress.emit("Backup created successfully")
                self.backup_completed.emit(True, str(self.backup_path))

            except Exception:
                # Intentionally bare: Clean up temp file on error, then re-raise
                # for caller to handle (cleanup-only exception handler)
                if temp_path.exists():
                    temp_path.unlink()
                raise

        def _perform_restore(self) -> None:
            """Performs the restore operation."""
            self.backup_progress.emit("Restoring from backup...")

            result = DatabaseRestoreService().restore(
                self.backup_path, self.db_path, self.backup_path.parent
            )
            self.backup_completed.emit(
                result.success, result.error or "Restore completed"
            )

    BackupWorker: Any = QtBackupWorker

else:

    class UnavailableBackupWorker:
        """Unavailable worker placeholder for installations without Qt."""

        def __init__(self, *args: object, **kwargs: object) -> None:
            """Reject worker construction when Qt is unavailable."""
            raise RuntimeError("Qt is required to create a BackupWorker")

    BackupWorker = UnavailableBackupWorker


class BackupService:
    """Main backup service handling all backup operations.

    Provides automated backup scheduling, manual backups, restoration, integrity
    verification, and retention policy enforcement.
    """

    def __init__(self, config: Optional[BackupConfig] = None) -> None:
        """Initializes the backup service.

        Args:
            config: Backup configuration (uses defaults if not provided).

        """
        self.config = config or BackupConfig()
        self._auto_backup_timer: Optional[QTimer] = None
        self._world_id = ""
        self._current_db_path: Optional[Path] = None
        self.last_restore_result = RestoreResult()

        # Ensure backup directory exists at service startup
        self._ensure_backup_directory_exists()

        logger.info("BackupService initialized")

    def _ensure_backup_directory_exists(self) -> None:
        """Ensures the backup directory and its subdirectories exist.

        Creates the main backup directory and subdirectories for each backup type (auto,
        daily, weekly, manual).
        """
        import os

        # Get the base backup directory
        if self.config.backup_dir:
            backup_dir = Path(self.config.backup_dir)
        else:
            backup_dir = get_backup_directory()

        # Create base directory and all subdirectories for backup types
        subdirs = ["auto", "daily", "weekly", "manual"]
        for subdir in subdirs:
            subdir_path = backup_dir / subdir
            try:
                os.makedirs(str(subdir_path), exist_ok=True)
                logger.debug(f"Ensured backup subdirectory exists: {subdir_path}")
            except OSError as e:
                logger.error(f"Failed to create backup subdirectory {subdir_path}: {e}")

    def set_database_path(self, db_path: str, world_id: str = "") -> None:
        """Sets the current database path for backup operations.

        Args:
            db_path: Path to the database file.

        """
        self._world_id = world_id
        self._current_db_path = Path(db_path) if db_path != ":memory:" else None
        logger.debug(f"Database path set to: {self._current_db_path}")

    def update_config(self, config: BackupConfig) -> None:
        """Updates the backup configuration at runtime.

        Applies new settings and restarts auto-backup if interval changed.

        Args:
            config: New backup configuration to apply.

        """
        old_enabled = self.config.enabled
        old_interval = self.config.auto_save_interval_minutes

        self.config = config
        logger.info(
            f"Backup config updated: enabled={config.enabled}, "
            f"interval={config.auto_save_interval_minutes}min"
        )

        # Handle auto-backup state changes
        if config.enabled:
            if not old_enabled or old_interval != config.auto_save_interval_minutes:
                # Restart with new interval
                self.stop_auto_backup()
                self.start_auto_backup(config.auto_save_interval_minutes)
        else:
            # Backup disabled - stop timer
            self.stop_auto_backup()

    def create_backup(
        self,
        db_path: Optional[Path] = None,
        backup_type: BackupType = BackupType.MANUAL,
        description: str = "",
    ) -> Optional[BackupMetadata]:
        """Creates a backup of the database.

        Args:
            db_path: Path to database file (uses current if not specified).
            backup_type: Type of backup to create.
            description: Optional description for manual backups.

        Returns:
            BackupMetadata: Metadata for the created backup, or None on failure.

        """
        if db_path is None:
            db_path = self._current_db_path

        if db_path is None or not db_path.exists():
            logger.error("Cannot create backup: database path not set or doesn't exist")
            return None

        try:
            with catalog.locked(self._root):
                return self._publish(db_path, backup_type, description)
        except Exception:
            logger.exception("Failed to publish backup of %s", db_path)
            return None

    @property
    def _root(self) -> Path:
        return self.config.backup_dir or get_backup_directory()

    def _source(self, path: Path) -> str:
        return catalog.source_key(
            path, self._world_id if path == self._current_db_path else ""
        )

    def _limit(self, kind: BackupType) -> int:
        return {
            BackupType.AUTO_SAVE: self.config.auto_save_retention_count,
            BackupType.DAILY: self.config.daily_retention_count,
            BackupType.WEEKLY: self.config.weekly_retention_count,
            BackupType.MANUAL: self.config.manual_retention_count,
        }[kind]

    def _publish(
        self, database: Path, kind: BackupType, description: str
    ) -> BackupMetadata:
        source = self._source(database)
        folder = catalog.directory(self._root, kind)
        unlimited = kind == BackupType.MANUAL and self._limit(kind) == -1
        # Unlimited manual history can be large. Only duplicates need hashing
        # during publication when there is no expiry decision to make.
        rows = catalog.read_index(
            folder, kind, source=source, duplicates_only=unlimited
        )
        now = datetime.now()
        label = "".join(c for c in description if c.isalnum() or c in "_ -")[:30]
        name = f"{database.stem[:48]}_{kind.value}_{now:%Y%m%d_%H%M%S}"
        if label and kind == BackupType.MANUAL:
            name += f"_{label}"
        path = folder / f"{name}_{source[:12]}_{uuid.uuid4().hex}.kraken"
        with TemporaryDirectory(dir=folder) as stage:
            temp = Path(stage) / "snapshot"
            snapshot_database(database, temp)
            row = BackupMetadata(
                path,
                kind,
                now,
                temp.stat().st_size,
                catalog.checksum(temp),
                description,
                source,
            )
            if path.exists() or path.is_symlink():
                raise FileExistsError(str(path))
            temp.replace(path)
        rows.append(row)
        catalog.write_index(folder, rows)
        if self.config.external_backup_path:
            self._copy_to_external(path, kind)
        try:
            catalog.prune(folder, rows, source, self._limit(kind), row)
        except OSError:
            logger.exception("Backup published but retention cleanup failed")
        return row

    def restore_backup(
        self, backup_path: Path, target_path: Optional[Path] = None
    ) -> bool:
        """Restores a database from a backup.

        Args:
            backup_path: Path to the backup file to restore.
            target_path: Path to restore to (uses current DB if not specified).

        Returns:
            bool: True if restore was successful, False otherwise.

        Note:
            All clients of the target database must be closed before calling.
            The GUI coordinator handles shutdown and restart. The outcome's
            verified safety snapshot is available in ``last_restore_result``.

        """
        self.last_restore_result = RestoreResult(error="Restore has not completed")
        if target_path is None:
            target_path = self._current_db_path

        if target_path is None:
            logger.error("Cannot restore: target path not set")
            return False

        if not backup_path.exists():
            logger.error(f"Backup file not found: {backup_path}")
            return False

        directory = self.config.backup_dir or get_backup_directory()
        if not backup_path.resolve().is_relative_to(directory.resolve()):
            raise ValueError(
                "Security Violation: Backup must be inside the configured "
                "backup directory"
            )
        self.last_restore_result = DatabaseRestoreService().restore(
            backup_path, target_path, directory
        )
        return self.last_restore_result.success

    def list_backups(
        self, backup_type: Optional[BackupType] = None, *, current_only: bool = False
    ) -> List[BackupMetadata]:
        """List all snapshots, optionally limiting known sources to the selected world."""
        if current_only and self._current_db_path is None:
            raise ValueError("Select a database before filtering backups")
        source = (
            self._source(self._current_db_path)
            if current_only and self._current_db_path
            else ""
        )
        with catalog.locked(self._root):
            rows = [
                row
                for kind in BackupType
                if backup_type is None or backup_type == kind
                for row in catalog.read_index(
                    catalog.directory(self._root, kind), kind, strict=False
                )
                if not source or not row.source_id or row.source_id == source
            ]
        return sorted(rows, key=lambda row: row.timestamp, reverse=True)

    def verify_backup(self, backup_path: Path) -> bool:
        """Check an existing snapshot without creating or changing it."""
        try:
            verify_database(backup_path)
            return True
        except (sqlite3.Error, ValueError, OSError):
            logger.exception("Backup verification failed for %s", backup_path)
            return False

    def cleanup_old_backups(self) -> None:
        """Apply retention only to the selected world."""
        if self._current_db_path is None:
            return
        source = self._source(self._current_db_path)
        with catalog.locked(self._root):
            for kind in BackupType:
                folder = catalog.directory(self._root, kind)
                rows = catalog.read_index(folder, kind, source=source)
                catalog.prune(folder, rows, source, self._limit(kind))

    def start_auto_backup(self, interval_minutes: Optional[int] = None) -> None:
        """Starts the automated backup timer.

        Args:
            interval_minutes: Backup interval (uses config default if not specified).

        """
        if not HAS_QT:
            logger.warning("Qt not available, auto-backup timer not started")
            return

        if not self.config.enabled:
            logger.info("Auto-backup is disabled in configuration")
            return

        if interval_minutes is None:
            interval_minutes = self.config.auto_save_interval_minutes

        if self._auto_backup_timer is not None:
            self.stop_auto_backup()

        from PySide6.QtCore import QTimer

        self._auto_backup_timer = QTimer()
        self._auto_backup_timer.timeout.connect(self._perform_auto_backup)
        self._auto_backup_timer.start(interval_minutes * 60 * 1000)  # Convert to ms

        logger.info(f"Auto-backup started with {interval_minutes} minute interval")

    def stop_auto_backup(self) -> None:
        """Stops the automated backup timer."""
        if self._auto_backup_timer is not None:
            self._auto_backup_timer.stop()
            self._auto_backup_timer = None
            logger.info("Auto-backup stopped")

    def _perform_auto_backup(self) -> None:
        """Internal method called by timer to perform auto-backup."""
        if self._current_db_path:
            self.create_backup(backup_type=BackupType.AUTO_SAVE)

    def _copy_to_external(self, backup_path: Path, backup_type: BackupType) -> None:
        """Copies a backup to an external location if configured.

        Args:
            backup_path: Path to the backup file.
            backup_type: Type of backup.

        """
        if not self.config.external_backup_path:
            return

        try:
            external_dir = self.config.external_backup_path / backup_type.value
            external_dir.mkdir(parents=True, exist_ok=True)

            external_path = external_dir / backup_path.name
            if external_path.resolve() == backup_path.resolve():
                return
            with TemporaryDirectory(dir=external_dir) as stage:
                temp = Path(stage) / "snapshot"
                shutil.copy2(backup_path, temp)
                if external_path.exists() or external_path.is_symlink():
                    raise FileExistsError(str(external_path))
                temp.replace(external_path)

            logger.info(f"Copied backup to external location: {external_path}")
        except Exception as e:
            logger.error(f"Failed to copy backup to external location: {e}")
