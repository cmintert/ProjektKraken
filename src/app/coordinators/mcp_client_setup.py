"""Wire the Settings page to per-client configuration previews."""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from src.gui.widgets.mcp_clients import ClientControls
from src.services.mcp_client_profiles import CLIENTS, prepare

_GUIDANCE = {
    "anonymous": "Unidentified connector. For editing, upgrade or enable the profile and restart the client.",
    "conflict": "Conflicting profile names. Resolve the configuration and restart the client.",
    "invalid": "Invalid launch profile. Check the connector settings.",
    "keyring_unavailable": "Credential storage unavailable. Unlock the operating system keyring and try again.",
    "rejected": "Identity rejected. Check the profile and credential storage.",
}


def _describe(row: dict[str, Any], details: bool = False) -> str:
    age = f"{row['age']} s ago"
    if row["stale"]:
        age += " (inactive)"
    if row["identity"] == "identified":
        mode = {
            "read": "Read only",
            "reviewed": "Reviewed authoring",
            "direct": "Direct authoring",
        }[row["mode"]]
        text = f"Identified client {row['client']} · Session {row['session']}\n{mode}"
        if row["groups"]:
            text += " (" + ", ".join(row["groups"]) + ")"
        if row["pending"]:
            text += " · Request pending below"
        elif row["mode"] == "read" and not row["stale"]:
            text += " · Ask the assistant to request authoring"
    else:
        text = _GUIDANCE[row["identity"]]
    if details:
        version = row["relay_version"] or "unknown"
        protocol = "supported" if row["authoring_protocol"] else "unknown"
        text += f"\nRelay version {version} · Authoring protocol {protocol}"
    return f"{text}\nLast activity {age}"


class ClientSetupController(QObject):
    """Save only on explicit consent and never grant session access here."""

    def __init__(
        self, view: ClientControls, snapshot: Callable[[], dict[str, Any]] | None = None
    ) -> None:
        """Bind client setup for the lifetime of the settings view."""
        super().__init__(view)
        self.view = view
        self.snapshot = snapshot
        view.check.clicked.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        if snapshot:
            self.timer.start(5000)
        view.client.addItems(CLIENTS)
        view.client.currentTextChanged.connect(self.refresh)
        view.edit.clicked.connect(lambda: self.save(True))
        view.read.clicked.connect(lambda: self.save(False))
        view.copy.clicked.connect(self.copy)
        self.refresh()

    def _tick(self) -> None:
        if self.snapshot and self.view.isVisible():
            self.render(self.snapshot())

    def render(self, state: dict[str, Any]) -> None:
        """Show observed sessions independently of the configuration selector."""
        rows = state.get("connections", [])
        if state.get("state") != "Active":
            message = (
                "Sharing is off. Enable sharing to check a connection."
                if state.get("state") == "Off"
                else "Waiting for sharing to become active."
            )
        elif not rows:
            message = "No connector observed. Ask the assistant to check Kraken capabilities. Restart the client if you just changed its configuration."
        else:
            message = "Latest activity across all clients\n" + _describe(rows[0])
        self.view.live.setText(message)
        self.view.history.setText(
            "\n\n".join(_describe(row, True) for row in rows)
            or "No recent calls during this sharing session."
        )

    def refresh(self) -> None:
        """Read configuration without creating a keyring entry or enabling sharing."""
        view = self.view
        if self.snapshot:
            self.render(self.snapshot())
        client = view.client.currentText()
        try:
            setup = prepare(client, False)
        except (ValueError, OSError, RecursionError):
            view.status.setText(
                f"Check {client} configuration. Could not verify this connector. See Help for manual setup."
            )
            for button in (view.read, view.edit, view.copy):
                button.setEnabled(False)
            return
        view.read.setVisible(not setup.installed)
        view.read.setEnabled(not setup.installed)
        view.edit.setText(
            "Resolve configuration"
            if setup.conflict
            else "Upgrade configuration"
            if setup.upgrade
            else "Enable editing requests"
        )
        view.edit.setEnabled(
            bool(setup.conflict or setup.upgrade or not setup.profile)
            and not setup.disabled
        )
        view.copy.setEnabled(not setup.conflict)
        if setup.conflict:
            state = f"Profile names differ. Resolve to use the saved environment profile {setup.profile}."
        elif setup.upgrade:
            state = f"Legacy profile {setup.profile}. Upgrade to pass it directly at launch."
        elif setup.profile:
            state = f"Configuration ready for profile {setup.profile}. Compare the session code below with your assistant’s capability check."
        elif setup.installed:
            state = (
                "Read-only configuration. Enable editing requests to set up a profile."
            )
        else:
            state = "No connector configured. An editing profile lets the client request authoring. All sessions start read only."
        if setup.disabled:
            state += f" Connector disabled in {client}."
        view.status.setText(state)

    def save(self, editing: bool) -> None:
        """Preview the actual destination before changing another app's file."""
        client = self.view.client.currentText()
        try:
            setup = prepare(client, editing)
            if setup.original == setup.replacement or setup.disabled:
                self.refresh()
                return
            action = (
                "Update the existing ProjektKraken connector"
                if setup.installed
                else "Add the ProjektKraken connector"
            )
            if setup.conflict:
                action = f"Replace launch profile {setup.conflict}"
            if setup.profile:
                action += f" with profile {setup.profile}"
            if not self.view.confirm(
                f"{action} in {client}?\n\n{setup.path}\n\nThis saves immediately. Sharing and authoring permissions stay unchanged."
            ):
                return
            setup.save()
        except (OSError, ValueError, RecursionError):
            self.view.status.setText(
                f"Could not save. Check the {client} file and permissions, then reopen Settings."
            )
            return
        self.refresh()
        self.view.status.setText(
            self.view.status.text()
            + f" Restart {client} once, then ask for a capability check."
        )

    def copy(self) -> None:
        """Copy only launch parameters, excluding all existing private settings."""
        try:
            setup = prepare(self.view.client.currentText(), False)
        except (ValueError, OSError, RecursionError):
            self.refresh()
            return
        QApplication.clipboard().setText(setup.snippet)
        mode = "with editing profile" if setup.profile else "for read-only access"
        self.view.status.setText(
            f"Copied connector configuration {mode}. Merge it into the client configuration and reconnect."
        )
