"""Keep AI access as the user set it, across restarts and world changes."""

import json
from typing import Any

from PySide6.QtCore import QObject, QSettings, QTimer, Signal, Slot

from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.app.coordinators.mcp_inbox_setup import ImageFolder
from src.core.mcp_access import AccessPolicy
from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY

KEY = "mcp/access"
_START_MS = 500
_RETRY_MS = 15_000


class AccessController(QObject):
    """Own the only assistant permissions and keep sharing running under them."""

    changed = Signal(dict)

    def __init__(
        self,
        coordinator: McpCoordinator,
        parent: QObject,
        settings: QSettings | None = None,
    ) -> None:
        """Restore the saved policy and start sharing once a world is ready."""
        super().__init__(parent)
        self.coordinator = coordinator
        self.settings = settings or QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        self.policy = self._load()
        self.folder = ImageFolder(self.settings, self)
        self.folder.changed.connect(self._folder_changed)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start)
        coordinator.changed.connect(self._observe)
        coordinator.set_image_folder(self.folder.folder)
        self._apply()
        self._observe(coordinator.snapshot())

    def _load(self) -> AccessPolicy:
        try:
            return AccessPolicy.from_dict(
                json.loads(str(self.settings.value(KEY, "") or "{}"))
            )
        except ValueError:
            return AccessPolicy()

    def _apply(self) -> None:
        policy = self.policy
        self.coordinator.set_access(policy.scopes, policy.mode, policy.groups)

    def snapshot(self) -> dict[str, Any]:
        """Combine saved choices with the live sharing state."""
        return self._combine(self.coordinator.snapshot())

    def _combine(self, state: dict[str, Any]) -> dict[str, Any]:
        folder = self.folder.folder
        return dict(
            state,
            policy=self.policy.to_dict(),
            image_folder=str(folder.path) if folder else "",
            image_folder_failed=self.folder.failed,
        )

    @Slot(dict)
    def update(self, choices: dict[str, Any]) -> None:
        """Save and apply a choice made on the Integrations page."""
        self.policy = AccessPolicy.from_dict(choices)
        self.settings.setValue(KEY, json.dumps(self.policy.to_dict()))
        self._timer.stop()
        self._apply()
        state = self.coordinator.snapshot()
        if self.policy.enabled:
            self._start()
        elif state["state"] in ("Starting", "Active"):
            self.coordinator.stop_sharing()
        self._observe(self.coordinator.snapshot())

    @Slot()
    def turn_off(self) -> None:
        """Switch AI access off, keeping the other choices."""
        self.update(dict(self.policy.to_dict(), enabled=False))

    @Slot()
    def _folder_changed(self) -> None:
        self.coordinator.set_image_folder(self.folder.folder)
        self.changed.emit(self.snapshot())

    @Slot(dict)
    def _observe(self, state: dict[str, Any]) -> None:
        """Resume after world changes and failed starts while access is on."""
        if (
            self.policy.enabled
            and state["state"] == "Off"
            and not self._timer.isActive()
        ):
            self._timer.start(_RETRY_MS if state["message"] else _START_MS)
        self.changed.emit(self._combine(state))

    @Slot()
    def _start(self) -> None:
        state = self.coordinator.snapshot()
        if not self.policy.enabled or state["state"] != "Off":
            return
        if state["available"]:
            self.coordinator.enable()
        else:
            self._timer.start(_START_MS)
