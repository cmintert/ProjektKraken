"""Shared in-place controls for an active Entity attribute."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.action_flow_layout import ActionFlowLayout
from src.gui.widgets.choice_inputs import ScrollSafeComboBox
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.services.temporal_entity_draft_service import AttributeIntent


def _caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class HistoryPanel(QFrame):
    """One movable control, shared by the table and Sheet."""

    def __init__(self, parent: QWidget) -> None:
        """Build the controls once for this interaction."""
        super().__init__(parent)
        self.hide()
        self.setObjectName("attributeHistory")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        self.summary = _caption("")
        self.stack = layout
        layout.addWidget(self.summary)
        self.action_row = QWidget()
        flow = ActionFlowLayout(self.action_row, uniform_height=True)
        flow.setContentsMargins(0, 0, 0, 0)
        self.correct = declare_inspection(
            WrappingPushButton("Correct"),
            "attribute-history-correct|authoring.details|help-inspect-attribute-history-correct",
        )
        self.change = declare_inspection(
            WrappingPushButton("Change"),
            "attribute-history-change|authoring.details|help-inspect-attribute-history-change",
        )
        self.edit = declare_inspection(
            WrappingPushButton("Edit"),
            "attribute-history-edit|authoring.details|help-inspect-attribute-history-edit",
        )
        for button in (self.correct, self.change, self.edit):
            flow.addWidget(button)
        layout.addWidget(self.action_row)
        self._theme()
        connect_theme(self, self._theme)

    def _theme(self) -> None:
        self.setStyleSheet(StyleHelper.get_mode_panel_style(self.objectName()))

    def present(
        self,
        key: str,
        source: str,
        date: str,
        now: str,
        ask: bool,
        chosen: str,
        same_time: bool,
    ) -> None:
        """Show provenance, an inline choice, or the selected destination."""
        text = chosen or source
        if ask:
            text = f"{source}\nCorrect this entry or keep it and record a change?"
        self.summary.setText(text)
        self.correct.setText(f"Correct {date}" if date else "Edit baseline")
        self.change.setText(
            f"Change from {now}" if not same_time else "Record another change here"
        )
        self.correct.setVisible(ask)
        self.change.setVisible(not chosen)
        self.edit.setVisible(bool(chosen))
        self.correct.setAccessibleName(f"{key} · {self.correct.text()} · {source}")
        self.change.setAccessibleName(
            f"{key} · {self.change.text()} · Keeps earlier history"
        )
        self.edit.setAccessibleName(f"Edit how {key} changes history")
        self.correct.setToolTip(f"Update {source} wherever it supplies this value.")
        self.change.setToolTip(
            "Keep earlier history and record the new value at the viewed time."
        )
        self.show()
        QWidget.setTabOrder(self.correct, self.change)
        QWidget.setTabOrder(self.change, self.edit)


class EventChoice(QDialog):
    """Choose one exact-time Event or name a new one without writing anything."""

    def __init__(
        self,
        parent: QWidget,
        key: str,
        date: str,
        options: list[tuple[str, AttributeIntent]],
    ) -> None:
        """Build the controls once for this interaction."""
        super().__init__(parent)
        self.setWindowTitle("Record a change")
        layout = QVBoxLayout(self)
        layout.addWidget(_caption(f"Change {key} from {date}"))
        self.events = declare_inspection(
            ScrollSafeComboBox(),
            "attribute-history-events|authoring.details|help-inspect-attribute-history-events",
        )
        self.events.setAccessibleName("Event at the viewed time")
        self.events.setSizeAdjustPolicy(
            ScrollSafeComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for label, intent in options:
            self.events.addItem(label, intent)
        self.events.addItem("Create a new Event")
        self.events.setVisible(bool(options))
        layout.addWidget(self.events)
        self.name = declare_inspection(
            QLineEdit(),
            "attribute-history-name|authoring.details|help-inspect-attribute-history-name",
        )
        self.name.setAccessibleName("New Event name")
        self.name.setPlaceholderText("New Event name")
        layout.addWidget(self.name)
        actions = QWidget()
        flow = ActionFlowLayout(actions)
        flow.setContentsMargins(0, 0, 0, 0)
        cancel = declare_inspection(
            WrappingPushButton("Cancel"),
            "attribute-history-cancel|authoring.details|help-inspect-attribute-history-cancel",
        )
        cancel.clicked.connect(self.reject)
        self.apply = declare_inspection(
            WrappingPushButton("Apply"),
            "attribute-history-apply|authoring.details|help-inspect-attribute-history-apply",
        )
        self.apply.setDefault(True)
        self.apply.clicked.connect(self.accept)
        flow.addWidget(cancel)
        flow.addWidget(self.apply)
        layout.addWidget(actions)
        self.events.currentIndexChanged.connect(self._validate)
        self.name.textChanged.connect(self._validate)
        self._validate()
        (self.events if options else self.name).setFocus()
        self.resize(360, self.sizeHint().height())

    def _validate(self) -> None:
        new = self.events.currentData() is None
        self.name.setVisible(new)
        self.apply.setEnabled(not new or bool(self.name.text().strip()))

    def choose(self) -> AttributeIntent | None:
        """Anchor to the field and return a draft-only destination."""
        anchor = self.parentWidget()
        if anchor:
            point = anchor.mapToGlobal(anchor.rect().bottomLeft())
            bounds = anchor.screen().availableGeometry()
            self.move(
                max(bounds.left(), min(point.x(), bounds.right() - self.width())),
                max(bounds.top(), min(point.y(), bounds.bottom() - self.height())),
            )
        if self.exec() != QDialog.DialogCode.Accepted:
            return None
        intent: AttributeIntent | None = self.events.currentData()
        return intent or AttributeIntent("dated", event_name=self.name.text().strip())
