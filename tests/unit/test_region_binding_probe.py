"""The packaged followed-border probe passes and notices a lost link or date."""

import pytest

from src.cli.region_binding_probe import probe_event_bound_geometry
from src.cli.region_package_probe import probe_region_geometry
from src.commands.event_timing_commands import ApplyEventTimingPlanCommand
from src.services.repositories.feature_geometry_repository import (
    FeatureGeometryRepository,
)

pytestmark = pytest.mark.ci_fast


def test_the_probe_binds_moves_deletes_and_restores():
    assert probe_event_bound_geometry() == {
        "maps": 2,
        "offset_seconds": 183605,
        "moved_in_one_step": True,
        "undo_redo": True,
        "deletion_unlinked": True,
        "backup_restored": True,
    }


def test_the_packaged_geometry_probe_includes_followed_borders():
    assert probe_region_geometry()["event_bound"]["maps"] == 2


def test_the_probe_notices_a_lost_link(monkeypatch):
    read = FeatureGeometryRepository.snapshot_by_marker

    def unlinked(repo, marker_id):
        rows = read(repo, marker_id)
        for row in rows:
            row.pop("event_binding", None)
        return rows

    monkeypatch.setattr(FeatureGeometryRepository, "snapshot_by_marker", unlinked)
    with pytest.raises(RuntimeError, match="wrong after binding|Packaged binding"):
        probe_event_bound_geometry()


def test_the_probe_notices_an_undo_that_leaves_the_borders(monkeypatch):
    undo = ApplyEventTimingPlanCommand.undo

    def forgetful(command, service):
        command._borders = []
        return undo(command, service)

    monkeypatch.setattr(ApplyEventTimingPlanCommand, "undo", forgetful)
    with pytest.raises(RuntimeError, match="changed after undoing retime"):
        probe_event_bound_geometry()
