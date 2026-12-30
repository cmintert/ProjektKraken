"""Native editorial review of immutable MCP proposal revisions."""

from copy import deepcopy
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.mcp_map_preview import MapChangePreview
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.gui.widgets.wrapping_labels import wrapping_label as _label
from src.gui.workers.map_image_loader import MapImage

_CHANGED = (
    "Something this proposal depends on has changed since it was made. "
    "Reject it and ask the assistant for a new one."
)
_PROBLEMS = {
    "NOT_ALLOWED_IN_SETTINGS": (
        "Your settings do not allow this change now. To apply it, turn on "
        "Change maps and the other permissions it needs."
    ),
    "SCOPE_DISABLED": "To apply map changes, let assistants read maps.",
    "WORLD_CHANGED": "The world has changed. Review the proposals again.",
    "OBJECT_ALREADY_ON_MAP": "This record already has a place on the map.",
    "FEATURE_LOCKED": "The layer is locked. Unlock it to apply this change.",
    **dict.fromkeys(
        (
            "CONFLICT",
            "STALE_OBJECT",
            "MISSING_MAP",
            "MISSING_LAYER",
            "MISSING_FEATURE",
            "MISSING_STATE",
        ),
        _CHANGED,
    ),
}
# Everything else about a map change is shown as a picture and a summary.
_MAP_TEXT_FIELDS = ("name", "label", "description", "notes")


def _problem(row: dict[str, Any]) -> str:
    """Say why a proposal cannot be applied as it is."""
    maps = row.get("maps") or {}
    reason = row.get("blocked") or maps.get("problem")
    if not reason:
        return ""
    return str(
        _PROBLEMS.get(reason)
        or maps.get("explanation")
        or f"This change cannot be applied ({reason})."
    )


class ProposalReview(QWidget):
    """Review saved values and edit only fields present in the proposal."""

    requested = Signal(dict)

    def __init__(self, parent: QWidget) -> None:
        """Keep review available independently of external sharing."""
        super().__init__(parent)
        self._edited = False
        self._submitting = False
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
        self.selector = declare_inspection(
            QComboBox(), "mcp.enable|integrations.mcp|help-mcp-enable"
        )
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
        self.discard = WrappingPushButton("Discard unsaved edits")
        self.discard.hide()
        self.discard.clicked.connect(self._discard)
        body.addWidget(self.discard)
        connect_theme(self, self._theme)
        self._theme()
        self.box.hide()

    def _theme(self) -> None:
        for button, role in [
            (self.refresh, "secondary"),
            (self.apply, "primary"),
            (self.reject, "destructive"),
            (self.save, "secondary"),
            (self.discard, "secondary"),
        ]:
            button.setStyleSheet(StyleHelper.get_action_role_style(role))

    def notify(self) -> None:
        """Avoid overwriting a local revision when new proposals arrive."""
        if not self._submitting and not self._edited:
            self.reload()
        else:
            self.status.setText(
                "New proposals available. Finish your revision before refreshing."
            )

    def recheck(self) -> None:
        """Show whether changed permissions allow the pending proposals."""
        if self.rows and not self._submitting and not self._edited:
            self.reload()

    def reload(self) -> None:
        """Refresh from the current world, including after a restart."""
        self.requested.emit({"native": "list"})

    def render_result(self, result: dict[str, Any]) -> None:
        """Keep failed revisions reviewable and require an explicit retry."""
        if result.get("native") == "preview":
            self._preview_result(result)
            return
        data = result.get("data") or {}
        if "rows" in data or result.get("native") == "list":
            if self._submitting:
                return
            if self._edited:
                self.status.setText("Refresh deferred. Save or discard your edits.")
                return
            if result["status"] != "OK":
                self.setVisible(True)
                self.refresh.setText("Refresh failed. Retry Review proposals")
                return
        self._submitting = False
        self.refresh.setEnabled(True)
        self.box.setEnabled(True)
        if result["status"] != "OK":
            reason = result.get("reason_code") or result["status"]
            self.status.setText(
                _PROBLEMS.get(reason) or result.get("explanation") or reason
            )
            return
        if "rows" not in data:
            self._edited = False
            self.box.setEnabled(False)
            self.status.setText("Proposal " + data["outcome"])
            self.reload()
            return
        self._show_rows(data["rows"])

    def _show_rows(self, rows: list[dict[str, Any]]) -> None:
        current = self.selector.currentIndex()
        previous = None
        if current >= 0:
            selected = self.rows[current]
            previous = (selected["client"], selected["key"])
        self.rows = rows
        self.selector.setEnabled(True)
        self.refresh.setText(f"Review proposals ({len(rows)})")
        with QSignalBlocker(self.selector):
            self.selector.clear()
            for index, row in enumerate(rows):
                identity = (row["client"], row["key"])
                self.selector.addItem(
                    f"{row['changeset']['title']} · {row['client'][:12]} · "
                    f"{row['outcome']} · revision {row['revision']}",
                )
                if identity == previous:
                    self.selector.setCurrentIndex(index)
        self._select(self.selector.currentIndex())
        self.setVisible(bool(self.rows))
        self.box.setVisible(bool(self.rows))
        if not self.rows:
            self.status.setText("No pending proposals")

    def _select(self, index: int) -> None:
        if index < 0:
            return
        self._edited = False
        self.discard.hide()
        row = self.rows[index]
        self.ops = deepcopy(row["changeset"]["operations"])
        self.previews: dict[str, bytes] = {}
        self.maps = {
            id(self.ops[change["index"]]): change
            for change in (row.get("maps") or {}).get("changes", [])
        }
        self._backgrounds: dict[str, MapImage] = {}
        self.apply.setEnabled(self._can_apply(row) and not row.get("media"))
        if row.get("media"):
            self.requested.emit(
                dict(
                    native="preview",
                    client=row["client"],
                    key=row["key"],
                    revision=row["revision"],
                )
            )
        self.save.setEnabled(False)
        self._fields()

    def _preview_result(self, result: dict[str, Any]) -> None:
        index = self.selector.currentIndex()
        if index < 0 or self._submitting:
            return
        row = self.rows[index]
        if result.get("target") != (row["client"], row["key"], row["revision"]):
            return
        self.previews = (result.get("data") or {}).get("previews", {})
        if not self.previews or self.previews.keys() != row["media"].keys():
            self.status.setText("Image unavailable. Refresh before applying.")
            return
        self._fields()
        self.apply.setEnabled(
            bool(self.previews) and not self._edited and self._can_apply(row)
        )

    @staticmethod
    def _can_apply(row: dict[str, Any]) -> bool:
        return row["outcome"] == "proposed" and not _problem(row)

    def _background(self, change: dict[str, Any]) -> MapImage:
        """Load each map once, however many changes it shows."""
        token = change.get("background", "")
        source = self.previews.get(token) if token else change.get("image_path", "")
        key = token or change.get("image_path", "")
        found = self._backgrounds.get(key)
        if found is None:
            found = MapImage(self)
            if source is None:
                # The staged picture arrives later and rebuilds this page.
                return found
            self._backgrounds[key] = found
            found.load(source)
        return found

    def _heading(
        self, layout: QVBoxLayout, row: dict[str, Any], op: dict[str, Any]
    ) -> None:
        """Introduce one operation with its picture, map or identity."""
        change = self.maps.get(id(op))
        if op["operation"] == "attach_image":
            self._image(layout, row, op)
        elif change is not None:
            layout.addWidget(MapChangePreview(change, self._background(change)))
        else:
            key = op.get("id", op.get("temp_id"))
            layout.addWidget(
                _label(op["operation"].replace("_", " ").capitalize() + " · " + key)
            )

    def _image(
        self, layout: QVBoxLayout, row: dict[str, Any], op: dict[str, Any]
    ) -> None:
        key = op["staged_image_id"]
        meta = row["media"][key]
        layout.addWidget(
            _label(
                f"Attach image · {op['owner']['kind']} · {meta['owner_name']} · {op['owner'].get('id', op['owner'].get('temp_id'))}"
            )
        )
        layout.addWidget(
            _label(f"{meta['width']} × {meta['height']} · {meta['bytes']:,} bytes")
        )
        if key in self.previews:
            pix = QPixmap()
            if not pix.loadFromData(self.previews[key]):
                self.previews.clear()
                layout.addWidget(_label("Cannot display image."))
                return
            label = QLabel()
            label.setPixmap(
                pix.scaled(
                    180,
                    160,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            layout.addWidget(label)
            zoom = WrappingPushButton("Enlarge image")
            zoom.setStyleSheet(StyleHelper.get_action_role_style("secondary"))
            zoom.clicked.connect(lambda: self._zoom(pix))
            layout.addWidget(zoom)
        else:
            layout.addWidget(_label("Loading image…"))
        op.setdefault("caption", "")

    def _zoom(self, pix: QPixmap) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Image preview")
        area = QScrollArea()
        label = QLabel()
        label.setPixmap(pix)
        area.setWidget(label)
        QVBoxLayout(dialog).addWidget(area)
        dialog.resize(760, 640)
        dialog.exec()

    def _fields(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        row = self.rows[self.selector.currentIndex()]
        problem = _problem(row)
        if problem:
            layout.addWidget(_label(problem))
        for op in self.ops:
            key = op.get("id", op.get("temp_id"))
            self._heading(layout, row, op)
            for field, value in op.items():
                if id(op) in self.maps and field not in _MAP_TEXT_FIELDS:
                    continue
                if field in (
                    "operation",
                    "temp_id",
                    "id",
                    "expected_revision",
                    "owner",
                    "staged_image_id",
                ):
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
                if "id" in op and id(op) not in self.maps:
                    title += (
                        f" · Saved {row.get('current', {}).get(key, {}).get(field, '')}"
                    )
                    observed = row.get("observed", {}).get(key, {}).get(field)
                    if observed != row.get("current", {}).get(key, {}).get(field):
                        title += f" · Originally {observed}"
                if not value and value != 0 and field != "caption":
                    title += " · Clear value"
                layout.addWidget(_label(title))
                edit = declare_inspection(
                    QPlainTextEdit(), "mcp.enable|integrations.mcp|help-mcp-enable"
                )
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
            parts = (
                (
                    consequence["review"]["heading"],
                    f"{consequence['before_text']} → {consequence['after_text']}",
                    consequence["review"]["explanation"],
                    *consequence["border"]["new_order"],
                )
                if consequence.get("kind") == "border"
                else consequence.values()
            )
            layout.addWidget(_label("Timing · " + " · ".join(str(v) for v in parts)))
        self.fields_area.setWidget(page)

    def _remove(self, op: dict[str, Any]) -> None:
        self.ops.remove(op)
        self._dirty()
        self._fields()

    def _discard(self) -> None:
        self._select(self.selector.currentIndex())
        self.selector.setEnabled(True)
        self.status.setText("Unsaved edits discarded.")
        self.reload()

    def _dirty(self) -> None:
        self._edited = True
        self.discard.show()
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
        self._submitting = True
        self.refresh.setEnabled(False)
        self.box.setEnabled(False)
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
