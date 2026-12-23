"""One explicit native decision for one authenticated assistant session."""

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QLabel, QVBoxLayout, QWidget

from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.editor_presentation import DisclosureButton
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.gui.widgets.wrapping_choices import WrappingCheckBox

MODES = {"read": "Read only", "reviewed": "Review changes", "direct": "Allow editing"}
GROUPS = {
    "create": "Create records",
    "modify": "Modify records",
    "media": "Import images",
}
_HELP = "mcp.enable|integrations.mcp|help-mcp-enable"


def _summary(mode: str, groups: list[str]) -> str:
    names = ", ".join(GROUPS[key].lower() for key in groups)
    return MODES[mode] + (" · " + names if names else "")


class SessionPermissions(QWidget):
    """Show the effective grant separately from the next proposed grant."""

    selected = Signal(dict)

    def __init__(
        self,
        sid: str,
        row: dict[str, Any],
        activation: str,
        preferred: dict[str, Any],
        parent: QWidget,
    ) -> None:
        """Present the pending request without applying remembered defaults."""
        super().__init__(parent)
        self.row = row
        self.identity = dict(sid=sid, decision=row["decision"], activation=activation)
        layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        current = _summary(row["mode"], row["groups"])
        text = f"Client {row['client']} · Session {row['session']}\nCurrent access · {current}"
        mode, groups = row["pending"] or (row["mode"], row["groups"])
        if row["pending"]:
            text += "\nRequested access · " + _summary(mode, groups)
        label = QLabel(text)
        label.setWordWrap(True)
        layout.addWidget(label)
        self.revoke = WrappingPushButton("Revoke editing")
        self.revoke.setVisible(row["mode"] != "read")
        self.revoke.clicked.connect(lambda: self._send("revoke"))
        layout.addWidget(self.revoke)
        self.mode = declare_inspection(
            QComboBox(), "mcp.enable|integrations.mcp|help-mcp-enable"
        )
        self.mode.setAccessibleName("Collaboration for session " + row["session"])
        for value, name in MODES.items():
            self.mode.addItem(name, value)
        layout.addWidget(self.mode)
        self.advanced = DisclosureButton("Advanced permissions", self)
        layout.addWidget(self.advanced)
        self.checks: dict[str, WrappingCheckBox] = {}
        for key, name in GROUPS.items():
            box = declare_inspection(
                WrappingCheckBox(name, self),
                "mcp.enable|integrations.mcp|help-mcp-enable",
            )
            self.checks[key] = box
            if key != "media":
                box.hide()
                self.advanced.toggled.connect(box.setVisible)
            layout.addWidget(box)
        self.outcome = QLabel()
        self.outcome.setWordWrap(True)
        layout.addWidget(self.outcome)
        self.apply = WrappingPushButton("Confirm access for this session")
        self.deny = WrappingPushButton("Deny request")
        self.deny.setVisible(bool(row["pending"]))
        layout.addWidget(self.apply)
        layout.addWidget(self.deny)
        for control in (self.revoke, self.advanced, self.apply, self.deny):
            declare_inspection(control, _HELP)
        self.deny.clicked.connect(lambda: self._send("deny"))
        self.apply.clicked.connect(lambda: self._send(self.mode.currentData()))
        self.mode.setCurrentIndex(self.mode.findData(mode))
        for key, box in self.checks.items():
            selected = key in row["approval_groups"] or mode == "read"
            if (
                key == "media"
                and row["mode"] == "read"
                and preferred
                and "media" not in groups
            ):
                selected = "media" in preferred["groups"]
            box.setChecked(selected)
            box.toggled.connect(self._preview)
        self.mode.currentIndexChanged.connect(self._preview)
        if preferred:
            restore = WrappingPushButton("Preview remembered permissions")
            declare_inspection(restore, _HELP)
            restore.clicked.connect(lambda: self._restore(preferred))
            layout.insertWidget(layout.indexOf(self.mode), restore)
        self._preview()
        connect_theme(self, self._theme)
        self._theme()

    def _theme(self) -> None:
        self.revoke.setStyleSheet(StyleHelper.get_action_role_style("destructive"))
        self.apply.setStyleSheet(StyleHelper.get_action_role_style("primary"))
        self.deny.setStyleSheet(StyleHelper.get_action_role_style("secondary"))

    def _restore(self, preferred: dict[str, Any]) -> None:
        self.mode.setCurrentIndex(self.mode.findData(preferred["mode"]))
        for key, box in self.checks.items():
            box.setChecked(key in preferred["groups"])

    def _groups(self) -> list[str]:
        return sorted(k for k, box in self.checks.items() if box.isChecked())

    def _preview(self) -> None:
        mode = self.mode.currentData()
        read = mode == "read"
        groups = [] if read else self._groups()
        for box in self.checks.values():
            box.setEnabled(not read)
        explanation = {
            "read": "Discuss saved content only.",
            "reviewed": "Review each proposal before it changes your world.",
            "direct": "Changes take effect immediately. Undo reverses the batch.",
        }[mode]
        if "media" in groups:
            explanation += (
                " Generated images can be attached without another permission request."
            )
        if self.row["mode"] != "read" and (
            self.row["mode"] != mode or set(self.row["groups"]) - set(groups)
        ):
            explanation += " Replaces current access."
            if "media" in self.row["groups"] and (
                "media" not in groups or mode != self.row["mode"]
            ):
                explanation += " Clears staged images."
        self.outcome.setText(
            "After confirmation · " + _summary(mode, groups) + "\n" + explanation
        )
        self.apply.setEnabled(bool(groups) or (read and self.row["mode"] != "read"))

    def _send(self, mode: str) -> None:
        self.selected.emit(
            dict(
                self.identity,
                mode="revoke" if mode == "read" else mode,
                groups=self._groups(),
            )
        )
