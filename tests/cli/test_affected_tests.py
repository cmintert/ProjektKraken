"""Verify that the push gate finds the tests of changed modules."""

import pytest

from scripts import affected_tests

pytestmark = pytest.mark.ci_fast


def write(root, path: str, source: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def test_selects_every_way_of_naming_a_changed_module(tmp_path) -> None:
    write(tmp_path, "tests/test_from.py", "from src.app.window import Window\n")
    write(tmp_path, "tests/test_parent.py", "from src.app import window\n")
    write(tmp_path, "tests/test_plain.py", "import src.app.window\n")
    write(tmp_path, "tests/test_patch.py", 'TARGET = "src.app.window.Window"\n')
    write(tmp_path, "tests/test_other.py", "from src.app.window_state import State\n")

    selected = affected_tests.select_tests(["src/app/window.py"], tmp_path)

    assert selected == [
        "tests/test_from.py",
        "tests/test_parent.py",
        "tests/test_patch.py",
        "tests/test_plain.py",
    ]


def test_selects_changed_tests_and_ignores_unrelated_changes(tmp_path) -> None:
    write(tmp_path, "tests/test_edited.py", "import os\n")
    write(tmp_path, "tests/test_idle.py", "import os\n")

    assert affected_tests.select_tests(["tests/test_edited.py"], tmp_path) == [
        "tests/test_edited.py"
    ]
    assert affected_tests.select_tests([], tmp_path) == []


def test_reports_every_failed_file(tmp_path, capsys) -> None:
    write(tmp_path, "test_one.py", "def test_one():\n    assert False\n")
    write(tmp_path, "test_two.py", "def test_two():\n    assert False\n")
    write(
        tmp_path,
        "test_fast.py",
        "import pytest\n\n\n@pytest.mark.ci_fast\ndef test_fast():\n    assert False\n",
    )
    write(tmp_path, "pytest.ini", "[pytest]\nmarkers =\n    ci_fast: fast\n")

    failed = affected_tests.run_tests(
        ["test_fast.py", "test_one.py", "test_two.py"], tmp_path
    )

    assert failed == ["test_one.py", "test_two.py"]
    assert "test_fast.py" not in capsys.readouterr().out
