"""Start a fresh Kraken process after this one has released its resources."""

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QProcess

logger = logging.getLogger(__name__)

RELAUNCH_PROPERTY = "krakenRelaunch"
# Other options are for one start only, such as resetting settings.
_KEPT_OPTIONS = frozenset({"--diagnostics"})


def request_relaunch(app: QCoreApplication) -> None:
    """Ask the entry point to start Kraken again once cleanup is complete."""
    app.setProperty(RELAUNCH_PROPERTY, True)


def relaunch_requested(app: QCoreApplication) -> bool:
    """Return whether an accepted world switch asked for a new process."""
    return bool(app.property(RELAUNCH_PROPERTY))


def relaunch_command(argv: list[str]) -> tuple[str, list[str], str]:
    """Return program, arguments and working directory for the same build."""
    kept = [option for option in argv[1:] if option in _KEPT_OPTIONS]
    if getattr(sys, "frozen", False):
        return sys.executable, kept, str(Path(sys.executable).parent)
    root = Path(__file__).resolve().parents[2]
    return sys.executable, ["-m", "src.app.main", *kept], str(root)


def relaunch() -> bool:
    """Start the new process; tell the user when that is not possible."""
    # A packaged child must unpack its own environment, not reuse this process's.
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    program, arguments, directory = relaunch_command(sys.argv)
    started = QProcess.startDetached(program, arguments, directory)
    # PySide returns (started, process id) for this overload.
    ok, pid = started if isinstance(started, tuple) else (started, None)
    if ok:
        logger.info("Restarted Kraken as process %s", pid)
        return True
    command = f"Program: {program}\nArguments: {arguments}\nFolder: {directory}"
    logger.error("Kraken could not restart itself\n%s", command)
    from src.app.startup_check import report_startup_failure

    report_startup_failure(
        "Kraken switched worlds but could not restart itself.\n\n"
        "Start Kraken again to open the selected world.",
        command,
    )
    return False
