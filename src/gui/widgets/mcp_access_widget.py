"""Presentation-only controls for explicitly sharing saved world facts."""

import json
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from src.core.mcp_access import DISCLOSURE
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.editor_presentation import DisclosureButton
from src.gui.widgets.mcp_clients import ClientControls
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.gui.widgets.wrapping_choices import WrappingCheckBox as QCheckBox


class McpAccessWidget(QWidget):
    """Emit session intent separately from Settings Apply/Cancel drafts."""

    decision = Signal(str, str, int)
    enable_requested = Signal()
    stop_requested = Signal()
    scopes_requested = Signal(list)
    prepare_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create a compact, keyboard-accessible integration form."""
        super().__init__(parent)
        layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(layout)
        heading = QLabel("Local AI access (MCP)")
        layout.addWidget(heading)
        self.status = QLabel("Off")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for text in (
            DISCLOSURE,
            "Saved Entity/Event facts, calendar rules and relationship inventory "
            "are shared. Time reads also expose world Now and the live playhead. "
            "Optional scopes below add saved content. Unsaved drafts and credentials are excluded; "
            "Kraken cannot identify secrets you have written into its prose.",
            "Access is local to this computer and available to configured clients "
            "under your user account. Restarting Kraken requires enabling again. "
            "These actions take effect immediately, independently of Apply/Cancel.",
        ):
            label = QLabel(text)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.enable_button = WrappingPushButton("Enable for this session")
        self.stop_button = WrappingPushButton("Stop sharing")
        declare_inspection(
            self.enable_button,
            "mcp.enable|integrations.mcp|help-mcp-enable",
        )
        declare_inspection(
            self.stop_button,
            "mcp.stop|integrations.mcp|help-mcp-stop",
        )
        self.scope_boxes: dict[str, QCheckBox] = {}
        self._sharing_was_on = False
        self.scope_details = DisclosureButton("Additional sharing options", self)
        declare_inspection(
            self.scope_details, "mcp.enable|integrations.mcp|help-mcp-enable"
        )
        self.scope_choices = QWidget(self)
        choice_layout = QVBoxLayout(self.scope_choices)
        StyleHelper.apply_standard_list_spacing(choice_layout)
        self.scope_choices.hide()
        self.scope_details.toggled.connect(self.scope_choices.setVisible)
        layout.addWidget(self.scope_details)
        layout.addWidget(self.scope_choices)
        for key, text in (
            ("longform", "Share saved Longform structure"),
            ("maps", "Share saved map facts"),
            ("attachments", "Share attachment captions and metadata"),
            ("images", "Share map and attachment image previews"),
            ("semantic", "Enable local semantic search"),
            ("generation", "Allow local generation experiments"),
        ):
            checkbox = declare_inspection(
                QCheckBox(text, self.scope_choices),
                "mcp.enable|integrations.mcp|help-mcp-enable",
            )
            checkbox.setAccessibleName(text)
            self.scope_boxes[key] = checkbox
            choice_layout.addWidget(checkbox)
        self.prepare_button = WrappingPushButton("Retry semantic preparation")
        self.prepare_button.setToolTip(
            "Use an already-installed local model for this session. No downloads."
        )
        declare_inspection(
            self.prepare_button, "mcp.enable|integrations.mcp|help-mcp-enable"
        )
        self.prepare_button.clicked.connect(self.prepare_requested.emit)
        choice_layout.addWidget(self.prepare_button)
        self.enable_button.clicked.connect(self._enable)
        self.stop_button.clicked.connect(self.stop_requested.emit)
        layout.addWidget(self.enable_button)
        layout.addWidget(self.stop_button)
        self.clients = ClientControls(self)
        layout.addWidget(self.clients)
        self.permission_heading = QLabel("Authoring permissions")
        self.permission_heading.hide()
        layout.addWidget(self.permission_heading)
        self.authors = QVBoxLayout()
        self.rows: dict[str, Any] = {}
        layout.addLayout(self.authors)
        from src.gui.widgets.mcp_review import ProposalReview

        self.review = ProposalReview(self)
        layout.addWidget(self.review)
        setup = QLabel(
            "For other clients, see Help for setup examples. Credentials stay "
            "in your operating system’s keyring."
        )
        setup.setWordWrap(True)
        layout.addWidget(setup)
        self.details = DisclosureButton("Activity details", self)
        declare_inspection(
            self.details, "mcp.activity|integrations.mcp|help-mcp-activity"
        )
        self.activity = declare_inspection(
            QPlainTextEdit(), "mcp.activity|integrations.mcp|help-mcp-activity"
        )
        self.activity.setReadOnly(True)
        self.activity.setAccessibleName("Local MCP activity")
        self.activity.hide()
        self.details.toggled.connect(self.activity.setVisible)
        layout.addWidget(self.details)
        layout.addWidget(self.activity)
        layout.addStretch()

    def _enable(self) -> None:
        self.scopes_requested.emit(
            [key for key, box in self.scope_boxes.items() if box.isChecked()]
        )
        self.enable_requested.emit()

    def render_authors(self, rows: dict[str, Any]) -> None:
        """Render changed grants without rebuilding on ordinary reads."""
        if rows == self.rows:
            return
        self.rows = rows
        self.permission_heading.setVisible(bool(rows))
        while self.authors.count():
            old = self.authors.takeAt(0).widget()
            if old:
                old.deleteLater()
        for sid, row in rows.items():
            label = QLabel(
                f"Client {row['client']} · Session {row['session']} · {row['mode']} {', '.join(row['groups'])}"
            )
            label.setWordWrap(True)
            self.authors.addWidget(label)
            choices = {"revoke": "Revoke authoring"} if row["mode"] != "read" else {}
            if row["pending"]:
                mode, groups = row["pending"]
                if "media" in groups:
                    label.setText(
                        label.text()
                        + "\nAttach images to Entities and Events. "
                        + (
                            "Direct imports take effect immediately."
                            if mode == "direct"
                            else "Review each proposal before applying."
                        )
                    )
                choices.update(
                    allow=f"Allow {mode} authoring for this session ({', '.join(groups)})",
                    deny="Deny request",
                )
            for key, caption in choices.items():
                button = WrappingPushButton(caption)
                button.setStyleSheet(
                    StyleHelper.get_action_role_style(
                        "destructive" if key == "revoke" else "secondary"
                    )
                )
                button.clicked.connect(
                    lambda checked=False,
                    s=sid,
                    k=key,
                    e=row["epoch"]: self.decision.emit(s, k, e)
                )
                self.authors.addWidget(button)

    def render_state(self, state: dict[str, Any]) -> None:
        """Render detached state without persisting preferences or reading data."""
        self.status.setText(
            f"{state['state']} — {state['world_name']}\n{state['message']}"
        )
        self.enable_button.setEnabled(state["state"] == "Off" and state["available"])
        self.enable_button.setToolTip(
            "Share saved facts for this session"
            if state["available"]
            else "Open a world before enabling local AI access"
        )
        self.render_authors(state.get("authors", {}))
        self.stop_button.setEnabled(state["state"] in {"Starting", "Active"})
        if state["state"] == "Off" and self._sharing_was_on:
            for box in self.scope_boxes.values():
                box.setChecked(False)
        self._sharing_was_on = state["state"] != "Off"
        for key, box in self.scope_boxes.items():
            if state["state"] in {"Starting", "Active"}:
                box.setChecked(key in state.get("scopes", []))
            box.setEnabled(state["state"] == "Off")
            box.setToolTip(
                "Applies only to this session"
                if state["state"] == "Off"
                else "Stop sharing before changing content scopes"
            )
        self.scope_boxes["images"].setToolTip(
            "Also requires map facts or attachment metadata sharing"
        )
        self.scope_boxes["semantic"].setToolTip(
            "Automatically prepares the installed local model when sharing starts. "
            "Saved changes refresh it automatically. No downloads."
        )
        retry = (
            state["state"] == "Active"
            and "semantic" in state.get("scopes", [])
            and state.get("semantic_state") == "unavailable"
        )
        self.prepare_button.setVisible(retry)
        self.prepare_button.setEnabled(retry)
        self.prepare_button.setToolTip(
            "Use an already-installed local model. No downloads; Stop sharing cancels preparation."
            if state["state"] == "Active" and "semantic" in state.get("scopes", [])
            else "Enable local semantic search for this session first"
        )
        if "semantic" in state.get("scopes", []):
            self.status.setText(
                self.status.text()
                + "\nSemantic search: "
                + state.get("semantic_state", "unprepared")
            )
        self.activity.setPlainText(json.dumps(state["activity"], indent=2))
