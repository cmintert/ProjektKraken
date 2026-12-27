"""Choose when a dated border or path applies: on a date, or with an Event."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from src.core.calendar import CalendarConverter
from src.core.event_binding import (
    EventBinding,
    describe_link,
    format_moment,
    lore_second,
)
from src.core.event_timing.exact import ExactDate, exact_event_date
from src.core.event_timing.resolution import TemporalWorldResolution
from src.gui.dialogs.help_aware_dialog import HelpAwareDialog
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.compact_date_widget import CompactDateWidget
from src.gui.widgets.numeric_inputs import ScrollSafeSpinBox
from src.gui.widgets.responsive_dialog_buttons import ResponsiveDialogButtonBox
from src.gui.widgets.wrapping_combo_box import WrappingComboBox

_OFFSET_UNITS = (
    ("days", "Days", 86400),
    ("hours", "Hours", 3600),
    ("minutes", "Minutes", 60),
    ("seconds", "Seconds", 1),
)
_OFFSET_HELP = {
    "days": "geometry-timing-days|map.historical-geometry|help-inspect-geometry-timing-offset",
    "hours": "geometry-timing-hours|map.historical-geometry|help-inspect-geometry-timing-offset",
    "minutes": "geometry-timing-minutes|map.historical-geometry|help-inspect-geometry-timing-offset",
    "seconds": "geometry-timing-seconds|map.historical-geometry|help-inspect-geometry-timing-offset",
}
_LIMITS = {"days": 2_147_483_647, "hours": 23, "minutes": 59, "seconds": 59}


@dataclass(frozen=True)
class LinkContext:
    """Detached Events and solved dates for previewing a link."""

    events: list[dict[str, Any]]
    resolution: TemporalWorldResolution

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LinkContext:
        """Rebuild the worker's JSON answer."""
        return cls(
            events=sorted(
                data["events"], key=lambda row: (row["name"].casefold(), row["id"])
            ),
            resolution=TemporalWorldResolution.from_dict(data["resolution"]),
        )

    def name(self, event_id: str) -> str:
        """Return an Event's name for creator-facing text."""
        return next(
            (row["name"] for row in self.events if row["id"] == event_id),
            "a missing Event",
        )

    def date(self, link: EventBinding) -> ExactDate:
        """Return the date a link gives now, or why it gives none."""
        return exact_event_date(
            self.resolution, link.event_id, link.endpoint, link.offset_seconds
        )


@dataclass(frozen=True)
class TimingChoice:
    """The date a state applies from, and the Event it follows if any."""

    date: float
    binding: dict[str, Any] | None


def _same_second(date: float, others: Sequence[float]) -> float | None:
    return next((o for o in others if lore_second(o) == lore_second(date)), None)


def link_description(
    state: dict[str, Any],
    other_dates: Sequence[float],
    context: LinkContext | None,
    converter: CalendarConverter | None,
) -> str:
    """Say what a state follows, and why if its date no longer matches."""
    stored = state.get("event_binding")
    if not stored:
        return ""
    if context is None:
        return "Follows an Event"
    link = EventBinding.from_dict(stored)
    text = "Follows " + describe_link(link, context.name(link.event_id))
    result = context.date(link)
    date = float(state["effective_date"])
    if result.date is None:
        return f"{text}\nPaused: {result.reason}"
    if result.date == date:
        return text
    if _same_second(result.date, other_dates) is not None:
        return (
            f"{text}\nPaused: following would put two states of this feature "
            "in the same second."
        )
    return (
        f"{text}\nPaused: the Event now gives "
        f"{format_moment(result.date, converter)}. Use Change timing to apply it."
    )


class GeometryTimingDialog(HelpAwareDialog):
    """Preview one state's timing. Nothing is written until it is accepted."""

    def __init__(
        self,
        state: dict[str, Any],
        other_dates: Sequence[float],
        context: LinkContext | None,
        converter: CalendarConverter | None,
        parent: QWidget | None = None,
    ) -> None:
        """Show the current timing: a fixed date unless the state is linked."""
        super().__init__(parent)
        self.setWindowTitle("Change timing")
        self.setMinimumWidth(320)
        self._date = float(state["effective_date"])
        self._others = list(other_dates)
        self._context = context
        self._converter = converter
        stored = state.get("event_binding")
        self._link = EventBinding.from_dict(stored) if stored else None
        self.choice: TimingChoice | None = None

        layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(layout)
        self.on_date = declare_inspection(
            QRadioButton("On a date", self),
            "geometry-timing-on-date|map.historical-geometry|help-inspect-geometry-timing-mode",
        )
        self.with_event = declare_inspection(
            QRadioButton("With an Event", self),
            "geometry-timing-with-event|map.historical-geometry|help-inspect-geometry-timing-mode",
        )
        layout.addWidget(self.on_date)
        layout.addWidget(self.with_event)
        self._build_date_page(layout)
        self._build_event_page(layout)
        self.result_label = self._label()
        layout.addWidget(self.result_label)
        self.buttons = declare_inspection(
            ResponsiveDialogButtonBox(
                ResponsiveDialogButtonBox.StandardButton.Save
                | ResponsiveDialogButtonBox.StandardButton.Cancel,
                parent=self,
            ),
            "geometry-timing-actions|map.historical-geometry|help-inspect-geometry-timing-actions",
        )
        self.save_button = self.buttons.button(
            ResponsiveDialogButtonBox.StandardButton.Save
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        if context is None:
            self.with_event.setEnabled(False)
            self.with_event.setToolTip("Event dates are unavailable right now.")
        linked = self._link is not None and context is not None
        (self.with_event if linked else self.on_date).setChecked(True)
        self.on_date.toggled.connect(self._refresh)
        self.date_input.value_changed.connect(self._refresh)
        for combo in (self.event_picker, self.endpoint, self.direction):
            combo.currentIndexChanged.connect(self._refresh)
        for spin in self.offsets.values():
            spin.valueChanged.connect(self._refresh)
        self._apply_theme()
        connect_theme(self, self._apply_theme)
        self._refresh()

    def _build_date_page(self, layout: QVBoxLayout) -> None:
        self.date_page = QWidget(self)
        page = QVBoxLayout(self.date_page)
        page.setContentsMargins(0, 0, 0, 0)
        self.date_input = CompactDateWidget(self.date_page)
        if self._converter is not None:
            self.date_input.set_calendar_converter(self._converter)
        self.date_input.set_value(self._date)
        page.addWidget(self.date_input)
        layout.addWidget(self.date_page)

    def _build_event_page(self, layout: QVBoxLayout) -> None:
        self.event_page = QWidget(self)
        form = QFormLayout(self.event_page)
        form.setContentsMargins(0, 0, 0, 0)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.event_picker = declare_inspection(
            WrappingComboBox(self.event_page),
            "geometry-timing-event|map.historical-geometry|help-inspect-geometry-timing-event",
        )
        self.event_picker.addItem("Choose an Event…", "")
        for row in self._context.events if self._context else []:
            self.event_picker.addItem(row["name"], row["id"])
        self.endpoint = declare_inspection(
            WrappingComboBox(self.event_page),
            "geometry-timing-endpoint|map.historical-geometry|help-inspect-geometry-timing-event",
        )
        self.endpoint.addItem("Start of the Event", "start")
        self.endpoint.addItem("End of the Event", "end")
        self.direction = declare_inspection(
            WrappingComboBox(self.event_page),
            "geometry-timing-direction|map.historical-geometry|help-inspect-geometry-timing-offset",
        )
        self.direction.addItem("After", 1)
        self.direction.addItem("Before", -1)
        form.addRow("Event", self.event_picker)
        form.addRow("Follow", self.endpoint)
        form.addRow("Offset direction", self.direction)
        self.offsets: dict[str, ScrollSafeSpinBox] = {}
        remaining = abs(self._link.offset_seconds) if self._link else 0
        for key, caption, size in _OFFSET_UNITS:
            spin = declare_inspection(
                ScrollSafeSpinBox(self.event_page),
                _OFFSET_HELP[key],
            )
            spin.setRange(0, _LIMITS[key])
            amount, remaining = divmod(remaining, size)
            spin.setValue(min(amount, _LIMITS[key]))
            self.offsets[key] = spin
            form.addRow(caption, spin)
        self.repeat_note = self._label(
            "This Event repeats. The border follows the Event's own date, not its "
            "repeats."
        )
        form.addRow(self.repeat_note)
        if self._link is not None:
            self.event_picker.setCurrentIndex(
                max(0, self.event_picker.findData(self._link.event_id))
            )
            self.endpoint.setCurrentIndex(self.endpoint.findData(self._link.endpoint))
            if self._link.offset_seconds < 0:
                self.direction.setCurrentIndex(self.direction.findData(-1))
        layout.addWidget(self.event_page)

    def _label(self, text: str = "") -> QLabel:
        label = QLabel(text, self)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def _chosen_link(self) -> EventBinding | None:
        event_id = self.event_picker.currentData()
        if not event_id:
            return None
        seconds = sum(
            self.offsets[key].value() * size for key, _, size in _OFFSET_UNITS
        )
        return EventBinding(
            event_id,
            self.endpoint.currentData(),
            self.direction.currentData() * seconds,
        )

    def _evaluate(self) -> tuple[TimingChoice | None, str]:
        """Return the choice that can be saved, and the sentence describing it."""
        if self._link is not None and self._context is None:
            return None, "Event dates are unavailable right now. Try again."
        if self.on_date.isChecked():
            if self._link is not None:
                return (
                    TimingChoice(self._date, None),
                    f"Stops following the Event and keeps "
                    f"{format_moment(self._date, self._converter)}. You can choose "
                    "another date afterwards.",
                )
            date = float(self.date_input.get_value())
            choice = TimingChoice(date, None)
        else:
            link = self._chosen_link()
            if link is None or self._context is None:
                return None, "Choose the Event to follow."
            result = self._context.date(link)
            if result.date is None:
                return None, result.reason
            date = result.date
            choice = TimingChoice(date, link.to_dict())
        met = _same_second(date, self._others)
        if met is not None:
            return None, (
                "Another state of this feature is already at "
                f"{format_moment(met, self._converter)}."
            )
        return choice, f"Applies from {format_moment(date, self._converter)}."

    @Slot()
    def _refresh(self) -> None:
        by_date = self.on_date.isChecked()
        self.date_page.setVisible(by_date)
        self.date_input.setEnabled(self._link is None)
        self.event_page.setVisible(not by_date)
        events = self._context.events if self._context else []
        repeats = any(
            row["repeats"] and row["id"] == self.event_picker.currentData()
            for row in events
        )
        self.repeat_note.setVisible(repeats)
        choice, message = self._evaluate()
        self.result_label.setText(message)
        original = TimingChoice(
            self._date, self._link.to_dict() if self._link else None
        )
        self.save_button.setEnabled(choice is not None and choice != original)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Never save from an input.

        QDialog would press its default button for an Enter that an input does
        not use. A focused button handles Enter itself and never reaches here.
        """
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def accept(self) -> None:
        """Keep the previewed choice; an invalid draft stays open."""
        choice, _ = self._evaluate()
        if choice is None:
            return
        self.choice = choice
        super().accept()

    @Slot()
    def _apply_theme(self) -> None:
        self.setStyleSheet(StyleHelper.get_dialog_base_style())
