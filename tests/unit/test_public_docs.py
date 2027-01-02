"""The published documentation stays short and free of internal records."""

from pathlib import Path

import pytest

from scripts.check_public_docs import MAX_WORDS, ROOT, check

pytestmark = pytest.mark.ci_fast
CONF = 'exclude_patterns = ["_build", "internal/**", "ux/**"]\n'


def _write(root: Path, name: str, text: str) -> None:
    path = root / "docs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_repository_documentation_follows_the_rules() -> None:
    assert check(ROOT) == []


def test_internal_records_may_keep_issue_numbers_and_length(tmp_path: Path) -> None:
    _write(tmp_path, "conf.py", CONF)
    _write(tmp_path, "internal/architecture.md", "KRT-1 " * (MAX_WORDS + 1))
    _write(tmp_path, "ux/evidence/krt2/README.md", "KRT-2")
    _write(tmp_path, "developer/architecture.md", "word " * MAX_WORDS)
    assert check(tmp_path) == []


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("user/maps.md", "See KRT-12.", "user/maps.md:1: remove the issue number"),
        ("reference/cli.md", "Path krt12", "remove the issue number krt12"),
        ("developer/testing.md", "word " * (MAX_WORDS + 1), "limit 1000"),
        ("developer/release-plan.md", "Plan", "not an approved developer page"),
    ],
)
def test_published_problems_are_reported(
    tmp_path: Path, name: str, text: str, message: str
) -> None:
    _write(tmp_path, "conf.py", CONF)
    _write(tmp_path, name, text)
    problems = check(tmp_path)
    assert len(problems) == 1
    assert message in problems[0]


def test_internal_folders_must_stay_off_the_website(tmp_path: Path) -> None:
    _write(tmp_path, "conf.py", 'exclude_patterns = ["_build"]\n')
    assert len(check(tmp_path)) == 2
