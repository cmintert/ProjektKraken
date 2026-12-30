"""Compact Date Widget Module.

Provides a polished, calendar-aware date input widget with:
- Year spinbox
- Month dropdown (populated from calendar)
- Day dropdown (adjusts to month length)
- Optional time inputs (hour/minute/second)
- Calendar popup button
- Live preview of formatted date
"""

import logging
import math
import os
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal, Slot
from PySide6.QtGui import QIcon, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.core.calendar import CalendarConverter, CalendarDate
from src.core.date_parser import DateParser
from src.core.temporal_expression import (
    TemporalExpression,
    TemporalPrecision,
    TemporalQualifier,
)
from src.core.theme_manager import ThemeManager
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.icon_loader import load_icon
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.choice_inputs import ScrollSafeComboBox
from src.gui.widgets.numeric_inputs import ScrollSafeSpinBox
from src.gui.widgets.standard_buttons import StandardButton as QPushButton
from src.gui.widgets.wrapping_combo_box import WrappingComboBox as QComboBox

logger = logging.getLogger(__name__)

_SECONDS_PER_DAY = 86400
# Stored dates are floats, so a whole second can sit just below its own value.
_SECOND_TOLERANCE = 1e-3
# Clock precisions, coarsest first, with the seconds each one can tell apart.
_CLOCK_PRECISIONS = (
    (TemporalPrecision.HOUR, 3600),
    (TemporalPrecision.MINUTE, 60),
    (TemporalPrecision.SECOND, 1),
)


def _split_day(value: float) -> tuple[int, int]:
    """Split a lore date into its day and the whole second shown on the clock."""
    day = math.floor(value)
    slack = max(_SECOND_TOLERANCE, 2 * math.ulp(value) * _SECONDS_PER_DAY)
    seconds = int((value - day) * _SECONDS_PER_DAY + slack)
    if seconds >= _SECONDS_PER_DAY:
        return day + 1, seconds - _SECONDS_PER_DAY
    return day, seconds


class CompactDateWidget(QWidget):
    """A polished date input widget with calendar-aware dropdowns.

    Features:
    - Year spinbox
    - Month dropdown with calendar-specific names
    - Day dropdown that adjusts to month length
    - Hour/Minute/Second inputs for time
    - Calendar popup for visual date selection
    - Live preview of formatted date
    - Direct text input parsing

    Signals:
        value_changed: Emitted when the date value changes.
    """

    value_changed = Signal(float)
    draft_changed = Signal(bool)
    range_end_selected = Signal(object)

    def __init__(
        self, parent: Optional[QWidget] = None, *, text_first: bool = False
    ) -> None:
        """Initializes the compact date widget.

        Args:
            parent: Parent widget.
            text_first: Opt into draft-aware text entry for the event inspector.

        """
        super().__init__(parent)
        self._text_first = text_first
        self._compact_event_start = False
        self._draft_pending = False
        self._accepted_value = 0.0
        # The value last loaded and the fields it produced, so that an
        # untouched control hands back exactly what it was given.
        self._loaded: tuple[float, tuple[object, ...]] | None = None
        self._expression: TemporalExpression | None = None
        self.allow_duration_range = False
        # Set size policy to prevent vertical squashing
        from PySide6.QtWidgets import QSizePolicy

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._converter: CalendarConverter | None = None
        self._calendar_key: str | None = None
        self._parser: Optional[DateParser] = None
        self._updating = False

        self._setup_ui()
        self._connect_signals()
        if text_first:
            self._setup_text_first()

    def _setup_text_first(self) -> None:
        """Promote typed entry while retaining all structured controls."""
        from src.gui.widgets.editor_presentation import DisclosureButton

        layout = self.layout()
        assert isinstance(layout, QVBoxLayout)
        row_item = layout.itemAt(0)
        assert row_item is not None
        date_row = row_item.layout()
        assert isinstance(date_row, QHBoxLayout)
        date_row.removeWidget(self._date_chip)
        date_row.removeWidget(self.btn_time_toggle)
        date_row.takeAt(date_row.count() - 1)
        time_layout = self._time_container.layout()
        assert time_layout is not None
        time_layout.removeWidget(self.txt_date)
        self.txt_date.setMinimumWidth(0)
        self.txt_date.setMaximumWidth(16777215)
        self.txt_date.setMinimumHeight(32)
        self.txt_date.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.txt_date.setAccessibleName("Date")
        date_row.insertWidget(0, self.txt_date, 1)
        date_row.setStretch(0, 1)
        self.btn_calendar.setFixedSize(32, 32)
        self.btn_calendar.setAccessibleName("Choose date from calendar")
        self.date_fields_button = declare_inspection(
            DisclosureButton("Date details & uncertainty…", self),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-text-first-self-date-fields-button|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-text-first-self-date-fields-button",
        )
        options_row = QGridLayout()
        options_row.setContentsMargins(0, 0, 0, 0)
        self._date_options_grid = options_row
        options_row.addWidget(self.date_fields_button, 0, 0)
        options_row.addWidget(self.btn_time_toggle, 0, 1)
        layout.insertLayout(1, options_row)
        layout.insertWidget(2, self._date_chip)
        chip_layout = self._date_chip.layout()
        assert isinstance(chip_layout, QHBoxLayout)
        fields = (self.spin_year, self.combo_month, self.combo_day)
        for field in fields:
            chip_layout.removeWidget(field)
            field.setMinimumWidth(0)
            field.setMaximumWidth(16777215)
            field.setMinimumHeight(32)
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.spin_year.setPrefix("")
        layout_holder = QWidget(self)
        layout_holder.setLayout(chip_layout)
        layout_holder.hide()
        layout_holder.deleteLater()
        self._structured_grid = QGridLayout(self._date_chip)
        self._structured_grid.setContentsMargins(4, 4, 4, 4)
        self._structured_grid.setSpacing(6)
        self._structured_fields: list[tuple[QLabel, QWidget]] = [
            (QLabel(title), field)
            for title, field in zip(("Year", "Month", "Day"), fields, strict=True)
        ]
        self._structured_compact: bool | None = None
        for component_label, component_widget in self._structured_fields:
            component_label.setBuddy(component_widget)
            component_widget.setAccessibleName(component_label.text())
        self._reflow_structured_fields()
        self._date_chip.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.date_fields_button.toggled.connect(self._date_chip.setVisible)
        self._qualification_row = QWidget(self)
        # Stack the label above the choice so its longest option does not
        # force a horizontal scrollbar in a compact inspector.
        qualification_layout = QVBoxLayout(self._qualification_row)
        qualification_layout.setContentsMargins(0, 0, 0, 0)
        qualification_label = QLabel("Date qualification")
        qualification_label.setWordWrap(True)
        qualification_layout.addWidget(qualification_label)
        from src.gui.widgets.wrapping_combo_box import WrappingComboBox

        self.qualifier_combo = declare_inspection(
            WrappingComboBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-text-first-self-qualifier-combo|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-text-first-self-qualifier-combo",
        )
        for label, qualifier in (
            ("Asserted", TemporalQualifier.ASSERTED),
            ("Approximate", TemporalQualifier.APPROXIMATE),
            ("Uncertain", TemporalQualifier.UNCERTAIN),
            ("Approximate and uncertain", TemporalQualifier.APPROXIMATE_UNCERTAIN),
            ("Estimated", TemporalQualifier.ESTIMATED),
            ("Calculated", TemporalQualifier.CALCULATED),
        ):
            self.qualifier_combo.addItem(label, qualifier.value)
        self.qualifier_combo.setAccessibleName("Date qualification")
        qualification_layout.addWidget(self.qualifier_combo)
        layout.insertWidget(3, self._qualification_row)
        self._qualification_row.hide()

        from src.gui.widgets.wrapping_buttons import WrappingPushButton

        self.limits_button = declare_inspection(
            WrappingPushButton("Possible date limits…"),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-text-first-self-limits-button|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-text-first-self-limits-button",
        )
        layout.insertWidget(4, self.limits_button)
        self.limits_button.hide()
        self.date_fields_button.toggled.connect(self.limits_button.setVisible)
        self.limits_button.clicked.connect(self._edit_limits)
        self.date_fields_button.toggled.connect(self._qualification_row.setVisible)
        self.date_fields_button.toggled.connect(self._refresh_layout_hint)
        self.qualifier_combo.currentIndexChanged.connect(self._on_qualifier_changed)
        self.btn_time_toggle.setText("Time…")
        self.btn_time_toggle.setIcon(QIcon())
        self.btn_time_toggle.setMinimumSize(0, 32)
        self.btn_time_toggle.setMaximumSize(16777215, 16777215)
        self.btn_time_toggle.setAccessibleName("Show time fields")
        self.feedback = QLabel(self)
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.txt_date.textEdited.connect(self._on_draft_edited)
        self.txt_date.installEventFilter(self)
        for field in (self.combo_month, self.combo_day):
            field.installEventFilter(self)
            field.setToolTip("Choose a component, or press Delete to leave it unknown.")
        self._sync_entry_availability()

    def take_event_start_options(self, parent: QWidget) -> QWidget:
        """Mount the existing secondary start fields in the Event disclosure."""
        self._compact_event_start = True
        layout = self.layout()
        assert isinstance(layout, QVBoxLayout)
        options = QWidget(parent)
        body = QVBoxLayout(options)
        body.setContentsMargins(0, 0, 0, 0)
        layout.removeItem(self._date_options_grid)
        body.addLayout(self._date_options_grid)
        for field in (
            self._date_chip,
            self._qualification_row,
            self.limits_button,
            self._time_container,
        ):
            hidden = field.isHidden()
            layout.removeWidget(field)
            body.addWidget(field)
            field.setHidden(hidden)
        self._sync_entry_availability()
        self._refresh_layout_hint(False)
        return options

    @property
    def needs_structured_entry(self) -> bool:
        """Whether the text-first field has to offer its structured fallback."""
        return self._parser is None

    def _refresh_layout_hint(self, _expanded: bool) -> None:
        """Recalculate the fixed-height card after disclosure changes."""
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
            required = layout.minimumSize().height()
            if self.minimumHeight() != required:
                self.setMinimumHeight(required)
        self.updateGeometry()

    def event(self, event: QEvent) -> bool:
        """Propagate child reflow heights through the fixed-height date card."""
        result = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and getattr(
            self, "_text_first", False
        ):
            self._refresh_layout_hint(False)
        return result

    def _reflow_structured_fields(self) -> None:
        """Stack the live date components when their pane cannot fit labels."""
        from src.gui.widgets.editor_presentation import COMPACT_EDITOR_WIDTH

        compact = self.width() < COMPACT_EDITOR_WIDTH
        if compact == self._structured_compact:
            return
        self._structured_compact = compact
        self._date_options_grid.removeWidget(self.btn_time_toggle)
        self._date_options_grid.addWidget(
            self.btn_time_toggle, 1 if compact else 0, 0 if compact else 1
        )
        self._date_options_grid.invalidate()
        for index, (label, field) in enumerate(self._structured_fields):
            self._structured_grid.removeWidget(label)
            self._structured_grid.removeWidget(field)
            if compact:
                self._structured_grid.addWidget(label, index * 2, 0)
                self._structured_grid.addWidget(field, index * 2 + 1, 0)
            else:
                self._structured_grid.addWidget(label, 0, index)
                self._structured_grid.addWidget(field, 1, index)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        """Use the date widget's available width, including split panes."""
        super().resizeEvent(event)
        if self._text_first and hasattr(self, "_structured_grid"):
            self._reflow_structured_fields()

    def _sync_entry_availability(self) -> None:
        if not self._text_first:
            return
        available = self._parser is not None
        self.txt_date.setVisible(available)
        self.btn_calendar.setEnabled(available)
        if not available or not self._compact_event_start:
            self.date_fields_button.setChecked(not available)
            self._date_chip.setVisible(not available)
        elif not self.date_fields_button.isEnabled():
            self.date_fields_button.setChecked(False)
        if not self._draft_pending:
            self.set_date_feedback(
                "" if available else "Use date fields until a calendar is available."
            )
        if self._compact_event_start:
            self.date_fields_button.setEnabled(available)
        if available and self._converter is not None:
            example = self._entry_text()
            self.txt_date.setPlaceholderText(example)
            self.txt_date.setToolTip(f"Enter a calendar date, for example {example}")
            self._accepted_value = self.get_value()
            self._show_accepted_date()

    def _edit_limits(self) -> None:
        """Collect explicit occurrence limits without changing the event duration."""
        from dataclasses import replace

        from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QFormLayout

        from src.core.temporal_authoring import (
            explicit_limit_text,
            with_explicit_limits,
        )

        if self._parser is None or not self.commit_draft():
            return
        parser = self._parser
        expression = self._expression or parser.parse_expression(self._entry_text())
        dialog = QDialog(self)
        dialog.setWindowTitle("Possible date limits")
        dialog.setStyleSheet(StyleHelper.get_dialog_base_style())
        layout = QVBoxLayout(dialog)
        hint = QLabel(
            "Limits bound when the occurrence can happen. The until limit includes the whole entered period. These are not duration endpoints."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form = QFormLayout()
        editors = []
        for label, value in (
            ("Possible from", expression.explicit_outer_start),
            ("Possible until", expression.explicit_outer_end),
        ):
            enabled = declare_inspection(
                QCheckBox(label),
                "src-gui-widgets-compact-date-widget-compactdatewidget-edit-limits-enabled|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-edit-limits-enabled",
            )
            enabled.setChecked(value is not None)
            field = declare_inspection(
                QLineEdit(),
                "src-gui-widgets-compact-date-widget-compactdatewidget-edit-limits-field|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-edit-limits-field",
            )
            field.setAccessibleName(label)
            # Stored upper limits are exclusive; show the last included period.
            text = (
                explicit_limit_text(
                    value, parser.converter, upper=label == "Possible until"
                )
                if value is not None
                else ""
            )
            field.setText(text)
            field.setEnabled(enabled.isChecked())
            enabled.toggled.connect(field.setEnabled)
            form.addRow(enabled, field)
            editors.append((enabled, field, text, value))
        layout.addLayout(form)
        error = QLabel()
        error.setWordWrap(True)
        error.setStyleSheet(StyleHelper.get_error_label_style())
        layout.addWidget(error)
        actions = declare_inspection(
            QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok
                | QDialogButtonBox.StandardButton.Cancel
            ),
            "src-gui-widgets-compact-date-widget-compactdatewidget-edit-limits-actions|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-edit-limits-actions",
        )
        layout.addWidget(actions)

        def apply() -> None:
            try:
                values: list[float | None] = []
                for index, (enabled, field, original, old_value) in enumerate(editors):
                    if not enabled.isChecked():
                        values.append(None)
                    elif field.text() == original and old_value is not None:
                        values.append(old_value)
                    else:
                        if not field.text().strip():
                            raise ValueError("Enter a date for each enabled limit.")
                        bound = with_explicit_limits(
                            expression,
                            parser,
                            field.text().strip() if index == 0 else "",
                            field.text().strip() if index == 1 else "",
                        )
                        values.append(
                            bound.explicit_outer_start
                            if index == 0
                            else bound.explicit_outer_end
                        )
                updated = replace(
                    expression,
                    explicit_outer_start=values[0],
                    explicit_outer_end=values[1],
                )
                problem = updated.resolve_bounds(parser.converter).error
                if problem:
                    raise ValueError(problem)
                self.set_expression(updated)
                self.value_changed.emit(self.get_value())
                dialog.accept()
            except ValueError as exc:
                error.setText(str(exc))

        actions.accepted.connect(apply)
        actions.rejected.connect(dialog.reject)
        dialog.exec()

    def _on_qualifier_changed(self, _index: int) -> None:
        """Publish an intentional qualification edit without changing precision."""
        if self._updating or self._parser is None:
            return
        from dataclasses import replace

        expression = self._expression or self._parser.parse_expression(
            self._entry_text()
        )
        expression = replace(
            expression,
            original_text=None,
            qualifier=TemporalQualifier(self.qualifier_combo.currentData()),
        )
        self.set_expression(expression)
        self.value_changed.emit(self.get_value())

    def _on_draft_edited(self, _text: str) -> None:
        self._draft_pending = True
        self.set_date_feedback(
            "Date not validated yet. Enter or leave the field to validate; "
            "Esc to restore. Validation does not save changes."
        )
        self.draft_changed.emit(True)

    def has_pending_draft(self) -> bool:
        """Return whether typed input is awaiting acceptance."""
        return self._draft_pending

    def commit_draft(self) -> bool:
        """Accept parseable text without altering values on invalid input."""
        if not self._draft_pending:
            return True
        try:
            if self._parser is None:
                raise ValueError("No calendar is available")
            expression, range_end = self._parse_draft_expression()
            timestamp = expression.representative_time(self._parser.converter)
        except (ValueError, TypeError, OverflowError):
            self.set_date_feedback(
                "Date not recognized. Use this calendar's date format, "
                "choose a date, or press Esc to restore."
            )
            self.txt_date.setAccessibleDescription(self.feedback.text())
            return False
        self._draft_pending = False
        self.set_value(timestamp)
        self.set_expression(expression)
        self.value_changed.emit(timestamp)
        if range_end is not None:
            self.range_end_selected.emit(range_end)
        self.draft_changed.emit(False)
        return True

    def _parse_draft_expression(
        self,
    ) -> tuple[TemporalExpression, TemporalExpression | None]:
        """Require an explicit meaning for a bare date range."""
        assert self._parser is not None
        text = self.txt_date.text().strip()
        try:
            return self._parser.parse_expression(text), None
        except ValueError:
            start, end = self._parser.parse_range_expressions(text)
        options = ["Occurred sometime within this range"]
        if self.allow_duration_range:
            options.append("Lasted from the first date to the second")
        selected, accepted = QInputDialog.getItem(
            self,
            "What does this date range mean?",
            "Range meaning",
            options,
            0,
            False,
        )
        if not accepted:
            raise ValueError("Choose the range meaning or restore the previous date")
        if selected == options[0]:
            expression = self._parser.parse_expression(
                f"between {start.display_text(self._converter)} and {end.display_text(self._converter)}"
            )
            return expression, None
        return start, end

    def cancel_draft(self) -> None:
        """Restore the last accepted value without publishing an edit."""
        if self._draft_pending:
            self._draft_pending = False
            expression = self._expression
            self.set_value(self._accepted_value)
            if expression is not None:
                self.set_expression(expression)
            self.draft_changed.emit(False)

    def _show_accepted_date(self) -> None:
        if self._converter is not None and not self._draft_pending:
            text = (
                self._expression.display_text(self._converter)
                if self._expression
                else self._converter.format_date(self.get_value())
            )
            self.txt_date.setText(self._entry_text())
            self.set_date_feedback("" if self._compact_event_start else f"Date: {text}")
            self.txt_date.setAccessibleDescription("")

    def set_date_feedback(self, text: str) -> None:
        """Show validation and recovery messages only when there is text."""
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def accepted_date_text(self) -> str:
        """Describe the accepted value without echoing a pending text edit."""
        return self._entry_text() if self._converter is not None else ""

    def _entry_text(self) -> str:
        """Use existing parser syntax for the editable date representation."""
        if self._expression is not None:
            return self._expression.display_text(self._converter)
        day = self.combo_day.currentIndex() + 1
        year = self.spin_year.value()
        month = self.combo_month.currentText()
        if self._parser is not None and month.lower() in self._parser.month_lookup:
            text = f"{day} {month} {year}"
        else:
            text = f"{year}-{self.combo_month.currentIndex() + 1:02d}-{day:02d}"
        hour, minute = self.spin_hour.value(), self.spin_minute.value()
        second = self.spin_second.value()
        if hour or minute or second:
            text += f" {hour:02d}:{minute:02d}"
        if second:
            text += f":{second:02d}"
        return text

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Let Escape cancel only this field's unaccepted date draft."""
        if (
            watched in (self.combo_month, self.combo_day)
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() in {Qt.Key.Key_Delete, Qt.Key.Key_Backspace}
        ):
            assert isinstance(watched, QComboBox)
            watched.setCurrentIndex(-1)
            self._on_input_changed()
            return True
        if (
            watched is self.txt_date
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
            and self._draft_pending
        ):
            self.cancel_draft()
            return True
        return super().eventFilter(watched, event)

    def _setup_ui(self) -> None:
        """Sets up the widget UI."""
        from PySide6.QtWidgets import QSizePolicy

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(2)

        # ── Row 1: date chip + toggle buttons ─────────────────────────────
        date_row = QHBoxLayout()
        date_row.setSpacing(4)

        # Date chip: grouped QFrame for Year / Month / Day
        self._date_chip = QFrame()
        self._date_chip.setObjectName("date_chip")
        chip_layout = QHBoxLayout(self._date_chip)
        chip_layout.setContentsMargins(4, 1, 4, 1)
        chip_layout.setSpacing(0)

        self.spin_year = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-year|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-year",
        )
        self.spin_year.setRange(-999999, 999999)
        self.spin_year.setValue(1)
        self.spin_year.setPrefix("Year ")
        self.spin_year.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.spin_year.setFixedWidth(130)
        chip_layout.addWidget(self.spin_year, stretch=0)

        self.combo_month = declare_inspection(
            ScrollSafeComboBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-combo-month|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-combo-month",
        )
        self.combo_month.setProperty("actionLabelDataValue", True)
        self.combo_month.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.combo_month.setFixedWidth(100)
        chip_layout.addWidget(self.combo_month, stretch=0)

        self.combo_day = declare_inspection(
            ScrollSafeComboBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-combo-day|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-combo-day",
        )
        self.combo_day.setProperty("actionLabelDataValue", True)
        self.combo_day.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.combo_day.setFixedWidth(70)
        chip_layout.addWidget(self.combo_day, stretch=0)

        self._date_chip.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        date_row.addWidget(self._date_chip, stretch=0)

        # Time toggle button (clock icon)
        from src.gui.widgets.standard_buttons import StandardButton

        self.btn_time_toggle = declare_inspection(
            StandardButton(""),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-btn-time-toggle|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-btn-time-toggle",
        )
        self.btn_time_toggle.setAccessibleName("Show time fields")
        self.btn_time_toggle.setFixedSize(32, 24)
        self.btn_time_toggle.setCheckable(True)
        self.btn_time_toggle.setToolTip(
            "Show / hide time input (auto-shown for non-midnight dates)"
        )
        date_row.addWidget(self.btn_time_toggle, stretch=0)

        # Calendar button
        self.btn_calendar = declare_inspection(
            QPushButton(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-btn-calendar|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-btn-calendar",
        )
        self.btn_calendar.setAccessibleName("Choose date from calendar")
        self.btn_calendar.setFixedSize(32, 24)
        self.btn_calendar.setToolTip("Open calendar picker")
        date_row.addWidget(self.btn_calendar, stretch=0)
        date_row.addStretch(1)

        theme = ThemeManager().get_theme()
        self._update_icons(theme)

        main_layout.addLayout(date_row)

        # ── Row 2: time inputs (collapsible) ──────────────────────────────
        self._time_container = QWidget()
        self._time_container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        time_layout = QVBoxLayout(self._time_container)
        time_layout.setContentsMargins(0, 0, 0, 0)
        time_layout.setSpacing(4)
        time_row = QHBoxLayout()
        time_row.setSpacing(8)
        time_layout.addLayout(time_row)

        self.spin_hour = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-hour|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-hour",
        )
        self.spin_hour.setRange(0, 23)
        self.spin_hour.setValue(0)
        self.spin_hour.setSuffix("h")
        self.spin_hour.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # The shared spinbox theme reserves space for a 16px arrow column and
        # 20px of right padding.  65px leaves too little room for a two-digit
        # value plus its unit, particularly under Windows font metrics.
        self.spin_hour.setFixedWidth(88)
        time_row.addWidget(self.spin_hour, stretch=0)

        self.spin_minute = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-minute|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-minute",
        )
        self.spin_minute.setRange(0, 59)
        self.spin_minute.setValue(0)
        self.spin_minute.setSuffix("m")
        self.spin_minute.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.spin_minute.setFixedWidth(88)
        time_row.addWidget(self.spin_minute, stretch=0)

        self.spin_second = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-second|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-spin-second",
        )
        self.spin_second.setRange(0, 59)
        self.spin_second.setValue(0)
        self.spin_second.setSuffix("s")
        self.spin_second.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.spin_second.setFixedWidth(88)
        time_row.addWidget(self.spin_second, stretch=0)
        time_row.addStretch(1)
        for spin, name in (
            (self.spin_hour, "Hour"),
            (self.spin_minute, "Minute"),
            (self.spin_second, "Second"),
        ):
            spin.setAccessibleName(name)

        self.txt_date = declare_inspection(
            QLineEdit(),
            "src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-txt-date|date.precision|help-inspect-src-gui-widgets-compact-date-widget-compactdatewidget-setup-ui-self-txt-date",
        )
        self.txt_date.setPlaceholderText("Type date...")
        self.txt_date.setToolTip("Enter date text (e.g. '15 Jan 3019')")
        self.txt_date.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.txt_date.setFixedWidth(140)
        # Its own line: beside three time fields it would force a wide panel.
        time_layout.addWidget(self.txt_date)

        self._time_container.setVisible(False)
        main_layout.addWidget(self._time_container)

        # Initialize with default months
        self._populate_months()
        self._populate_days()

        # Apply initial styles
        self._apply_styles()

    def _apply_styles(self) -> None:
        """Applies theme-aware styles to all inputs."""
        input_style = StyleHelper.get_input_field_style()
        spinbox_style = StyleHelper.get_spinbox_style()

        # Date chip provides the unified outer border; internals go borderless.
        self._date_chip.setStyleSheet(StyleHelper.get_date_chip_style())
        self.spin_year.setStyleSheet(StyleHelper.get_chip_spinbox_style())
        self.combo_month.setStyleSheet(StyleHelper.get_chip_combo_style())
        self.combo_day.setStyleSheet(StyleHelper.get_chip_combo_style())

        # Time row keeps its own normal styles.
        self.spin_hour.setStyleSheet(spinbox_style)
        self.spin_minute.setStyleSheet(spinbox_style)
        self.spin_second.setStyleSheet(spinbox_style)
        self.txt_date.setStyleSheet(
            input_style + " font-family: 'Consolas', monospace; font-size: 11px;"
        )

        self.btn_calendar.setStyleSheet(StyleHelper.get_icon_button_style())
        self.btn_time_toggle.setStyleSheet(StyleHelper.get_icon_button_style())

    def _connect_signals(self) -> None:
        """Connects internal signals."""
        self.spin_year.valueChanged.connect(self._on_input_changed)
        self.combo_month.currentIndexChanged.connect(self._on_month_changed)
        self.combo_day.currentIndexChanged.connect(self._on_input_changed)
        self.spin_hour.valueChanged.connect(self._on_hour_changed)
        self.spin_minute.valueChanged.connect(self._on_minute_changed)
        self.spin_second.valueChanged.connect(self._on_second_changed)
        self.btn_calendar.clicked.connect(self._open_calendar_popup)
        self.btn_time_toggle.toggled.connect(self._on_time_toggle)
        self.txt_date.editingFinished.connect(self._on_text_edited)

        # Theme changes
        connect_theme(self, self._on_theme_changed)

    def _update_icons(self, theme: dict) -> None:
        """Updates both the calendar and time-toggle icons for the given theme.

        Args:
            theme: Current theme dictionary from ThemeManager.

        """
        color = theme.get("accent_secondary", theme.get("text_main", "#e0e0e0"))
        cal_path = os.path.join("default_assets", "icons", "ui_icons", "calendar.svg")
        clock_path = os.path.join("default_assets", "icons", "ui_icons", "clock.svg")
        self.btn_calendar.setIcon(load_icon(cal_path, color=color))
        if self._text_first and self.btn_calendar.icon().isNull():
            self.btn_calendar.setText("…")
        self.btn_calendar.setIconSize(QSize(16, 16))
        self.btn_time_toggle.setIcon(load_icon(clock_path, color=color))
        self.btn_time_toggle.setIconSize(QSize(14, 14))

    @Slot(bool)
    def _on_time_toggle(self, checked: bool) -> None:
        """Shows or hides the time input row.

        Args:
            checked: True to show the time controls, False to hide them.

        """
        self._time_container.setVisible(checked)
        self.updateGeometry()
        parent = self.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    def set_calendar_converter(self, converter: CalendarConverter | None) -> None:
        """Sets the calendar converter for date calculations.

        Args:
            converter: CalendarConverter instance.

        """
        text = self.txt_date.text()
        cursor = self.txt_date.cursorPosition()
        selection = self.txt_date.selectionStart()
        selected_length = len(self.txt_date.selectedText())
        foreign = self._expression is not None and (
            converter is None or self._expression.calendar_id != converter._config.id
        )
        self._converter = converter
        self._calendar_key = converter._config.to_json() if converter else None
        if self._converter and self._converter._config:
            self._parser = DateParser(self._converter._config)
        elif self._text_first:
            self._parser = None

        self._populate_months()
        self._populate_days()
        self._update_preview()
        try:
            self._sync_entry_availability()
        except ValueError:
            self.set_date_feedback(
                "The saved date's calendar is unavailable. Edit the date to replace it."
            )
        if self._draft_pending or foreign:
            self.txt_date.setText(text)
            if selection >= 0:
                self.txt_date.setSelection(selection, selected_length)
            else:
                self.txt_date.setCursorPosition(cursor)

    def _populate_months(self) -> None:
        """Populates month dropdown from calendar."""
        prev_updating = self._updating
        self._updating = True
        try:
            current_index = self.combo_month.currentIndex()
            self.combo_month.clear()

            if self._converter and self._converter._config:
                year = self.spin_year.value()
                months = self._converter._config.get_months_for_year(year)
                for month in months:
                    self.combo_month.addItem(month.name)
            else:
                # Fallback: 12 generic months
                for i in range(12):
                    self.combo_month.addItem(f"Month {i + 1}")

            # Restore selection
            if self._expression is not None and self._expression.month is None:
                self.combo_month.setCurrentIndex(-1)
            elif current_index >= 0 and current_index < self.combo_month.count():
                self.combo_month.setCurrentIndex(current_index)
            elif self.combo_month.count() > 0:
                self.combo_month.setCurrentIndex(0)
        finally:
            self._updating = prev_updating

    def _populate_days(self) -> None:
        """Populates day dropdown based on selected month."""
        prev_updating = self._updating
        self._updating = True
        try:
            current_day = self.combo_day.currentIndex()
            self.combo_month.blockSignals(True)
            self.combo_day.clear()

            days_in_month = 30  # Default
            if self._converter and self._converter._config:
                year = self.spin_year.value()
                month_index = self.combo_month.currentIndex()
                months = self._converter._config.get_months_for_year(year)
                if 0 <= month_index < len(months):
                    days_in_month = months[month_index].days

            for d in range(1, days_in_month + 1):
                self.combo_day.addItem(f"Day {d}")

            # Restore or clamp day selection
            if self._expression is not None and self._expression.day is None:
                self.combo_day.setCurrentIndex(-1)
            elif current_day >= 0 and current_day < days_in_month:
                self.combo_day.setCurrentIndex(current_day)
            elif days_in_month > 0:
                self.combo_day.setCurrentIndex(min(current_day, days_in_month - 1))

            self.combo_month.blockSignals(False)
        finally:
            self._updating = prev_updating

    @Slot(int)
    def _on_month_changed(self, index: int) -> None:
        """Handles month selection change."""
        self._populate_days()
        self._on_input_changed()

    @Slot()
    def _on_hour_changed(self) -> None:
        self._on_input_changed(filled_in=TemporalPrecision.HOUR)

    @Slot()
    def _on_minute_changed(self) -> None:
        self._on_input_changed(filled_in=TemporalPrecision.MINUTE)

    @Slot()
    def _on_second_changed(self) -> None:
        self._on_input_changed(filled_in=TemporalPrecision.SECOND)

    def _clock_precision(
        self, filled_in: TemporalPrecision | None
    ) -> TemporalPrecision | None:
        """Choose a time precision the user already gave or has just filled in.

        Args:
            filled_in: The time field being edited, if this is a time edit.

        Returns:
            The precision, or None when the date names no time of day.
        """
        order = [precision for precision, _ in _CLOCK_PRECISIONS]
        given: TemporalPrecision | None = None
        if self._expression is not None:
            if self._expression.precision in order:
                given = self._expression.precision
        elif self._loaded is not None:
            # A plain stored instant: only as fine as the time it actually holds.
            seconds = _split_day(self._loaded[0])[1]
            if seconds:
                given = next(
                    precision
                    for precision, unit in _CLOCK_PRECISIONS
                    if seconds % unit == 0
                )
        named = [item for item in (given, filled_in) if item is not None]
        return max(named, key=order.index) if named else None

    @Slot()
    def _on_input_changed(
        self, *_args: object, filled_in: TemporalPrecision | None = None
    ) -> None:
        """Handles any input change."""
        if self._updating:
            return

        if self._text_first and self._converter is not None:
            month_index = self.combo_month.currentIndex()
            day_index = self.combo_day.currentIndex()
            month = month_index + 1 if month_index >= 0 else None
            day = day_index + 1 if day_index >= 0 and month is not None else None
            # Hidden time fields still hold what the user gave.
            clock = None
            if day is not None:
                clock = self._clock_precision(filled_in)
            precision = clock or (
                TemporalPrecision.DAY
                if day is not None
                else TemporalPrecision.MONTH
                if month is not None
                else TemporalPrecision.YEAR
            )
            self._expression = TemporalExpression(
                calendar_id=self._converter._config.id,
                year=self.spin_year.value(),
                month=month,
                day=day,
                hour=self.spin_hour.value() if clock else None,
                minute=self.spin_minute.value()
                if clock and clock is not TemporalPrecision.HOUR
                else None,
                second=self.spin_second.value()
                if clock is TemporalPrecision.SECOND
                else None,
                precision=precision,
                qualifier=(
                    self._expression.qualifier
                    if self._expression
                    else TemporalQualifier.ASSERTED
                ),
                explicit_outer_start=self._expression.explicit_outer_start
                if self._expression
                else None,
                explicit_outer_end=self._expression.explicit_outer_end
                if self._expression
                else None,
            )

        self._update_preview()
        value = self.get_value()
        if self._text_first:
            self._draft_pending = False
            self._accepted_value = value
            self._show_accepted_date()
        self.value_changed.emit(value)
        if self._text_first:
            self.draft_changed.emit(False)

    @Slot(dict)
    def _on_theme_changed(self, theme: dict) -> None:
        """Handles theme changes to update icons and styles."""
        self._apply_styles()
        self._update_icons(theme)

    @Slot()
    def _on_text_edited(self) -> None:
        """Handles manual text input."""
        from src.gui.utils.help_context import help_suspends_input

        if help_suspends_input(self.txt_date):
            return
        if self._text_first:
            self.commit_draft()
            return
        if self._updating or not self._parser:
            return

        text = self.txt_date.text().strip()
        if not text:
            return

        try:
            parsed = self._parser.parse_date(text)
            timestamp = self._parser.calculate_timestamp(parsed)
            # This will trigger set_value which formats text back to canonical
            self.set_value(timestamp)
            self.value_changed.emit(timestamp)
        except ValueError:
            # Maybe show red border or tooltip?
            # For now just don't update value, keep user text dirty
            pass

    def _update_preview(self) -> None:
        """Updates the preview text field."""
        if not self._converter:
            if not self.txt_date.hasFocus():
                self.txt_date.setText("")
            return

        try:
            value = self.get_value()
            formatted = self._converter.format_date(value)
            # Only update text if not focused to avoid fighting user
            if not self.txt_date.hasFocus():
                self.txt_date.setText(formatted)
        except Exception as e:
            logger.warning(f"Date formatting failed: {e}")
            if not self.txt_date.hasFocus():
                self.txt_date.setText("")

    def get_value(self) -> float:
        """Gets the current date as a float value.

        Returns:
            float: Absolute day value.

        """
        if self._expression is not None and self._converter is not None:
            return self._expression.representative_time(self._converter)
        if self._loaded is not None and self._loaded[1] == self._field_key():
            return self._loaded[0]
        return self._value_from_fields()

    def _field_key(self) -> tuple[object, ...]:
        """Identify what the structured fields and their calendar currently say."""
        return (
            self.spin_year.value(),
            self.combo_month.currentIndex(),
            self.combo_day.currentIndex(),
            self.spin_hour.value(),
            self.spin_minute.value(),
            self.spin_second.value(),
            self._calendar_key,
        )

    def _value_from_fields(self) -> float:
        """Calculate the date the structured fields name."""
        year = self.spin_year.value()
        month = self.combo_month.currentIndex() + 1
        day = self.combo_day.currentIndex() + 1
        time_fraction = (
            self.spin_hour.value() * 3600
            + self.spin_minute.value() * 60
            + self.spin_second.value()
        ) / _SECONDS_PER_DAY

        if not self._converter:
            # Rough estimate: 365 days/year, 30 days/month
            days = float((year - 1) * 365 + (month - 1) * 30 + (day - 1))
            return days + time_fraction

        date = CalendarDate(
            year=year,
            month=month,
            day=day,
            time_fraction=time_fraction,
        )
        return self._converter.to_float(date)

    def set_value(self, days_float: float) -> None:
        """Sets the date from a float value.

        Args:
            days_float: Absolute day value.

        """
        if self._updating:
            return

        self._expression = None
        if self._text_first:
            self.qualifier_combo.blockSignals(True)
            self.qualifier_combo.setCurrentIndex(0)
            self.qualifier_combo.blockSignals(False)

        prev_updating = self._updating
        self._updating = True
        try:
            lore_day, seconds = _split_day(days_float)
            if self._converter:
                date = self._converter.from_float(float(lore_day))
                self.spin_year.setValue(date.year)

                # Ensure months are populated for this year
                self._populate_months()

                if 1 <= date.month <= self.combo_month.count():
                    self.combo_month.setCurrentIndex(date.month - 1)

                self._populate_days()

                if 1 <= date.day <= self.combo_day.count():
                    self.combo_day.setCurrentIndex(date.day - 1)

            else:
                # Fallback
                year = int(days_float / 365) + 1
                remaining = days_float % 365
                month = int(remaining / 30) + 1
                day = int(remaining % 30) + 1

                self.spin_year.setValue(year)
                if month <= self.combo_month.count():
                    self.combo_month.setCurrentIndex(month - 1)
                self._populate_days()
                if day <= self.combo_day.count():
                    self.combo_day.setCurrentIndex(day - 1)

            self.spin_hour.setValue(seconds // 3600)
            self.spin_minute.setValue(seconds // 60 % 60)
            self.spin_second.setValue(seconds % 60)
            # Auto-expand time row for non-midnight dates.
            if self.btn_time_toggle.isChecked() != bool(seconds):
                self.btn_time_toggle.setChecked(bool(seconds))
            self._loaded = (float(days_float), self._field_key())

            self._update_preview()
            if self._text_first and hasattr(self, "feedback"):
                self._accepted_value = self.get_value()
                self._show_accepted_date()
        finally:
            self._updating = prev_updating

    def get_expression(self) -> TemporalExpression | None:
        """Return the semantic assertion, or None for an unchanged legacy date."""
        return self._expression

    def set_expression(self, expression: TemporalExpression) -> None:
        """Load an assertion without completing unspecified components."""
        self._expression = expression
        self._loaded = None
        self._updating = True
        try:
            self.spin_year.setValue(expression.year or 0)
            self._populate_months()
            self.combo_month.setPlaceholderText("Month unknown")
            self.combo_month.setCurrentIndex(
                expression.month - 1 if expression.month is not None else -1
            )
            self._populate_days()
            self.combo_day.setPlaceholderText("Day unknown")
            self.combo_day.setCurrentIndex(
                expression.day - 1 if expression.day is not None else -1
            )
            self.spin_hour.setValue(expression.hour or 0)
            self.spin_minute.setValue(expression.minute or 0)
            self.spin_second.setValue(expression.second or 0)
            self.btn_time_toggle.setChecked(expression.hour is not None)
            if self._text_first:
                self.qualifier_combo.setCurrentIndex(
                    self.qualifier_combo.findData(expression.qualifier.value)
                )
            self._draft_pending = False
            self._accepted_value = self.get_value()
            if self._text_first:
                self._show_accepted_date()
            else:
                self.txt_date.setText(expression.display_text(self._converter))
        finally:
            self._updating = False

    @Slot()
    def _open_calendar_popup(self) -> None:
        """Opens the calendar picker popup."""
        if not self._converter:
            return

        popup = CalendarPopup(
            self,
            self._converter,
            self.spin_year.value(),
            self.combo_month.currentIndex() + 1,
            self.combo_day.currentIndex() + 1,
        )
        if popup.exec() == QDialog.DialogCode.Accepted:
            year, month, day = popup.get_selected_date()
            if self._text_first:
                self._updating = True
                try:
                    self.spin_year.setValue(year)
                    self._populate_months()
                    self.combo_month.setCurrentIndex(month - 1)
                    self._populate_days()
                    self.combo_day.setCurrentIndex(day - 1)
                finally:
                    self._updating = False
                self._on_input_changed()
                return
            self.spin_year.setValue(year)
            self.combo_month.setCurrentIndex(month - 1)
            self._populate_days()
            self.combo_day.setCurrentIndex(day - 1)

    def minimumSizeHint(self) -> QSize:
        """Returns the minimum size hint to prevent vertical collapse.

        Returns:
            QSize: Minimum size reserved for the complete date control.

        """
        if self._text_first:
            layout = self.layout()
            assert layout is not None
            return layout.minimumSize()
        return QSize(280, 72)

    def sizeHint(self) -> QSize:
        """Returns the preferred size hint.

        Returns:
            QSize: Dynamic preferred size based on time row visibility.

        """
        if self._text_first:
            layout = self.layout()
            assert layout is not None
            hint = layout.sizeHint()
            if layout.hasHeightForWidth():
                hint.setHeight(max(hint.height(), layout.heightForWidth(self.width())))
            return hint
        if not self._time_container.isHidden():
            layout = self.layout()
            assert layout is not None
            return QSize(350, max(72, layout.sizeHint().height()))
        return QSize(350, 34)


class CalendarPopup(QDialog):
    """A popup dialog for visual date selection.

    Shows a grid of days for the selected month.
    """

    def __init__(
        self,
        parent: Optional[QWidget],
        converter: CalendarConverter,
        year: int,
        month: int,
        day: int,
    ) -> None:
        """Initializes the calendar popup.

        Args:
            parent: Parent widget.
            converter: Calendar converter.
            year: Initial year.
            month: Initial month (1-indexed).
            day: Initial day (1-indexed).

        """
        super().__init__(parent)
        self.setWindowTitle("Select Date")
        self._converter = converter
        self._year = year
        self._month = month
        self._selected_day = day

        self._setup_ui()

    def _setup_ui(self) -> None:
        """Sets up the popup UI."""
        # Set dialog-level stylesheet for day buttons using StyleHelper
        dialog_style = (
            StyleHelper.get_dialog_base_style()
            + "\n"
            + StyleHelper.get_dialog_button_style(selected=False)
            + "\n"
            + StyleHelper.get_dialog_button_style(selected=True)
        )
        self.setStyleSheet(dialog_style)

        layout = QVBoxLayout(self)

        # Header: Year and Month selectors
        header = QHBoxLayout()

        self.spin_year = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-self-spin-year|date.precision|help-inspect-src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-self-spin-year",
        )
        self.spin_year.setRange(-999999, 999999)
        self.spin_year.setValue(self._year)
        self.spin_year.valueChanged.connect(self._refresh_grid)
        header.addWidget(self.spin_year)

        self.combo_month = declare_inspection(
            ScrollSafeComboBox(),
            "src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-self-combo-month|date.precision|help-inspect-src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-self-combo-month",
        )
        months = self._converter._config.get_months_for_year(self._year)
        for m in months:
            self.combo_month.addItem(m.name)
        self.combo_month.setCurrentIndex(self._month - 1)
        self.combo_month.currentIndexChanged.connect(self._refresh_grid)
        header.addWidget(self.combo_month)

        layout.addLayout(header)

        # Day grid
        self.grid_frame = QFrame()
        self.grid_layout = QGridLayout(self.grid_frame)
        self.grid_layout.setSpacing(2)
        layout.addWidget(self.grid_frame)

        self._refresh_grid()

        # Buttons
        btn_layout = QHBoxLayout()
        btn_ok = declare_inspection(
            QPushButton("OK"),
            "src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-btn-ok|date.precision|help-inspect-src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-btn-ok",
        )
        btn_ok.clicked.connect(self.accept)
        btn_cancel = declare_inspection(
            QPushButton("Cancel"),
            "src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-btn-cancel|date.precision|help-inspect-src-gui-widgets-compact-date-widget-calendarpopup-setup-ui-btn-cancel",
        )
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_ok)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    def _refresh_grid(self) -> None:
        """Refreshes the day grid."""
        # Clear existing
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()  # type: ignore

        year = self.spin_year.value()
        month_idx = self.combo_month.currentIndex()
        months = self._converter._config.get_months_for_year(year)

        if 0 <= month_idx < len(months):
            days = months[month_idx].days
        else:
            days = 30

        # Create day buttons in 7-column grid
        for d in range(1, days + 1):
            btn = declare_inspection(
                QPushButton(str(d)),
                "src-gui-widgets-compact-date-widget-calendarpopup-refresh-grid-btn|date.precision|help-inspect-src-gui-widgets-compact-date-widget-calendarpopup-refresh-grid-btn",
            )
            btn.setFixedSize(32, 32)
            btn.clicked.connect(lambda checked, day=d: self._select_day(day))

            # Use objectName for styling - dialog stylesheet handles the rest
            if d == self._selected_day:
                btn.setObjectName("day_btn_selected")
            else:
                btn.setObjectName(f"day_btn_{d}")

            row = (d - 1) // 7
            col = (d - 1) % 7
            self.grid_layout.addWidget(btn, row, col)

    def _select_day(self, day: int) -> None:
        """Selects a day and accepts."""
        self._selected_day = day
        self._year = self.spin_year.value()
        self._month = self.combo_month.currentIndex() + 1
        self.accept()

    def get_selected_date(self) -> tuple[int, int, int]:
        """Returns the selected date as (year, month, day)."""
        return self._year, self._month, self._selected_day
