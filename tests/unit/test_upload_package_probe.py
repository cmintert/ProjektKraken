"""The packaged upload probe passes and notices changed or surviving data."""

from dataclasses import replace

import pytest

from src.app.upload_package_probe import probe_uploads
from src.services import mcp_media
from src.services.mcp_uploads import Upload

pytestmark = pytest.mark.ci_fast


@pytest.fixture(autouse=True)
def private_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_media, "import_root", lambda: tmp_path)
    yield
    assert not list((tmp_path / "mcp-uploads").glob("*"))


def test_probe_resumes_stages_and_cancels():
    evidence = probe_uploads()
    assert 0 < evidence["resumed_from"] < evidence["bytes"]
    assert all(value for value in evidence.values())


def test_probe_notices_changed_map_bytes(monkeypatch):
    original = mcp_media.map_background

    def altered(data):
        picture = original(data)
        return replace(picture, image=picture.image + b"x")

    monkeypatch.setattr(mcp_media, "map_background", altered)
    with pytest.raises(RuntimeError, match="map bytes changed"):
        probe_uploads()


def test_probe_notices_a_surviving_file(monkeypatch):
    kept = []
    monkeypatch.setattr(
        mcp_media.MediaQueue, "_drop", lambda self, key: kept.append(self.jobs.pop(key))
    )
    with pytest.raises(RuntimeError, match="partial file survived"):
        probe_uploads()
    monkeypatch.undo()
    for job in kept:
        Upload.discard(job.upload)
