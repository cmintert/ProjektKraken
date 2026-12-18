#!/usr/bin/env python3
"""Backup Management CLI.

Provides command-line tools for creating, listing, and restoring backups.

Usage:
    python -m src.cli.backup create --database world.kraken --description "Pre-update"
    python -m src.cli.backup list --database world.kraken
    python -m src.cli.backup restore --database world.kraken --file "path/to/backup.kraken"
"""

import argparse
import logging
import sys
from pathlib import Path

from src.cli.utils import validate_database_path
from src.services.backup_service import BackupService, BackupType

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def create_backup(args: argparse.Namespace) -> int:
    """Create a new backup."""
    try:
        service = BackupService()
        service.set_database_path(args.database)

        desc = args.description or "Manual backup via CLI"
        backup = service.create_backup(backup_type=BackupType.MANUAL, description=desc)

        if backup:
            print(f"OK Backup created successfully: {backup.backup_path}")
            return 0
        else:
            print("ERROR Backup creation failed.", file=sys.stderr)
            return 1

    except Exception as e:
        logger.error(f"Failed to create backup: {e}")
        if args.verbose:
            raise
        return 1


def list_backups(args: argparse.Namespace) -> int:
    """List available backups."""
    try:
        service = BackupService()
        database = getattr(args, "database", None)
        if database:
            service.set_database_path(database)
        backups = service.list_backups(current_only=bool(database))

        if not backups:
            print("No backups found.")
            return 0

        print(f"\nFound {len(backups)} backup(s):\n")
        print(f"{'Type':<10} {'Date':<20} {'Size':<10} {'Filename'}")
        print("-" * 60)

        for backup in backups:
            date_text = backup.timestamp.strftime("%Y-%m-%d %H:%M:%S")
            size_mb = backup.size / (1024 * 1024)
            print(
                f"{backup.backup_type.value:<10} {date_text:<20} "
                f"{size_mb:>6.2f} MB  {backup.backup_path.name}"
                f"  [{backup.status or backup.source_id[:12] or 'unassigned'}]"
            )
        print()
        return 0

    except Exception as e:
        logger.error(f"Failed to list backups: {e}")
        if args.verbose:
            raise
        return 1


def restore_backup(args: argparse.Namespace) -> int:
    """Restore from a backup."""
    try:
        service = BackupService()
        # We don't set db path here needed for restore target,
        # but the service restore_backup method takes target_path.

        backup_file = Path(args.file)
        if not backup_file.exists():
            print(f"ERROR Backup file not found: {backup_file}", file=sys.stderr)
            return 1

        target_path = Path(args.database)

        if not args.force:
            print(f"WARNING: This will overwrite the database at: {target_path}")
            if input("Are you sure? (y/n): ").lower() != "y":
                return 0

        success = service.restore_backup(backup_file, target_path)

        if success:
            print(f"OK Database restored successfully to: {target_path}")
            return 0
        else:
            print("ERROR Restore failed.", file=sys.stderr)
            return 1

    except Exception as e:
        logger.error(f"Failed to restore backup: {e}")
        if args.verbose:
            raise
        return 1


def register_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore
    """Register backup subcommands with a parent subparsers group.

    Args:
        subparsers: The subparsers action group from a parent ArgumentParser.

    """
    # Create
    create_p = subparsers.add_parser("create", help="Create a manual backup")
    create_p.add_argument("--database", "-d", required=True)
    create_p.add_argument("--description", "-m", help="Backup description")
    create_p.set_defaults(func=create_backup)

    # List
    list_p = subparsers.add_parser("list", help="List available backups")
    scope = list_p.add_mutually_exclusive_group(required=True)
    scope.add_argument("--database", "-d", default=argparse.SUPPRESS)
    scope.add_argument("--all", action="store_true", help="List backups for all worlds")
    list_p.set_defaults(func=list_backups)

    # Restore
    restore_p = subparsers.add_parser("restore", help="Restore from backup")
    restore_p.add_argument(
        "--database", "-d", required=True, help="Target database path"
    )
    restore_p.add_argument("--file", "-f", required=True, help="Path to backup file")
    restore_p.add_argument("--force", action="store_true", help="Skip confirmation")
    restore_p.set_defaults(func=restore_backup)


def main() -> None:
    """Main CLI entry point for backup tools."""
    parser = argparse.ArgumentParser(description="Manage ProjektKraken backups")
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose logging"
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    register_commands(subparsers)

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    if getattr(args, "database", None):
        # Only restore may target a database that does not exist yet.
        if not validate_database_path(
            args.database, allow_create=args.command == "restore"
        ):
            sys.exit(1)

    if hasattr(args, "func"):
        sys.exit(args.func(args))
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
