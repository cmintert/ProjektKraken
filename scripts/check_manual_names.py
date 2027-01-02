"""Check that the manual uses names and menu paths a reader can see in the app."""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RECORD = "docs/manual-descriptive-names.json"
SOURCES = ("src/gui", "src/app", "src/core")
ENTRY = re.compile(r"^\((help-inspect[^)]*)\)=\n\n\*\*(.+?)\*\*", re.M | re.S)
BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
ARROW = re.compile(r"→|\s>\s")
EMPTY_NAMES = {"button", "buttons", "button box", "combo", "menu", "spin", "text edit"}
CODE_ENDINGS = {"btn", "button", "buttons", "cb", "combo", "edit", "input", "spin"}
CODE_STARTS = {"btn", "cb", "lbl", "txt"}
# Longer text is a message or prose, not a label or a menu path.
MAX_LABEL = 90
MAX_TEMPLATE = 60
MAX_PATH = 120


def normalize(text: str) -> str:
    """Ignore mnemonics, ellipses, case and surrounding punctuation."""
    text = text.replace("&amp;", "&").replace("&", "").replace("’", "'")
    text = re.sub(r"…|\.\.\.", "", text)
    return re.sub(r"\s+", " ", text).strip(" :.").casefold()


@dataclass
class ScreenText:
    """Literal and templated interface text found in the application source."""

    literals: set[str] = field(default_factory=set)
    templates: list[re.Pattern[str]] = field(default_factory=list)

    def shows(self, text: str) -> bool:
        """Return whether the application contains this text."""
        name = normalize(text)
        return name in self.literals or any(t.fullmatch(name) for t in self.templates)


def _docstrings(tree: ast.Module) -> set[int]:
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)
    }


def _template(node: ast.JoinedStr) -> re.Pattern[str] | None:
    """Turn text such as f"Edit {noun} at current date" into a pattern."""
    fixed = "".join(
        str(part.value) for part in node.values if isinstance(part, ast.Constant)
    )
    one_word = len(fixed.split()) <= 1
    if one_word or len(fixed) > MAX_TEMPLATE or "_" in fixed or "|" in fixed:
        return None
    pattern = "".join(
        # Sentinels keep the spaces next to a placeholder.
        re.escape(normalize(f"x{part.value!s}x")[1:-1])
        if isinstance(part, ast.Constant)
        else r"[\w ]+"
        for part in node.values
    )
    return re.compile(pattern)


def read_screen_text(root: Path) -> ScreenText:
    """Collect interface text without importing Qt or starting the application."""
    found = ScreenText()
    for folder in SOURCES:
        for path in (root / folder).rglob("*.py"):
            tree = ast.parse(path.read_text("utf-8"))
            skipped = _docstrings(tree)
            for node in ast.walk(tree):
                if isinstance(node, ast.JoinedStr):
                    template = _template(node)
                    if template is not None:
                        found.templates.append(template)
                elif (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and id(node) not in skipped
                    # Identifiers and Help declarations are not interface text.
                    and "_" not in node.value
                    and "|" not in node.value
                    and len(node.value) < MAX_LABEL
                ):
                    found.literals.add(normalize(node.value))
    return found


def _variable_names(catalog: dict[str, Any]) -> dict[str, set[str]]:
    names: dict[str, set[str]] = {}
    for record in catalog["bindings"]:
        words = record["binding"].removeprefix("self.").strip("_").split("_")
        names.setdefault(record["target"], set()).add(" ".join(words).casefold())
    return names


def _name_error(
    name: str, target: str, screen: ScreenText, variables: set[str], recorded: Any
) -> str | None:
    shown = " ".join(name.split())
    plain = normalize(name)
    words = plain.split()
    if plain in EMPTY_NAMES:
        return f'"{shown}" does not say which control it is'
    if screen.shows(name):
        return None
    code_name = words[-1] in CODE_ENDINGS or words[0] in CODE_STARTS
    if len(words) > 1 and plain in variables and code_name:
        return f'"{shown}" is a variable name; use the text on screen'
    if recorded != shown:
        return (
            f'"{shown}" is not text in the app; use the text on screen, or record '
            f"the description for {target} in {RECORD}"
        )
    return None


def _path_error(path: str, screen: ScreenText) -> str | None:
    steps = [step.strip() for step in ARROW.split(path)]
    missing = [
        step
        for step in steps
        if not all(screen.shows(choice) for choice in step.split(" / "))
    ]
    if missing:
        return f'"{path}" names something the app does not have: {", ".join(missing)}'
    if normalize(steps[0]) == "settings" and not normalize(steps[1]).startswith(
        ("kraken", "this world")
    ):
        return f'"{path}" must start with Settings → Kraken or Settings → This World'
    return None


def _pages(root: Path) -> list[Path]:
    return [
        *sorted((root / "docs/user").glob("*.md")),
        *sorted((root / "docs/reference").glob("*.md")),
        root / "README.md",
    ]


def check_names(root: Path) -> list[str]:
    """Report misleading control names and menu paths with their location."""
    record = json.loads((root / RECORD).read_text("utf-8"))
    catalog = json.loads((root / "docs/help-inspection.json").read_text("utf-8"))
    variables = _variable_names(catalog)
    screen = read_screen_text(root)
    errors: list[str] = []
    targets: set[str] = set()
    for page in _pages(root):
        text = page.read_text("utf-8")
        place = page.relative_to(root).as_posix()

        def report(position: int, message: str | None) -> None:
            if message:
                line = text.count("\n", 0, position) + 1
                errors.append(f"{place}:{line}: {message}")

        for entry in ENTRY.finditer(text):
            target, name = entry[1], entry[2]
            targets.add(target)
            message = _name_error(
                name,
                target,
                screen,
                variables.get(target, set()),
                record["names"].get(target),
            )
            report(entry.start(2), message)
        for repeated in re.finditer(r"\bmenu menu\b", text):
            report(repeated.start(), 'leftover template text "menu menu"')
        for bold in BOLD.finditer(text):
            path = re.sub(r"\s+", " ", bold[1])
            # A long or multi-paragraph match is text between two bold phrases.
            if "\n\n" in bold[1] or len(path) > MAX_PATH or not ARROW.search(path):
                continue
            if path not in record["paths"]:
                report(bold.start(), _path_error(path, screen))
    errors.extend(
        f"{RECORD}: {target} no longer exists; remove it"
        for target in sorted(set(record["names"]) - targets)
    )
    return errors


def main() -> int:
    """Fail when the manual names something the reader cannot find."""
    errors = check_names(ROOT)
    if errors:
        sys.stderr.write("\n".join(errors) + "\n")
    else:
        sys.stdout.write("Manual names and menu paths match the application.\n")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
