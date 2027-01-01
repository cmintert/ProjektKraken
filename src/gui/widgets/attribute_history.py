"""Present one draft's attribute decisions in the active authoring surface."""

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QTableWidgetItem, QVBoxLayout, QWidget
from shiboken6 import isValid

from src.gui.utils.help_context import declare_inspection
from src.gui.widgets.attribute_history_panel import EventChoice, HistoryPanel
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.services.temporal_entity_draft_service import (
    AttributeIntent,
    needs_decision,
    same_value,
)

if TYPE_CHECKING:
    from src.gui.widgets.entity_editor import EntityEditorWidget


class AttributeHistory(QObject):
    """Own transient intent, never the attribute values or the persisted state."""

    def __init__(self, editor: "EntityEditorWidget") -> None:
        """Connect one pair of editing surfaces to the Entity draft."""
        super().__init__(editor)
        self.editor = editor
        self.table = editor.attribute_editor.table
        self.sheet = editor.sheet_builder
        self.armed: set[str] = set()
        self.intents: dict[str, AttributeIntent] = {}
        self.pending: list[str] = []
        self.key = ""
        self.host: QWidget | None = None
        self.panel = HistoryPanel(editor)
        self.review = declare_inspection(
            WrappingPushButton("Review changes"),
            "attribute-history-review|authoring.details|help-inspect-attribute-history-review",
        )
        self.review.hide()
        self.review.clicked.connect(self._next)
        self.panel.correct.clicked.connect(self._correct)
        self.panel.change.clicked.connect(self._date_change)
        self.panel.edit.clicked.connect(self._edit)
        self.table.currentCellChanged.connect(self._selected)
        self.table.itemDelegate().closeEditor.connect(self._closed)
        self.table.viewport().installEventFilter(self)
        self.sheet.installEventFilter(self)
        self.table.installEventFilter(self)
        self.panel.installEventFilter(self)
        self.sheet.layout_button.toggled.connect(self._layout_mode)
        editor.attribute_editor.editing_value.connect(self._typing)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.focusChanged.connect(self._focus)
        self._position = QTimer(self)
        self._position.setSingleShot(True)
        self._position.timeout.connect(self._place)
        self._resize = QTimer(self)
        self._resize.setSingleShot(True)
        self._resize.timeout.connect(self._fit)
        self._preview = False
        self._choosing = False
        self._using_sheet = False

    def reset(self) -> None:
        """Detach before hydration and forget draft-local choices."""
        self._position.stop()
        self._detach()
        self.armed.clear()
        self.intents.clear()
        old = self.pending
        self.pending = []
        if old:
            self._mark(old)
        self.table.verticalHeader().show()
        self.review.hide()
        self.key = ""
        self._preview = False

    def _format(self, time: float | None) -> str:
        if time is None:
            return "Unknown date"
        converter = getattr(self.editor, "_relation_calendar", None)
        return converter.format_datetime(time) if converter else f"Day {time:g}"

    def refresh_sources(self) -> None:
        """Format provenance with the current world calendar."""
        state = self.editor._temporal_state or {}
        sources = state.get("attribute_sources", {})
        dates = {
            key: self._format(source.get("event_date"))
            for key, source in sources.items()
            if source.get("kind") == "relation"
        }
        self.editor.attribute_editor.set_source_labels(sources, dates)
        self.table.verticalHeader().hide()
        self._selected()

    def _source(self, key: str) -> dict[str, Any]:
        return (
            (self.editor._temporal_state or {})
            .get("attribute_sources", {})
            .get(key, {})
        )

    def _undecided(self, key: str) -> bool:
        state = self.editor._temporal_state or {}
        return needs_decision(
            self._source(key),
            self.editor._temporal_time or 0.0,
            uncertain=key in state.get("ambiguous_attributes", {}),
        )

    def acknowledge(self, submitted: dict[str, AttributeIntent]) -> None:
        """Drop only decisions consumed by this save."""
        for key, intent in submitted.items():
            if self.intents.get(key) == intent:
                self.intents.pop(key)
        self.refresh_sources()
        self.changed()
        if self.pending:
            self._mark([])

    def changed(self) -> None:
        """Reconcile both views against the last committed snapshot."""
        state = self.editor._temporal_state
        now = self.editor._temporal_time
        if state is None or now is None or self.editor._is_loading:
            return
        values = self.editor.attribute_editor.get_attributes()
        original = state["attributes"]
        changed = [
            k
            for k, v in values.items()
            if not k.startswith("_")
            and k in original
            and not same_value(v, original[k])
        ]
        for key in list(self.intents):
            if key in self.armed and key in values and key not in changed:
                continue
            self.armed.discard(key)
            if key not in changed:
                del self.intents[key]
        old = self.pending
        self.pending = [
            k for k in changed if k not in self.intents and self._undecided(k)
        ]
        self._preview = False
        if old != self.pending:
            self._mark(old)
        if self.pending:
            self.editor.autosave_manager.stop_timer()
        if not self.key and self.pending:
            self.key = self.pending[0]
        if self.key and self.key not in values:
            self._detach()
            self.key = ""
        if self.key:
            self._place()

    def _mark(self, old: list[str]) -> None:
        count = len(self.pending)
        self.review.setVisible(bool(count))
        self.review.setText(
            "1 change needs a decision"
            if count == 1
            else f"{count} changes need a decision"
        )
        with self.editor.attribute_editor._bulk_table_update():
            for row, key in enumerate(self.editor.attribute_editor._row_keys()):
                if key not in old and key not in self.pending:
                    continue
                source = self.table.item(row, 3)
                if source:
                    source.setText(
                        "Decide"
                        if key in self.pending
                        else self._format(self._source(key).get("event_date"))
                    )
                pair = self.sheet._pairs.get(key)
                if pair:
                    if pair.key_label.property("originalLabel") is None:
                        pair.key_label.setProperty(
                            "originalLabel", pair.key_label.text()
                        )
                    pair.key_label.setText(
                        ("• " if key in self.pending else "")
                        + pair.key_label.property("originalLabel")
                    )

    def block_save(self, interactive: bool) -> bool:
        """Keep a draft atomic until all historical edits are resolved."""
        if self._preview or self._choosing:
            return True
        if not self.pending:
            return False
        if interactive:
            self.reveal(self.pending[0])
        return True

    def _next(self) -> None:
        if self.pending:
            index = self.pending.index(self.key) + 1 if self.key in self.pending else 0
            self.reveal(self.pending[index % len(self.pending)])

    def reveal(self, key: str) -> None:
        """Reach the requested decision from Save or the review shortcut."""
        self.key = key
        if (
            self._sheet_active()
            and key in self.sheet._pairs
            and not self.sheet._layout_editing
        ):
            self.sheet._pairs[key].value_edit.setFocus()
        else:
            self.editor.inspector.activate_section_id("details")
            self.editor._presentation.composition.details_views.setCurrentIndex(0)
            keys = self.editor.attribute_editor._row_keys()
            if key not in keys:
                return
            self.table.setCurrentCell(keys.index(key), 1)
            item = self.table.item(keys.index(key), 1)
            if item:
                self.table.scrollToItem(item, self.table.ScrollHint.PositionAtTop)
            self.table.setFocus()
        self._place()
        self.panel.correct.setFocus()

    def _layout_mode(self, editing: bool) -> None:
        if editing and self._sheet_active():
            self._detach()
        else:
            self._position.start(0)

    def _focus(self, previous: QWidget | None, current: QWidget | None) -> None:
        if current is self.table:
            self._selected()
            return
        if current is None or not self.sheet.isAncestorOf(current):
            return
        key = current.accessibleName()
        pair = self.sheet._pairs.get(key)
        if pair and current is pair.value_edit:
            self._using_sheet = True
            self.key = key
            self._preview = False
            self._place()

    def _selected(self) -> None:
        if self.editor._is_loading or not self.table.isVisible():
            return
        if self._sheet_active() and not self.table.hasFocus():
            return
        self._using_sheet = False
        item = self.table.item(self.table.currentRow(), 0)
        if item:
            self.key = item.text().strip()
        self._preview = False
        self._position.start(0)

    def _closed(self) -> None:
        self._preview = False
        self._selected()
        if self.editor._is_dirty and not self.pending:
            self.editor.autosave_manager.start_timer()

    def _typing(self, key: str) -> None:
        self.key = key
        self._using_sheet = False
        if not self._preview:
            field = QApplication.focusWidget()
            if field and self.table.isAncestorOf(field):
                field.installEventFilter(self)
            self._preview = True
            self._place()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Reflow on view switches and offer Tab from an edited historical cell."""
        if (
            isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Tab
            and not event.modifiers()
            and self.panel.correct.isVisible()
            and isinstance(watched, QWidget)
            and (watched is self.table or self.table.isAncestorOf(watched))
        ):
            self.panel.correct.setFocus(Qt.FocusReason.TabFocusReason)
            return True
        if (
            event.type() == QEvent.Type.Hide
            and watched is self.sheet
            and not self.host
            and isValid(self.panel)
        ):
            self._detach()
        if event.type() == QEvent.Type.Show and watched in (self.table, self.sheet):
            self._position.start(0)
            if watched is self.sheet and self.pending:
                QTimer.singleShot(0, self, self._refresh_marks)
        elif event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.LayoutRequest,
        ) and watched in (self.panel, self.table.viewport()):
            self._resize.start(0)
        return False

    def _refresh_marks(self) -> None:
        if self.pending:
            self._mark([])

    def _detach(self) -> None:
        if isValid(self.panel):
            self.panel.hide()
            self.panel.setParent(self.editor)
        if self.host and isValid(self.host):
            row = self._host_row()
            if row >= 0:
                self.table.removeRow(row)
        self.host = None

    def _host_row(self) -> int:
        return next(
            (
                r
                for r in range(self.table.rowCount())
                if self.table.cellWidget(r, 0) is self.host
            ),
            -1,
        )

    def _sheet_active(self) -> bool:
        return self.sheet.isVisible() and (
            self._using_sheet or not self.table.isVisible()
        )

    def _place(self) -> None:
        state = self.editor._temporal_state
        if (
            not state
            or self.editor._temporal_time is None
            or self.key not in state["attributes"]
        ):
            self._detach()
            return
        if self._sheet_active() and not self.sheet._layout_editing:
            pair = self.sheet._pairs.get(self.key)
            if not pair:
                return
            if self.panel.parentWidget() is not pair:
                self._detach()
                layout = pair.layout()
                assert layout is not None
                layout.addWidget(self.panel)
                QWidget.setTabOrder(pair.value_edit, self.panel.correct)
        elif self.table.isVisible():
            if not self._in_table():
                return
        else:
            return
        self._render()
        self._resize.start(0)

    def _in_table(self) -> bool:
        keys = self.editor.attribute_editor._row_keys()
        if self.key not in keys:
            self._detach()
            return False
        if self.host and self._host_row() == keys.index(self.key) + 1:
            return True
        self._detach()
        row = self.editor.attribute_editor._row_keys().index(self.key) + 1
        self.host = QWidget()
        layout = QVBoxLayout(self.host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.panel)
        with self.editor.attribute_editor._bulk_table_update():
            self.table.insertRow(row)
            self.table.setSpan(row, 0, 1, 4)
            marker = QTableWidgetItem()
            marker.setFlags(Qt.ItemFlag.NoItemFlags)
            self.table.setItem(row, 0, marker)
            self.table.setCellWidget(row, 0, self.host)
        QWidget.setTabOrder(self.table, self.panel.correct)
        self.table.setVerticalScrollMode(self.table.ScrollMode.ScrollPerPixel)
        return True

    def _fit(self) -> None:
        # A Sheet row is a horizontal box and the table sizes spanned cells
        # independently. Both need the actual wrapped height at this width.
        panel = self.panel
        if not isValid(panel) or not panel.isVisible():
            return
        margins = panel.stack.contentsMargins()
        width = panel.contentsRect().width() - margins.left() - margins.right()
        if width <= 0:
            return
        height = (
            panel.summary.heightForWidth(width)
            + panel.stack.spacing()
            + panel.action_row.heightForWidth(width)
            + margins.top()
            + margins.bottom()
            + 2 * panel.frameWidth()
        )
        if panel.minimumHeight() != height:
            panel.setMinimumHeight(height)
        if self.host and isValid(self.host) and self.host.minimumHeight() != height:
            self.host.setMinimumHeight(height)
            row = self._host_row()
            if row >= 0:
                self.table.resizeRowToContents(row)

    def _render(self) -> None:
        source = self._source(self.key)
        date = ""
        label = "Editing baseline"
        if source.get("kind") == "relation":
            date = self._format(source.get("event_date"))
            label = f"{source.get('event_name') or 'Event'} · {date}"
        now = self._format(self.editor._temporal_time)
        intent = self.intents.get(self.key)
        chosen = ""
        if intent and intent.scope == "dated":
            event = next(
                (
                    name
                    for eid, name, _ in self.editor._dated_events
                    if eid == intent.event_id
                ),
                intent.event_name,
            )
            chosen = f"Changing from {now} · {event}"
        elif intent:
            chosen = f"Correcting {label}"
        ask = self.key in self.pending or (
            self._preview and not intent and self._undecided(self.key)
        )
        same_time = source.get("event_date") == self.editor._temporal_time
        self.panel.present(self.key, label, date, now, ask, chosen, same_time)
        self.panel.change.setEnabled(not self.editor.save_pending)

    def _correct(self) -> None:
        self._select(AttributeIntent("source"))

    def _select(self, intent: AttributeIntent) -> None:
        original = (self.editor._temporal_state or {}).get("attributes", {})
        if same_value(
            original.get(self.key),
            self.editor.attribute_editor.get_attributes().get(self.key),
        ):
            self.armed.add(self.key)
            self.intents[self.key] = intent
            self._render()
            return
        self.intents[self.key] = intent
        self.editor.set_dirty(True)
        self.changed()

    def _edit(self) -> None:
        self.intents.pop(self.key, None)
        if self.key in self.armed:
            self.armed.remove(self.key)
            self._render()
            return
        self.editor.set_dirty(True)
        self.changed()

    def _date_change(self) -> None:
        snapshot = self.editor._capture_temporal_draft()
        if not snapshot or self.editor.save_pending:
            return
        key = self.key
        options = [
            (f"{name} ({eid[:8]})", AttributeIntent("dated", event_id=eid))
            for eid, name, date in self.editor._dated_events
            if date == snapshot.lore_time
        ]
        names = dict.fromkeys(
            i.event_name for i in self.intents.values() if i.event_name
        )
        options.extend(
            (f"{name} (draft)", AttributeIntent("dated", event_name=name))
            for name in names
        )
        self._choosing = True
        self.editor.autosave_manager.stop_timer()
        dialog = EventChoice(self.panel, key, self._format(snapshot.lore_time), options)
        try:
            intent = dialog.choose()
            if (
                intent
                and key == self.key
                and self.editor._temporal_draft_matches(snapshot)
            ):
                self._select(intent)
        finally:
            dialog.deleteLater()
            self._choosing = False
            if self.editor._is_dirty and not self.pending:
                self.editor.autosave_manager.start_timer()
