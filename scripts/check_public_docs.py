"""Keep the published developer pages few, short and free of issue numbers."""

from __future__ import annotations

import ast
import re
import sys
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_WORDS = 1000
DEVELOPER_PAGES = {
    "architecture.md",
    "commands-and-history.md",
    "contributing.md",
    "database-and-storage.md",
    "development.md",
    "documentation.md",
    "index.md",
    "testing.md",
}
INTERNAL_FOLDERS = ("internal/**", "ux/**")
ISSUE = re.compile(r"\bKRT-?\d+", re.I)


def excluded_patterns(root: Path) -> list[str]:
    """Read the folders that the website leaves out."""
    tree = ast.parse((root / "docs/conf.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "exclude_patterns"
            for target in node.targets
        ):
            return list(ast.literal_eval(node.value))
    return []


def published_pages(root: Path) -> list[Path]:
    """Return every page that the website includes."""
    docs = root / "docs"
    patterns = excluded_patterns(root)
    return [
        page
        for page in sorted(docs.rglob("*.md"))
        if not any(
            fnmatch(page.relative_to(docs).as_posix(), pattern)
            or page.relative_to(docs).parts[0] == pattern
            for pattern in patterns
        )
    ]


def check(root: Path) -> list[str]:
    """Return one message for each problem in the published documentation."""
    problems = [
        f"docs/conf.py: exclude_patterns must contain {folder!r}"
        for folder in INTERNAL_FOLDERS
        if folder not in excluded_patterns(root)
    ]
    for page in published_pages(root):
        name = page.relative_to(root).as_posix()
        text = page.read_text(encoding="utf-8")
        problems += [
            f"{name}:{number}: remove the issue number {match.group()}"
            for number, line in enumerate(text.splitlines(), 1)
            for match in ISSUE.finditer(line)
        ]
        if not name.startswith("docs/developer/"):
            continue
        if name.removeprefix("docs/developer/") not in DEVELOPER_PAGES:
            problems.append(
                f"{name}: not an approved developer page; put it in docs/internal"
            )
        words = len(text.split())
        if words > MAX_WORDS:
            problems.append(
                f"{name}: {words} words, limit {MAX_WORDS}; "
                "move detail to docs/internal"
            )
    return problems


def main() -> int:
    """Run the check and report the result."""
    problems = check(ROOT)
    for problem in problems:
        print(problem)
    if not problems:
        print("Published documentation follows the page, length and issue rules.")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
