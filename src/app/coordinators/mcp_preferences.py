"""Local, opt-in defaults. This controller has no access to the grant service."""

import hashlib
import json
from typing import Any

from PySide6.QtCore import QObject, QSettings

from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.widgets.mcp_access_widget import McpAccessWidget


class SharingPreferences(QObject):
    """Keep convenience defaults per world outside the portable database."""

    def __init__(self, view: McpAccessWidget) -> None:
        """Bind local defaults to the lifetime of the settings form."""
        super().__init__(view)
        self.view = view
        self.key = ""
        self._active = False
        self.settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        view.remember_changed.connect(self._opt_in)
        view.scopes_requested.connect(self._save)
        view.decision.connect(self._choice)

    def render(self, state: dict[str, Any]) -> None:
        """Load defaults only on world transitions, never during ordinary refreshes."""
        world = state.get("world_id", "")
        key = (
            "mcp/preferences/" + hashlib.sha256(world.encode()).hexdigest()
            if world
            else ""
        )
        active = state["state"] != "Off"
        load = self.key != key or (self._active and not active)
        self._active = active
        self.key = key
        if load:
            self._load(not active)
        self.view.render_state(state)

    def _load(self, off: bool) -> None:
        raw = self.settings.value(self.key, "") if self.key else ""
        try:
            data = json.loads(str(raw))
        except ValueError:
            data = None
        self.view.remember.setEnabled(bool(self.key))
        self.view.remember.setChecked(isinstance(data, dict))
        options = data if isinstance(data, dict) else {}
        scopes = options.get("scopes")
        if off:
            for name, box in self.view.scope_boxes.items():
                box.setChecked(
                    name != "generation" and isinstance(scopes, list) and name in scopes
                )
        groups = options.get("groups")
        mode = options.get("mode")
        self.view.preference = {}
        if mode in ("reviewed", "direct") and isinstance(groups, list):
            self.view.preference = dict(mode=mode, groups=groups)

    def _opt_in(self, checked: bool) -> None:
        if checked:
            self._save()
        elif self.key:
            self.settings.remove(self.key)
            self.view.preference = {}

    def _choice(self, choice: dict[str, Any]) -> None:
        if (
            not self.view.remember.isChecked()
            or choice["activation"] != self.view.activation
        ):
            return
        if choice["mode"] == "deny":
            return
        self.view.preference = (
            {}
            if choice["mode"] == "revoke"
            else dict(mode=choice["mode"], groups=choice["groups"])
        )
        self._save()

    def _save(self, *_: Any) -> None:
        if self.key and self.view.remember.isChecked():
            scopes = [
                k
                for k, b in self.view.scope_boxes.items()
                if k != "generation" and b.isChecked()
            ]
            self.settings.setValue(
                self.key, json.dumps(dict(self.view.preference, scopes=scopes))
            )
