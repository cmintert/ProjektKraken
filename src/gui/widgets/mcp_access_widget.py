"""One fixed page for everything AI assistants may do in Kraken."""

import json
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.core.mcp_access import AUTHORING_GROUPS, DISCLOSURE, SHARING_SCOPES
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.editor_presentation import DisclosureButton
from src.gui.widgets.mcp_clients import ClientControls
from src.gui.widgets.mcp_review import ProposalReview
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.gui.widgets.wrapping_choices import WrappingCheckBox

_ENABLE = "mcp.enable|integrations.mcp|help-mcp-enable"
_STOP = "mcp.stop|integrations.mcp|help-mcp-stop"
_SECTION_GAP = 12
_ACTIVITY = "mcp.activity|integrations.mcp|help-mcp-activity"
_SCOPES = {
    "longform": "Longform structure",
    "maps": "Maps",
    "attachments": "Attachment captions and details",
    "images": "Image previews of the maps and attachments allowed above",
    "semantic": "Semantic search, using the local model",
    "generation": "Run local generation experiments",
}
_GROUPS = {
    "create": "Create records",
    "modify": "Modify records",
    "media": "Import images",
    "change_maps": "Change maps",
}


class McpAccessWidget(QWidget):
    """Show saved permissions and live status without holding any authority."""

    policy_changed = Signal(dict)
    folder_chosen = Signal(str)
    prepare_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create every control up front, so requests never add new ones."""
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(self._layout)
        self._headings: list[QLabel] = []
        self._captions: list[QLabel] = []
        self.scope_boxes: dict[str, WrappingCheckBox] = {}
        self.group_boxes: dict[str, WrappingCheckBox] = {}
        self._build_access()
        self._build_reading()
        self._build_changes()
        self._build_folder()
        self._layout.addSpacing(_SECTION_GAP)
        self.clients = ClientControls(self)
        self._layout.addWidget(self.clients)
        self._build_activity()
        self._heading("Developer experiments")
        self._caption(
            "Assistants can run your local model and receive the exact prompts "
            "and responses."
        )
        self._choice("generation", _SCOPES["generation"], self.scope_boxes)
        self._layout.addStretch()
        connect_theme(self, self._theme)
        self._theme()

    def _heading(self, text: str) -> None:
        self._layout.addSpacing(_SECTION_GAP)
        label = QLabel(text)
        label.setWordWrap(True)
        self._headings.append(label)
        self._layout.addWidget(label)

    def _caption(self, text: str = "") -> QLabel:
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        self._captions.append(label)
        self._layout.addWidget(label)
        return label

    def _choice(
        self, key: str, text: str, group: dict[str, WrappingCheckBox]
    ) -> WrappingCheckBox:
        box = declare_inspection(WrappingCheckBox(text, self), _ENABLE)
        box.setAccessibleName(text)
        box.clicked.connect(self._send)
        group[key] = box
        self._layout.addWidget(box)
        return box

    def _build_access(self) -> None:
        self._heading("AI access")
        self.enabled = declare_inspection(
            WrappingCheckBox("Let AI assistants use Kraken", self), _STOP
        )
        self.enabled.clicked.connect(self._send)
        self._layout.addWidget(self.enabled)
        self.status = self._caption("Off")
        self._caption(DISCLOSURE)

    def _build_reading(self) -> None:
        self._heading("What assistants can read")
        for key in SHARING_SCOPES:
            if key != "generation":
                self._choice(key, _SCOPES[key], self.scope_boxes)
        self.scope_boxes["semantic"].setToolTip(
            "Prepared automatically from an installed local model. No downloads."
        )
        self.semantic = self._caption()
        self.semantic.hide()
        self.prepare_button = declare_inspection(
            WrappingPushButton("Retry semantic search"), _ENABLE
        )
        self.prepare_button.clicked.connect(self.prepare_requested.emit)
        self.prepare_button.hide()
        self._layout.addWidget(self.prepare_button)

    def _build_changes(self) -> None:
        self._heading("What assistants can change")
        for key in AUTHORING_GROUPS:
            self._choice(key, _GROUPS[key], self.group_boxes)
        self.map_hint = self._caption(
            "To change maps, assistants also need to read Maps and to create or "
            "modify records."
        )
        self.map_hint.hide()
        self.review_mode = declare_inspection(QComboBox(), _ENABLE)
        self.review_mode.setAccessibleName("How assistant changes are applied")
        self.review_mode.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.review_mode.addItem("Apply changes directly", False)
        self.review_mode.addItem("Hold changes for my review", True)
        self.review_mode.activated.connect(self._send)
        self._layout.addWidget(self.review_mode)
        self._caption("Undo reverses everything an assistant changed in one step.")
        self.review = ProposalReview(self)
        self.review.hide()
        self._layout.addWidget(self.review)

    def _build_folder(self) -> None:
        self._heading("Image folder (optional)")
        self._caption(
            "Assistants hand over images through this folder. Choose the folder that "
            "contains their workspaces. Without it, you can still select images "
            "yourself when an assistant asks."
        )
        self.folder = self._caption("No folder chosen.")
        self.choose_folder = declare_inspection(
            WrappingPushButton("Choose folder"), _ENABLE
        )
        self.forget_folder = declare_inspection(
            WrappingPushButton("Forget folder"), _ENABLE
        )
        self.choose_folder.clicked.connect(self._pick_folder)
        self.forget_folder.clicked.connect(lambda: self.folder_chosen.emit(""))
        self.forget_folder.setEnabled(False)
        self._layout.addWidget(self.choose_folder)
        self._layout.addWidget(self.forget_folder)

    def _build_activity(self) -> None:
        self._heading("Activity")
        self.details = declare_inspection(
            DisclosureButton("Activity details", self), _ACTIVITY
        )
        self.activity = declare_inspection(QPlainTextEdit(), _ACTIVITY)
        self.activity.setReadOnly(True)
        self.activity.setAccessibleName("AI assistant activity")
        self.activity.hide()
        self.details.toggled.connect(self.activity.setVisible)
        self._layout.addWidget(self.details)
        self._layout.addWidget(self.activity)

    def _theme(self) -> None:
        for heading in self._headings:
            heading.setStyleSheet(StyleHelper.get_section_header_style())
        for caption in self._captions:
            caption.setStyleSheet(StyleHelper.get_supporting_caption_style())
        for button in (self.choose_folder, self.forget_folder, self.prepare_button):
            button.setStyleSheet(StyleHelper.get_action_role_style("secondary"))

    def _send(self) -> None:
        self.policy_changed.emit(
            dict(
                enabled=self.enabled.isChecked(),
                scopes=[k for k, box in self.scope_boxes.items() if box.isChecked()],
                groups=[k for k, box in self.group_boxes.items() if box.isChecked()],
                review=self.review_mode.currentData(),
            )
        )

    def _pick_folder(self) -> None:
        dialog = QFileDialog(self, "Choose the folder for assistant images")
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly)
        dialog.setOption(QFileDialog.Option.DontResolveSymlinks)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.fileSelected.connect(self.folder_chosen.emit)
        dialog.open()

    def render_state(self, state: dict[str, Any]) -> None:
        """Show saved choices and live status. Rendering never changes access."""
        policy = state["policy"]
        self.enabled.setChecked(policy["enabled"])
        for key, box in self.scope_boxes.items():
            box.setChecked(key in policy["scopes"])
        for key, box in self.group_boxes.items():
            box.setChecked(key in policy["groups"])
        self.map_hint.setVisible(
            "change_maps" in policy["groups"]
            and not (
                "maps" in policy["scopes"]
                and {"create", "modify"}.intersection(policy["groups"])
            )
        )
        self.review_mode.setCurrentIndex(int(policy["review"]))
        self.status.setText(self._describe(state))
        semantic = state.get("semantic_state", "unprepared")
        sharing = state["state"] == "Active" and "semantic" in policy["scopes"]
        self.semantic.setText(f"Semantic search: {semantic}")
        self.semantic.setVisible(sharing)
        self.prepare_button.setVisible(sharing and semantic == "unavailable")
        folder = state.get("image_folder", "")
        text = folder or "No folder chosen."
        if state.get("image_folder_failed"):
            text = "That folder cannot be used. Choose a local folder.\n" + text
        self.folder.setText(text)
        self.forget_folder.setEnabled(bool(folder))
        self.activity.setPlainText(json.dumps(state["activity"], indent=2))

    @staticmethod
    def _describe(state: dict[str, Any]) -> str:
        if not state["policy"]["enabled"]:
            return "Off"
        if state["state"] == "Active":
            return f"On · {state['world_name']}"
        if state["message"]:
            return str(state["message"])
        if not state["available"]:
            return "On · Waiting for a world to open"
        return "Starting…"
