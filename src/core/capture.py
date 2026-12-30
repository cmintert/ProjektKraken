"""Capture Mode size presets; detached from widgets, storage and world data.

Sizes are physical pixels of the window client area, which is what a
rectangular screen capture of the window contents records.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MIN_DIMENSION = 320
MAX_DIMENSION = 7680
_SIDE_PANEL_WIDTH = 1600
_SIZE_PATTERN = re.compile(r"^\s*(\d+)\s*[x×*]\s*(\d+)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class CapturePreset:
    """One named client-area size."""

    id: str
    name: str
    width: int
    height: int

    @property
    def narrow(self) -> bool:
        """Return whether the preset has no room for side panels."""
        return self.width <= self.height or self.width < _SIDE_PANEL_WIDTH


# IDs are stored with saved layouts; names list where each size is typically used.
# 9:16 is half as large again when uploaded, because 1080×1920 is taller than a
# 1440-line screen can show.
STANDARD_PRESETS = (
    CapturePreset("landscape", "YouTube video, Bluesky landscape 16:9", 1920, 1080),
    CapturePreset(
        "portrait-9-16", "Stories, Reels, TikTok, Shorts, Bluesky video 9:16", 720, 1280
    ),
    CapturePreset("square", "Instagram, Bluesky square post 1:1", 1080, 1080),
    CapturePreset(
        "portrait-4-5", "Instagram, Facebook, Bluesky portrait post 4:5", 1080, 1350
    ),
    CapturePreset("x-landscape", "X landscape post 16:9", 1600, 900),
    CapturePreset("hd", "YouTube thumbnail, X video 16:9", 1280, 720),
    CapturePreset(
        "link-image", "Facebook, LinkedIn, Bluesky link preview 1.91:1", 1200, 630
    ),
)


def parse_size(text: str) -> tuple[int, int]:
    """Read ``WIDTHxHEIGHT`` text within the supported range."""
    match = _SIZE_PATTERN.match(text)
    if match is None:
        raise ValueError("Enter the size as width x height, for example 1280x720.")
    width, height = int(match.group(1)), int(match.group(2))
    if not all(MIN_DIMENSION <= v <= MAX_DIMENSION for v in (width, height)):
        raise ValueError(
            f"Width and height must be between {MIN_DIMENSION} and {MAX_DIMENSION}."
        )
    return width, height


def client_fits(
    size: tuple[int, int], title_height: int, work_area: tuple[int, int]
) -> bool:
    """Return whether the client area and its title bar fit on the screen."""
    return size[0] <= work_area[0] and size[1] + title_height <= work_area[1]
