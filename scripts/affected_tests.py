"""Run the tests that import production modules changed since a base commit.

The fast regression selects by marker, so an unmarked test with an outdated fake
window or editor would otherwise first fail in the full regression on GitHub.
"""

from __future__ import annotations

import argparse
import ast
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The fast regression already runs these, so they are not run a second time.
MARKERS = "not smoke and not ci_fast"
NO_TESTS_SELECTED = 5


def changed_paths(base_ref: str, root: Path = ROOT) -> list[str]:
    """Return source and test files that differ between the base and HEAD."""
    result = subprocess.run(
        [
            "git",
            "-c",
            f"safe.directory={root.as_posix()}",
            "diff",
            "--name-only",
            "--no-renames",
            base_ref,
            "HEAD",
            "--",
            "src",
            "tests",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return [path for path in result.stdout.splitlines() if path.endswith(".py")]


def imported_names(source: str) -> set[str]:
    """Return every dotted name that a test imports or names in a string."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # Patch targets such as "src.app.main_window.QMessageBox".
            parts = node.value.split(".")
            if parts[0] == "src":
                names.update(".".join(parts[:end]) for end in range(2, len(parts) + 1))
    return names


def select_tests(changed: list[str], root: Path = ROOT) -> list[str]:
    """Pick changed test files and test files that import a changed module."""
    modules = {
        path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
        for path in changed
        if path.startswith("src/")
    }
    selected = []
    for test in sorted((root / "tests").rglob("test_*.py")):
        relative = test.relative_to(root).as_posix()
        if relative in changed or (
            modules and modules & imported_names(test.read_text("utf-8-sig"))
        ):
            selected.append(relative)
    return selected


def run_tests(files: list[str], root: Path = ROOT) -> list[str]:
    """Run each file in a fresh process and return every file that failed."""
    failed = []
    for index, path in enumerate(files, start=1):
        start = time.monotonic()
        result = subprocess.run(
            [sys.executable, "-m", "pytest", path, "-m", MARKERS, "-q"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode == NO_TESTS_SELECTED:
            continue
        passed = result.returncode == 0
        print(
            f"[{index}/{len(files)}] {path}: {'passed' if passed else 'FAILED'} "
            f"({time.monotonic() - start:.1f}s)",
            flush=True,
        )
        if not passed:
            print(result.stdout + result.stderr, flush=True)
            failed.append(path)
    return failed


def main(argv: list[str] | None = None) -> int:
    """Run the affected tests and fail when any file fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", required=True)
    args = parser.parse_args(argv)
    files = select_tests(changed_paths(args.base_ref))
    print(f"{len(files)} test files are affected by the changes", flush=True)
    failed = run_tests(files)
    for path in failed:
        print(f"FAILED {path}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
