"""Machine-local Capture Mode presets, separate from activity workspaces."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from PySide6.QtCore import QSettings

from src.core.capture import STANDARD_PRESETS, CapturePreset

logger = logging.getLogger(__name__)
CAPTURE_SETTINGS_KEY = "capture_mode_v1"


class CaptureStore:
    """Persist custom sizes and explicitly saved preset layouts."""

    def __init__(self, settings: QSettings) -> None:
        """Use the application's existing local settings namespace."""
        self.settings = settings

    def _load(self) -> dict[str, Any]:
        raw = self.settings.value(CAPTURE_SETTINGS_KEY)
        try:
            value = json.loads(raw) if isinstance(raw, str) else {}
        except ValueError:
            value = {}
        if not isinstance(value, dict):
            value = {}
        custom = value.get("custom")
        layouts = value.get("layouts")
        return {
            "custom": custom if isinstance(custom, list) else [],
            "layouts": layouts if isinstance(layouts, dict) else {},
        }

    def _save(self, data: dict[str, Any]) -> None:
        self.settings.setValue(CAPTURE_SETTINGS_KEY, json.dumps(data, sort_keys=True))
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            logger.error("Unable to persist Capture Mode settings")

    def custom_presets(self) -> list[CapturePreset]:
        """Return valid saved custom sizes, skipping damaged entries."""
        presets = []
        for item in self._load()["custom"]:
            try:
                presets.append(
                    CapturePreset(
                        str(item["id"]),
                        str(item["name"]),
                        int(item["width"]),
                        int(item["height"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                logger.warning("Ignoring a damaged custom capture preset")
        return presets

    def add_custom(self, name: str, width: int, height: int) -> CapturePreset:
        """Save a uniquely named custom size."""
        name = name.strip()
        if not name:
            raise ValueError("Enter a preset name.")
        existing = [*STANDARD_PRESETS, *self.custom_presets()]
        if any(preset.name.casefold() == name.casefold() for preset in existing):
            raise ValueError("A preset with that name already exists.")
        preset = CapturePreset("custom:" + str(uuid.uuid4()), name, width, height)
        data = self._load()
        data["custom"].append(
            {"id": preset.id, "name": name, "width": width, "height": height}
        )
        self._save(data)
        return preset

    def delete_custom(self, identifier: str) -> None:
        """Remove a custom size and its saved layout."""
        data = self._load()
        data["custom"] = [
            item
            for item in data["custom"]
            if not (isinstance(item, dict) and item.get("id") == identifier)
        ]
        data["layouts"].pop(identifier, None)
        self._save(data)

    def layout(self, identifier: str) -> dict[str, Any] | None:
        """Return the saved layout for a preset, if one was saved."""
        value = self._load()["layouts"].get(identifier)
        return value if isinstance(value, dict) else None

    def save_layout(self, identifier: str, layout: dict[str, Any] | None) -> None:
        """Save a preset layout, or forget it when ``layout`` is None."""
        data = self._load()
        if layout is None:
            data["layouts"].pop(identifier, None)
        else:
            data["layouts"][identifier] = layout
        self._save(data)
