"""Local AI connector setup controls."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QMessageBox, QVBoxLayout, QWidget

from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.wrapping_buttons import WrappingPushButton


class ClientControls(QWidget):
    """Show persistent setup separately from live session decisions."""

    def __init__(self, parent: QWidget) -> None:
        """Create keyboard-accessible controls for connector setup."""
        super().__init__(parent)
        layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel("Client &setup")
        self.client = QComboBox()
        label.setBuddy(self.client)
        self.client.setAccessibleName("MCP client")
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.read = WrappingPushButton("Set up read-only access")
        self.edit = WrappingPushButton("Set up editing profile")
        self.copy = WrappingPushButton("Copy connector configuration")
        for control in (
            label,
            self.client,
            self.status,
            self.read,
            self.edit,
            self.copy,
        ):
            layout.addWidget(control)
            declare_inspection(control, "mcp.enable|integrations.mcp|help-mcp-enable")
        connect_theme(self, self._theme)
        self._theme()

    def _theme(self) -> None:
        for button in (self.read, self.edit, self.copy):
            button.setStyleSheet(StyleHelper.get_action_role_style("secondary"))

    def confirm(self, message: str) -> bool:
        """Prompt with a plain text destination and default to declining."""
        box = QMessageBox(self)
        box.setWindowTitle("Save connector configuration?")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        box.setStandardButtons(
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box.exec() == QMessageBox.StandardButton.Save
