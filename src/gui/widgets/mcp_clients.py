"""Local AI connector setup controls."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QMessageBox, QVBoxLayout, QWidget

from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.editor_presentation import DisclosureButton
from src.gui.widgets.wrapping_buttons import WrappingPushButton


class ClientControls(QWidget):
    """Show persistent setup separately from assistant permissions."""

    def __init__(self, parent: QWidget) -> None:
        """Create keyboard-accessible controls for connector setup."""
        super().__init__(parent)
        layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = label = QLabel("Connect an &assistant")
        self.client = declare_inspection(
            QComboBox(), "mcp.enable|integrations.mcp|help-mcp-enable"
        )
        label.setBuddy(self.client)
        self.client.setAccessibleName("MCP client")
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.edit = WrappingPushButton("Connect assistant")
        self.check = WrappingPushButton("Refresh configuration and activity")
        self.live = QLabel()
        self.live.setTextFormat(Qt.TextFormat.PlainText)
        self.live.setWordWrap(True)
        self.details = DisclosureButton("Connection details", self)
        self.history = QLabel()
        self.history.setTextFormat(Qt.TextFormat.PlainText)
        self.history.setWordWrap(True)
        self.history.hide()
        self.details.toggled.connect(self.history.setVisible)
        self.copy = WrappingPushButton("Copy connector configuration")
        for control in (
            label,
            self.client,
            self.status,
            self.edit,
            self.live,
            self.details,
            self.check,
            self.history,
            self.copy,
        ):
            layout.addWidget(control)
            declare_inspection(control, "mcp.enable|integrations.mcp|help-mcp-enable")
        for extra in (self.copy, self.check):
            extra.hide()
            self.details.toggled.connect(extra.setVisible)
        connect_theme(self, self._theme)
        self._theme()

    def _theme(self) -> None:
        self.heading.setStyleSheet(StyleHelper.get_section_header_style())
        for button in (self.edit, self.copy, self.check):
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
