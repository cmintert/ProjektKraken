"""Native editorial review of immutable MCP proposal revisions."""

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.wrapping_buttons import WrappingPushButton


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class ProposalReview(QWidget):
    """Review saved values and edit only fields present in the proposal."""

    requested = Signal(dict)

    def __init__(self, parent: QWidget) -> None:
        """Keep review available independently of external sharing."""
        super().__init__(parent)
        self.rows: list[dict[str, Any]] = []
        layout = QVBoxLayout(self)
        self.refresh = WrappingPushButton("Review proposals")
        self.refresh.clicked.connect(self.reload)
        layout.addWidget(self.refresh)
        self.status = _label("")
        layout.addWidget(self.status)
        self.box = QWidget()
        layout.addWidget(self.box)
        body = QVBoxLayout(self.box)
        self.selector = QComboBox()
        self.selector.setAccessibleName("Pending proposals")
        self.selector.currentIndexChanged.connect(self._select)
        self.selector.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        body.addWidget(self.selector)
        self.fields_area = QScrollArea()
        self.fields_area.setWidgetResizable(True)
        self.fields_area.setMinimumHeight(220)
        body.addWidget(self.fields_area)
        self.save = WrappingPushButton("Save revised proposal")
        self.apply = WrappingPushButton("Apply reviewed revision")
        self.reject = WrappingPushButton("Reject proposal")
        for button, action in [
            (self.save, "revise"),
            (self.apply, "apply"),
            (self.reject, "reject"),
        ]:
            button.clicked.connect(lambda checked=False, a=action: self._send(a))
            body.addWidget(button)
        connect_theme(self, self._theme)
        self._theme()
        self.box.hide()

    def _theme(self) -> None:
        for button, role in [
            (self.refresh, "secondary"),
            (self.apply, "primary"),
            (self.reject, "destructive"),
            (self.save, "secondary"),
        ]:
            button.setStyleSheet(StyleHelper.get_action_role_style(role))

    def notify(self) -> None:
        """Avoid overwriting a local revision when new proposals arrive."""
        if self.box.isEnabled() and not self.save.isEnabled():
            self.reload()
        else:
            self.status.setText(
                "New proposals available. Finish your revision before refreshing."
            )

    def reload(self) -> None:
        """Refresh from the current world, including after a restart."""
        self.requested.emit({"native": "list"})

    def render_result(self, result: dict[str, Any]) -> None:
        """Keep failed revisions reviewable and require an explicit retry."""
        self.box.setEnabled(True)
        data = result.get("data") or {}
        if result["status"] != "OK":
            self.status.setText(result.get("reason_code") or result["status"])
            return
        if "rows" not in data:
            self.status.setText("Proposal " + data["outcome"])
            self.reload()
            return
        self.rows = data["rows"]
        self.selector.setEnabled(True)
        self.refresh.setText(f"Review proposals ({len(self.rows)})")
        self.selector.clear()
        for row in self.rows:
            self.selector.addItem(
                f"{row['changeset']['title']} · {row['client'][:12]} · {row['outcome']} · revision {row['revision']}"
            )
        self.box.setVisible(bool(self.rows))
        if not self.rows:
            self.status.setText("No pending proposals")

    def _select(self, index: int) -> None:
        if index < 0:
            return
        row = self.rows[index]
        self.ops = deepcopy(row["changeset"]["operations"])
        self.apply.setEnabled(row["outcome"] == "proposed")
        self.save.setEnabled(False)
        self._fields()

    def _fields(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        row = self.rows[self.selector.currentIndex()]
        for op in self.ops:
            key = op.get("id", op.get("temp_id"))
            layout.addWidget(
                _label(op["operation"].replace("_", " ").capitalize() + " · " + key)
            )
            for field, value in op.items():
                if field in ("operation", "temp_id", "id", "expected_revision"):
                    continue
                if field in ("source", "target"):
                    layout.addWidget(
                        _label(
                            field.capitalize()
                            + " · "
                            + value["kind"]
                            + " "
                            + value.get("id", value.get("temp_id", ""))
                        )
                    )
                    continue
                title = field.replace("_", " ").capitalize()
                if "id" in op:
                    title += (
                        f" · Saved {row.get('current', {}).get(key, {}).get(field, '')}"
                    )
                    observed = row.get("observed", {}).get(key, {}).get(field)
                    if observed != row.get("current", {}).get(key, {}).get(field):
                        title += f" · Originally {observed}"
                if not value and value != 0:
                    title += " · Clear value"
                layout.addWidget(_label(title))
                edit = QPlainTextEdit()
                edit.setTabChangesFocus(True)
                edit.setAccessibleName(title)
                edit.setPlainText(
                    "\n".join(value)
                    if field == "tags"
                    else ""
                    if value is None
                    else str(value)
                )
                edit.setMaximumHeight(120 if field == "description" else 58)
                edit.textChanged.connect(
                    lambda e=edit, o=op, f=field: self._edit(o, f, e.toPlainText())
                )
                layout.addWidget(edit)
            remove = WrappingPushButton("Remove operation")
            remove.setEnabled(len(self.ops) > 1)
            remove.clicked.connect(lambda checked=False, o=op: self._remove(o))
            layout.addWidget(remove)
        for consequence in (row.get("timing") or {}).get("consequences", []):
            layout.addWidget(
                _label("Timing · " + " · ".join(str(v) for v in consequence.values()))
            )
        self.fields_area.setWidget(page)

    def _remove(self, op: dict[str, Any]) -> None:
        self.ops.remove(op)
        self._dirty()
        self._fields()

    def _dirty(self) -> None:
        self.apply.setEnabled(False)
        self.save.setEnabled(True)
        self.selector.setEnabled(False)
        self.status.setText("Save the revision to recheck references and timing.")

    def _edit(self, op: dict[str, Any], field: str, text: str) -> None:
        self._dirty()
        value: Any = text
        if field == "tags":
            value = text.splitlines()
        if field in ("notes", "citation") and not text:
            value = None
        if field in ("lore_date", "lore_duration"):
            try:
                value = float(text)
            except ValueError:
                pass
        op[field] = value

    def _send(self, action: str) -> None:
        row = self.rows[self.selector.currentIndex()]
        self.box.setEnabled(False)
        self.selector.setEnabled(True)
        self.status.setText("Checking proposal…")
        self.requested.emit(
            dict(
                native=action,
                key=row["key"],
                client=row["client"],
                revision=row["revision"],
                operations=self.ops,
            )
        )
