"""The manual check catches names and paths that readers cannot find."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import check_manual_names as names

pytestmark = pytest.mark.ci_fast
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Create a minimal application and manual."""
    for folder in ("src/gui", "src/app", "src/core", "docs/user", "docs/reference"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "src/gui/window.py").write_text(
        '"""Reset Layout"""\n'
        'TEXT = ["Workspaces", "&Reset layout…", "Settings", "Kraken", "Timeline"]\n'
        'NOUN = "border"\nACTION = f"Edit {NOUN} at current date"\n',
        "utf-8",
    )
    binding = {"target": "help-inspect-date", "binding": "self.txt_date"}
    (tmp_path / "docs/help-inspection.json").write_text(
        json.dumps({"bindings": [binding]}), "utf-8"
    )
    record(tmp_path, {})
    (tmp_path / "README.md").write_text("# App\n", "utf-8")
    return tmp_path


def record(root: Path, entries: dict[str, str]) -> None:
    """Write the reviewed exceptions."""
    (root / names.RECORD).write_text(
        json.dumps({"names": entries, "paths": {}}), "utf-8"
    )


def check(root: Path, text: str) -> list[str]:
    """Check one manual page."""
    (root / "docs/user/page.md").write_text(text, "utf-8")
    return names.check_names(root)


def entry(name: str) -> str:
    """Build a control explanation."""
    return f"(help-inspect-date)=\n\n**{name}** — Explanation.\n"


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("Buttons", "does not say which"),
        ("Txt date", "is a variable name"),
        ("Banana lever", "is not text in the app"),
    ],
)
def test_rejects_names_that_are_not_on_screen(project, name, reason):
    errors = check(project, entry(name))
    assert len(errors) == 1
    assert reason in errors[0]
    assert errors[0].startswith("docs/user/page.md:3:")


def test_recording_allows_a_description_but_never_a_variable_name(project):
    record(project, {"help-inspect-date": "Date of the event"})
    assert check(project, entry("Date of the event")) == []
    record(project, {"help-inspect-date": "Txt date"})
    assert check(project, entry("Txt date"))
    assert "no longer exists" in check(project, "# Empty\n")[0]


@pytest.mark.parametrize(
    "path",
    [
        "Workspaces → Reset layout",
        "Settings → Kraken → Timeline",
        "Workspaces → Edit border at current date",
    ],
)
def test_accepts_paths_shown_in_the_app(project, path):
    assert check(project, f"Choose **{path}**.\n") == []


@pytest.mark.parametrize("path", ["Layouts → Reset Layouts", "Settings → Timeline"])
def test_rejects_paths_missing_from_the_app(project, path):
    assert len(check(project, f"Choose **{path}**.\n")) == 1


def test_arrows_between_bold_phrases_are_not_paths(project):
    assert check(project, "**Settings** leads A → B to **Kraken**.\n") == []


def test_current_manual_matches_the_application():
    assert names.check_names(ROOT) == []
