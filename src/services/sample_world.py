"""Install the sample world that ships with Kraken as an ordinary local world."""

import json
import logging
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from src.core.paths import get_executable_dir, get_resource_path
from src.core.world import World

logger = logging.getLogger(__name__)

SAMPLE_WORLD_NAME = "Northwatch Demo (Illustrated)"
SAMPLE_ARCHIVE = "sample_world/northwatch.zip"


class SampleWorldError(Exception):
    """Raised when the sample world cannot be installed."""


def find_sample_archive() -> Path | None:
    """Return the packaged sample, or the one last built in a source checkout."""
    candidates = (
        Path(get_resource_path(SAMPLE_ARCHIVE)),
        get_executable_dir() / "build" / SAMPLE_ARCHIVE,
    )
    return next((path for path in candidates if path.is_file()), None)


def install_sample_world(archive: Path, worlds_dir: Path) -> World:
    """Return the installed sample, unpacking a private copy when absent.

    An existing sample is opened as it is, so the user's changes to it survive.

    Args:
        archive: ZIP holding the contents of one complete world folder.
        worlds_dir: Folder that contains the user's worlds.

    Returns:
        The installed world.

    Raises:
        SampleWorldError: If the target is occupied or the archive is unusable.
    """
    destination = worlds_dir / SAMPLE_WORLD_NAME
    if destination.exists():
        return _load_installed(destination)

    try:
        with TemporaryDirectory(prefix=".sample-", dir=worlds_dir) as staging:
            staged = Path(staging) / "world"
            with ZipFile(archive) as bundle:
                bundle.extractall(staged)
            manifest_path = staged / "world.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            # Every installation is its own world, not a shared identity.
            manifest["id"] = str(uuid.uuid4())
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            if World.load(staged) is None:
                raise SampleWorldError("The sample world in this copy is incomplete.")
            try:
                staged.rename(destination)
            except OSError:
                # Another Kraken window may have installed the sample meanwhile.
                if not destination.exists():
                    raise
    except SampleWorldError:
        raise
    except Exception as exc:
        logger.exception("Could not install the sample world")
        raise SampleWorldError(f"The sample could not be unpacked: {exc}") from exc

    logger.info("Installed sample world at %s", destination)
    return _load_installed(destination)


def _load_installed(destination: Path) -> World:
    """Open the sample's folder, refusing anything else that uses its name."""
    world = World.load(destination)
    if world is None or world.name != SAMPLE_WORLD_NAME:
        raise SampleWorldError(
            f"This folder exists but does not hold the sample world:\n{destination}"
        )
    return world
