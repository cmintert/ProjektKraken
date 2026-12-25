"""Verify a trusted Windows build ZIP before publishing its checksum."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

from scripts.build_help import ROOT, check_package
from src.core.help_bundle import file_hash


def verify_archive(archive: ZipFile, package: Path) -> None:
    """Compare every Help payload and build identity with validated staging."""
    root = package / "_internal/help"
    expected = {
        path.relative_to(package.parent).as_posix(): file_hash(path)
        for path in [package / "build-info.json", *root.rglob("*")]
        if path.is_file()
    }
    for member in archive.infolist():
        name = member.filename.replace("\\", "/")
        if member.is_dir() or not (
            name.startswith(f"{package.name}/_internal/help/")
            or name == f"{package.name}/build-info.json"
        ):
            continue
        if hashlib.sha256(archive.read(member)).hexdigest() != expected.pop(name, None):
            raise ValueError(f"Unexpected, duplicate or changed ZIP resource: {name}")
    if expected:
        raise ValueError(f"Missing ZIP resources: {sorted(expected)}")


def probe_archive(archive: ZipFile, output: Path) -> None:
    """Run only on trusted local builds. Exercise frozen Qt from an empty cwd."""
    with tempfile.TemporaryDirectory(prefix="pk-") as directory:
        base = Path(directory)
        archive.extractall(base)
        package = base / "ProjektKraken"
        info = json.loads((package / "build-info.json").read_text("utf-8-sig"))
        cwd = base / "work"
        cwd.mkdir()
        output.mkdir(parents=True, exist_ok=True)
        for scale in ("1", "1.5"):
            report = cwd / f"help-{scale}.json"
            subprocess.run(
                [package / "ProjektKraken.exe", "--help-bundle-smoke-report", report],
                cwd=cwd,
                env={
                    **os.environ,
                    "QT_SCALE_FACTOR": scale,
                    "QT_QPA_PLATFORM": "offscreen",
                },
                timeout=120,
                check=True,
            )
            result = json.loads(report.read_text("utf-8"))
            evidence = result["help_evidence"]
            if not (
                result["success"]
                and evidence["version"] == info["version"]
                and evidence["revision"] == info["commit"]
                and evidence["source_dirty"] == info["source_dirty"]
                and evidence["manifest_sha256"] == info["help_manifest_sha256"]
                and evidence["pages"] > 0
                and evidence["search_documents"] > 0
                and evidence["rendered_characters"] > 0
            ):
                raise ValueError(f"Invalid packaged Help evidence at scale {scale}")
            (output / report.name).write_bytes(report.read_bytes())


def main() -> None:
    """Check the build candidate and optionally run the packaged application."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("package", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    check_package(ROOT, args.package)
    with ZipFile(args.archive) as archive:
        verify_archive(archive, args.package)
        if args.reports:
            probe_archive(archive, args.reports)


if __name__ == "__main__":
    main()
