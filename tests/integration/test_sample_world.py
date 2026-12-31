"""Verify the shipped sample from archive to the next start."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QWidget

from scripts.build_sample_world import build_sample_archive
from scripts.check_package_world_data import runtime_entries
from src.app.coordinators.sample_world_coordinator import SampleWorldCoordinator
from src.core.entities import Entity
from src.core.world import WorldManager
from src.gui.constants import SETTINGS_ACTIVE_DB_KEY
from src.gui.widgets.unified_list import UnifiedListWidget
from src.services.db_service import DatabaseService
from src.services.sample_world import (
    SAMPLE_ARCHIVE,
    SAMPLE_WORLD_NAME,
    SampleWorldError,
    install_sample_world,
)
from src.services.world_storage_settings import WorldStorageSettings

pytestmark = pytest.mark.ci_fast
MODULE = "src.app.coordinators.sample_world_coordinator"


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    return build_sample_archive(tmp_path_factory.mktemp("sample") / "northwatch.zip")


@pytest.fixture
def worlds(tmp_path):
    path = tmp_path / "worlds"
    path.mkdir()
    return path


def test_installed_sample_is_a_complete_discoverable_world(archive, worlds):
    world = install_sample_world(archive, worlds)
    assert [w.name for w in WorldManager(worlds).discover_worlds()] == [
        SAMPLE_WORLD_NAME
    ]
    assert [path.name for path in worlds.iterdir()] == [SAMPLE_WORLD_NAME]
    db = DatabaseService(str(world.db_path))
    db.connect()
    try:
        assert len(db.get_all_events()) == 4
        image = db.get_all_maps()[0].image_path
    finally:
        db.close()
    assert (world.path / image).is_file()
    guide = (world.path / "START HERE.md").read_text(encoding="utf-8")
    assert "Try the changing world" in guide
    assert "maintainers" not in guide


def test_each_installation_gets_its_own_identity(archive, tmp_path):
    ids = set()
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        ids.add(install_sample_world(archive, tmp_path / name).id)
    assert len(ids) == 2


def test_reopening_keeps_the_users_changes(archive, worlds):
    world = install_sample_world(archive, worlds)
    note = world.path / "my note.md"
    note.write_text("mine", encoding="utf-8")
    again = install_sample_world(archive, worlds)
    assert again.id == world.id
    assert note.read_text(encoding="utf-8") == "mine"


def test_an_unrelated_folder_is_never_replaced(archive, worlds):
    occupied = worlds / SAMPLE_WORLD_NAME
    occupied.mkdir()
    (occupied / "keep.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(SampleWorldError):
        install_sample_world(archive, worlds)
    assert [path.name for path in occupied.iterdir()] == ["keep.txt"]


def test_another_complete_world_is_not_opened_as_the_sample(archive, worlds):
    other = install_sample_world(archive, worlds)
    other.manifest.name = "My own world"
    other.save_manifest()
    with pytest.raises(SampleWorldError):
        install_sample_world(archive, worlds)


def test_losing_an_installation_race_opens_the_winner(archive, worlds):
    rename = Path.rename

    def lose(self, target):
        monkey.undo()
        install_sample_world(archive, worlds)
        return rename(self, target)

    with pytest.MonkeyPatch.context() as monkey:
        monkey.setattr(Path, "rename", lose)
        world = install_sample_world(archive, worlds)
    assert world.name == SAMPLE_WORLD_NAME
    assert [path.name for path in worlds.iterdir()] == [SAMPLE_WORLD_NAME]


def test_a_damaged_archive_leaves_nothing_behind(worlds, tmp_path):
    broken = tmp_path / "broken.zip"
    with ZipFile(broken, "w") as bundle:
        bundle.writestr("world.json", json.dumps({"name": "x"}))
    with pytest.raises(SampleWorldError):
        install_sample_world(broken, worlds)
    broken.write_bytes(b"not a zip")
    with pytest.raises(SampleWorldError):
        install_sample_world(broken, worlds)
    assert list(worlds.iterdir()) == []


def test_archive_passes_the_package_world_data_check(archive):
    assert archive.is_file()
    assert runtime_entries([f"ProjektKraken/_internal/{SAMPLE_ARCHIVE}"]) == []


@pytest.fixture
def coordinator(qtbot, archive, worlds):
    window = QWidget()
    qtbot.addWidget(window)
    window.close = MagicMock()
    transitions = []
    subject = SampleWorldCoordinator(
        window,
        lambda: "Mine",
        lambda reason, proceed: transitions.append(proceed),
    )
    with (
        patch(f"{MODULE}.find_sample_archive", return_value=archive),
        patch(f"{MODULE}.ensure_worlds_directory", return_value=worlds),
    ):
        yield subject, window, transitions


def test_accepting_selects_the_sample_only_after_work_is_protected(coordinator, worlds):
    subject, window, transitions = coordinator
    QSettings().setValue(SETTINGS_ACTIVE_DB_KEY, "Mine")
    with patch.object(subject, "_confirm", return_value=True):
        subject.open_sample()
    assert list(worlds.iterdir()) == []
    assert QSettings().value(SETTINGS_ACTIVE_DB_KEY) == "Mine"
    window.close.assert_not_called()

    transitions[0]()
    assert QSettings().value(SETTINGS_ACTIVE_DB_KEY) == SAMPLE_WORLD_NAME
    active = WorldStorageSettings().active_world_path()
    assert active == (worlds / SAMPLE_WORLD_NAME).resolve()
    window.close.assert_called_once()


def test_cancelling_changes_nothing(coordinator, worlds):
    subject, window, transitions = coordinator
    with patch.object(subject, "_confirm", return_value=False):
        subject.open_sample()
    assert transitions == []
    assert list(worlds.iterdir()) == []
    window.close.assert_not_called()


def test_a_failed_install_keeps_kraken_open(coordinator, worlds):
    subject, window, transitions = coordinator
    QSettings().setValue(SETTINGS_ACTIVE_DB_KEY, "Mine")
    (worlds / SAMPLE_WORLD_NAME).mkdir()
    with (
        patch.object(subject, "_confirm", return_value=True),
        patch(f"{MODULE}.QMessageBox.warning") as warning,
    ):
        subject.open_sample()
        transitions[0]()
    warning.assert_called_once()
    assert QSettings().value(SETTINGS_ACTIVE_DB_KEY) == "Mine"
    window.close.assert_not_called()


def test_an_unsaved_selection_keeps_kraken_open(coordinator):
    subject, window, transitions = coordinator
    with (
        patch.object(subject, "_confirm", return_value=True),
        patch(f"{MODULE}.QMessageBox.warning") as warning,
        patch(f"{MODULE}.QSettings.status", return_value="AccessError", create=True),
    ):
        subject.open_sample()
        transitions[0]()
    warning.assert_called_once()
    window.close.assert_not_called()


def test_only_an_empty_world_offers_the_sample(qtbot):
    explorer = UnifiedListWidget()
    qtbot.addWidget(explorer)
    button = explorer.btn_sample_world
    assert button.isHidden()
    explorer.offer_sample_world(True)
    assert not button.isHidden()
    with qtbot.waitSignal(explorer.sample_world_requested):
        button.click()

    explorer.set_data([], [Entity(name="Mara", type="Character")])
    assert button.isHidden()
    explorer.search_bar.setText("no such entry")
    assert button.isHidden()
    explorer.set_data([], [])
    assert not button.isHidden()
