"""Management dialog for Base and dated vector geometry states."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from src.core.event_binding import format_moment
from src.gui.dialogs.geometry_timing_dialog import (
    GeometryTimingDialog,
    LinkContext,
    TimingChoice,
    link_description,
)
from src.gui.utils.help_context import declare_inspection
from src.gui.widgets.standard_buttons import StandardButton as QPushButton


class FeatureGeometryStatesDialog(QDialog):
    """Let the user choose an edit, retime, or delete state intent."""

    def __init__(
        self,
        feature_label: str,
        states: list[dict[str, Any]],
        calendar_converter: Any = None,
        parent: Any = None,
        link_context: LinkContext | None = None,
    ) -> None:
        """Initialize the feature-geometry states dialog."""
        super().__init__(parent)
        self.setWindowTitle("Manage Geometry States")
        self.setMinimumWidth(320)
        self.resize(480, 360)
        self._link_context = link_context
        self._states = {str(state["id"]): state for state in states}
        self._calendar_converter = calendar_converter
        self.selected_action: tuple[str, str | None, TimingChoice | None] | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(feature_label))
        self.state_list = declare_inspection(
            QListWidget(self),
            "src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-self-state-list|map.historical-geometry|help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-self-state-list",
        )
        self.state_list.setWordWrap(True)
        self.state_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.state_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.state_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        base_item = QListWidgetItem("Base Geometry")
        base_item.setData(Qt.ItemDataRole.UserRole, None)
        self.state_list.addItem(base_item)
        for state in sorted(states, key=lambda item: float(item["effective_date"])):
            lore_date = float(state["effective_date"])
            label = format_moment(lore_date, calendar_converter)
            follows = link_description(
                state,
                self._other_dates(str(state["id"])),
                link_context,
                calendar_converter,
            )
            if follows:
                label = f"{label}\n{follows}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, str(state["id"]))
            self.state_list.addItem(item)
        self.state_list.setCurrentRow(0)
        layout.addWidget(self.state_list)

        from src.gui.widgets.action_flow_layout import ActionFlowLayout

        actions = ActionFlowLayout()
        edit_button = declare_inspection(
            QPushButton("Edit Geometry", self),
            "src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-edit-button|map.historical-geometry|help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-edit-button",
        )
        date_button = declare_inspection(
            QPushButton("Change timing…", self),
            "src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-date-button|map.historical-geometry|help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-date-button",
        )
        delete_button = declare_inspection(
            QPushButton("Delete", self),
            "src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-delete-button|map.historical-geometry|help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-delete-button",
        )
        close_button = declare_inspection(
            QPushButton("Close", self),
            "src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-close-button|map.historical-geometry|help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-close-button",
        )
        edit_button.clicked.connect(self._edit)
        date_button.clicked.connect(self._change_timing)
        delete_button.clicked.connect(self._delete)
        close_button.clicked.connect(self.reject)
        actions.addWidget(edit_button)
        actions.addWidget(date_button)
        actions.addWidget(delete_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)

    def _selected_state_id(self) -> str | None:
        item = self.state_list.currentItem()
        return (
            str(item.data(Qt.ItemDataRole.UserRole))
            if item and item.data(Qt.ItemDataRole.UserRole) is not None
            else None
        )

    def _edit(self) -> None:
        state_id = self._selected_state_id()
        self.selected_action = (
            "edit_base" if state_id is None else "edit_state",
            state_id,
            None,
        )
        self.accept()

    def _other_dates(self, state_id: str) -> list[float]:
        return [
            float(state["effective_date"])
            for key, state in self._states.items()
            if key != state_id
        ]

    def _change_timing(self) -> None:
        state_id = self._selected_state_id()
        if state_id is None:
            QMessageBox.information(self, "Base Geometry", "Base Geometry has no date.")
            return
        dialog = GeometryTimingDialog(
            self._states[state_id],
            self._other_dates(state_id),
            self._link_context,
            self._calendar_converter,
            self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.choice is not None:
            self.selected_action = ("retime_state", state_id, dialog.choice)
            self.accept()
        dialog.deleteLater()

    def _delete(self) -> None:
        state_id = self._selected_state_id()
        if state_id is None:
            QMessageBox.information(
                self, "Base Geometry", "Base Geometry cannot be deleted."
            )
            return
        if (
            QMessageBox.question(
                self,
                "Delete Geometry State",
                "Delete this dated geometry state?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.selected_action = ("delete_state", state_id, None)
        self.accept()
