"""The packaged image probe passes and notices changed or unchecked data."""

from dataclasses import replace

import pytest

from src.app.image_package_probe import probe_images
from src.services import mcp_media

pytestmark = pytest.mark.ci_fast


def test_probe_converts_keeps_and_refuses():
    evidence = probe_images()
    assert evidence["bytes"] > 1_000_000
    assert all(evidence.values())


def test_probe_notices_changed_map_bytes(monkeypatch):
    original = mcp_media.map_background

    def altered(data):
        picture = original(data)
        return replace(picture, image=picture.image + b"x")

    monkeypatch.setattr(mcp_media, "map_background", altered)
    with pytest.raises(RuntimeError, match="map bytes changed"):
        probe_images()
