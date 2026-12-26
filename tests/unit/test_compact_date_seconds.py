"""The shared date control shows, edits and keeps seconds."""

from dataclasses import replace

import pytest

from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.date_parser import DateParser
from src.core.temporal_expression import TemporalPrecision
from src.gui.widgets.compact_date_widget import CompactDateWidget, _split_day

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def converter() -> CalendarConverter:
    return CalendarConverter(CalendarConfig.create_default())


def _widget(qtbot, converter, **options) -> CompactDateWidget:
    widget = CompactDateWidget(**options)
    qtbot.addWidget(widget)
    widget.set_calendar_converter(converter)
    return widget


@pytest.mark.parametrize("text_first", [False, True])
@pytest.mark.parametrize("day", [444570, 0, -1, -400000])
def test_every_minute_and_spread_seconds_load_unchanged(
    qtbot, converter, text_first, day
):
    widget = _widget(qtbot, converter, text_first=text_first)
    seconds = sorted({*range(0, 86400, 60), *range(0, 86400, 887), 1, 86399})
    for second in seconds:
        value = day + second / 86400
        widget.set_value(value)
        shown = (
            widget.spin_hour.value() * 3600
            + widget.spin_minute.value() * 60
            + widget.spin_second.value()
        )
        assert shown == second
        assert widget.get_value() == value


@pytest.mark.parametrize("day", [444570, 0, -1, -400000, 10**8])
def test_every_second_of_a_day_is_split_exactly(day):
    wrong = [
        second
        for second in range(86400)
        if _split_day(day + second / 86400) != (day, second)
    ]
    assert wrong == []


def test_the_fields_rebuild_the_displayed_second(qtbot, converter):
    widget = _widget(qtbot, converter)
    for second in range(0, 86400, 613):
        widget.set_value(-3 + second / 86400)
        assert round((widget._value_from_fields() + 3) * 86400) == second


@pytest.mark.parametrize("value", [444570.4380000017, -12.3456789, 0.1 + 0.2])
def test_a_fraction_of_a_second_survives_an_unchanged_confirm(qtbot, converter, value):
    widget = _widget(qtbot, converter)
    widget.set_value(value)
    widget.set_calendar_converter(converter)
    assert widget.get_value() == value


def test_editing_a_field_and_back_keeps_the_loaded_value(qtbot, converter):
    widget = _widget(qtbot, converter)
    widget.set_value(10.1234567)
    second = widget.spin_second.value()
    widget.spin_second.setValue((second + 1) % 60)
    assert widget.get_value() != 10.1234567
    widget.spin_second.setValue(second)
    assert widget.get_value() == 10.1234567


def test_leaving_the_untouched_text_box_does_not_move_the_date(qtbot, converter):
    widget = _widget(qtbot, converter)
    widget.set_value(444570.4380266204)
    widget.txt_date.editingFinished.emit()
    assert widget.get_value() == 444570.4380266204


def test_typed_seconds_are_kept_and_editable(qtbot, converter):
    widget = _widget(qtbot, converter, text_first=True)
    parser = DateParser(converter._config)
    widget.set_expression(parser.parse_expression("12 March 1218 10:30:45"))
    assert widget.spin_second.value() == 45
    assert "10:30:45" in widget.txt_date.text()

    widget.spin_second.setValue(0)

    expression = widget.get_expression()
    assert expression.precision is TemporalPrecision.SECOND
    assert expression.second == 0


def test_a_loaded_time_with_seconds_stays_second_precise(qtbot, converter):
    widget = _widget(qtbot, converter, text_first=True)
    widget.set_value(5 + 45 / 86400)
    assert widget.accepted_date_text().endswith("00:00:45")

    widget.combo_day.setCurrentIndex(6)

    expression = widget.get_expression()
    assert expression.precision is TemporalPrecision.SECOND
    assert (expression.hour, expression.minute, expression.second) == (0, 0, 45)


def test_minutes_stay_minute_precise_without_seconds(qtbot, converter):
    widget = _widget(qtbot, converter, text_first=True)
    widget.set_value(5.5)
    widget.spin_minute.setValue(15)
    assert widget.get_expression().precision is TemporalPrecision.MINUTE
    assert widget.get_expression().second is None


def test_fallback_without_a_calendar_keeps_the_loaded_value(qtbot):
    widget = CompactDateWidget()
    qtbot.addWidget(widget)
    widget.set_value(1234.567891)
    assert widget.get_value() == 1234.567891


@pytest.mark.parametrize(
    "text",
    [
        "March 1218",
        "12 March 1218",
        "12 March 1218 10:30",
        "12 March 1218 10:30:45",
    ],
)
@pytest.mark.parametrize("show_time", [False, True])
def test_editing_another_field_never_adds_precision(qtbot, converter, text, show_time):
    widget = _widget(qtbot, converter, text_first=True)
    widget.set_expression(DateParser(converter._config).parse_expression(text))
    before = widget.get_expression().precision
    if show_time:
        widget.btn_time_toggle.setChecked(True)

    widget.spin_year.setValue(1219)

    assert widget.get_expression().precision is before


def test_an_hour_date_stays_an_hour_date(qtbot, converter):
    widget = _widget(qtbot, converter, text_first=True)
    expression = DateParser(converter._config).parse_expression("12 March 1218")
    widget.set_expression(
        replace(expression, hour=10, precision=TemporalPrecision.HOUR)
    )

    widget.combo_day.setCurrentIndex(13)

    edited = widget.get_expression()
    assert edited.precision is TemporalPrecision.HOUR
    assert (edited.hour, edited.minute, edited.second) == (10, None, None)


@pytest.mark.parametrize(
    ("spin", "precision"),
    [
        ("spin_hour", TemporalPrecision.HOUR),
        ("spin_minute", TemporalPrecision.MINUTE),
        ("spin_second", TemporalPrecision.SECOND),
    ],
)
def test_precision_rises_only_to_the_field_the_user_fills_in(
    qtbot, converter, spin, precision
):
    widget = _widget(qtbot, converter, text_first=True)
    widget.set_expression(
        DateParser(converter._config).parse_expression("12 March 1218")
    )
    widget.btn_time_toggle.setChecked(True)
    assert widget.get_expression().precision is TemporalPrecision.DAY

    getattr(widget, spin).setValue(7)

    assert widget.get_expression().precision is precision


@pytest.mark.parametrize(
    ("seconds", "precision"),
    [
        (0, TemporalPrecision.DAY),
        (36000, TemporalPrecision.HOUR),
        (37800, TemporalPrecision.MINUTE),
        (37845, TemporalPrecision.SECOND),
    ],
)
def test_a_loaded_instant_gains_no_precision_when_edited(
    qtbot, converter, seconds, precision
):
    widget = _widget(qtbot, converter, text_first=True)
    widget.set_value(444570 + seconds / 86400)
    widget.btn_time_toggle.setChecked(True)

    widget.spin_year.setValue(1219)

    assert widget.get_expression().precision is precision


@pytest.mark.parametrize(
    ("text", "precision"),
    [
        ("1218-03-12 10", TemporalPrecision.HOUR),
        ("1218-03-12 10:30", TemporalPrecision.MINUTE),
        ("1218-03-12 10:30:45", TemporalPrecision.SECOND),
    ],
)
def test_hiding_the_time_fields_keeps_the_authored_time(
    qtbot, converter, text, precision
):
    widget = _widget(qtbot, converter, text_first=True)
    if precision is TemporalPrecision.HOUR:
        expression = DateParser(converter._config).parse_expression("1218-03-12")
        widget.set_expression(replace(expression, hour=10, precision=precision))
    else:
        widget.set_expression(DateParser(converter._config).parse_expression(text))
    before = widget.get_expression()
    widget.btn_time_toggle.setChecked(False)

    widget.combo_day.setCurrentIndex(13)

    assert widget.get_expression() == replace(before, day=14, original_text=None)
