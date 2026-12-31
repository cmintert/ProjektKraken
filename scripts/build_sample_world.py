"""Build the Northwatch archive that the Windows package ships.

Run with ``python -m scripts.build_sample_world``. The archive goes to
``build/sample_world/northwatch.zip``, where a source checkout also finds it.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.create_demo_world import create_demo_world
from src.services.sample_world import SAMPLE_ARCHIVE

logger = logging.getLogger(__name__)
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "build" / SAMPLE_ARCHIVE
# Generator evidence for the tests, of no use to a reader of the sample.
EXCLUDED = {"demo-index.json"}


def build_sample_archive(output: Path) -> Path:
    """Create a fresh sample world and store its folder contents as a ZIP."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="kraken-sample-") as temporary:
        world = create_demo_world(Path(temporary) / "world")
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for path in sorted(world.path.rglob("*")):
                relative = path.relative_to(world.path)
                if relative.as_posix() not in EXCLUDED:
                    archive.write(path, relative)
    return output


def main() -> None:
    """Write the archive to the default or a chosen location."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    logging.basicConfig(level=logging.INFO)
    logger.info("Sample ready: %s", build_sample_archive(parser.parse_args().output))


if __name__ == "__main__":
    main()
