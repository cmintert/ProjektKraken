"""Wire the Settings page to per-client configuration previews."""

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from src.gui.widgets.mcp_clients import ClientControls
from src.services.mcp_client_profiles import CLIENTS, prepare


class ClientSetupController(QObject):
    """Save only on explicit consent and never grant session access here."""

    def __init__(self, view: ClientControls) -> None:
        """Bind client setup for the lifetime of the settings view."""
        super().__init__(view)
        self.view = view
        view.client.addItems(CLIENTS)
        view.client.currentTextChanged.connect(self.refresh)
        view.edit.clicked.connect(lambda: self.save(True))
        view.read.clicked.connect(lambda: self.save(False))
        view.copy.clicked.connect(self.copy)
        self.refresh()

    def refresh(self) -> None:
        """Read configuration without creating a keyring entry or enabling sharing."""
        view = self.view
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
            state = (
                f"Editing profile {setup.profile}. Reconnect {client} and ask it "
                "to request authoring. Review each session request below."
            )
        elif setup.installed:
            state = "Read only. Set up an editing profile to request authoring."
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
        if not editing:
            self.view.status.setText(f"Read-only connector saved. Reconnect {client}.")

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
