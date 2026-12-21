"""Unit tests for EmptyStateWidget."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from src.gui.widgets.empty_state_widget import EmptyStateWidget


@pytest.fixture
def empty_state(qtbot):
    """Create EmptyStateWidget for testing."""
    widget = EmptyStateWidget(
        title="Test Title",
        description="Test description text.",
    )
    qtbot.addWidget(widget)
    return widget


def test_init_hidden_by_default(qtbot):
    """Test widget is hidden by default."""
    widget = EmptyStateWidget()
    qtbot.addWidget(widget)
    assert widget.isHidden()


def test_init_with_title_and_description(empty_state):
    """Test widget shows title and description."""
    assert empty_state._title_label.text() == "Test Title"
    assert empty_state._description_label.text() == "Test description text."
    assert not empty_state._description_label.isHidden()


def test_init_no_description(qtbot):
    """Test widget hides description label when empty."""
    widget = EmptyStateWidget(title="Title Only")
    qtbot.addWidget(widget)
    assert widget._description_label.isHidden()


def test_set_message(empty_state):
    """Test updating the title message."""
    empty_state.set_message("New Title")
    assert empty_state._title_label.text() == "New Title"


def test_set_description(empty_state):
    """Test updating the description."""
    empty_state.set_description("New description")
    assert empty_state._description_label.text() == "New description"
    assert not empty_state._description_label.isHidden()


def test_set_description_empty_hides_label(empty_state):
    """Test clearing the description hides the label."""
    empty_state.set_description("")
    assert empty_state._description_label.isHidden()


def test_add_action_primary(empty_state, qtbot):
    """Test adding a primary action button."""
    callback_called = []
    button = empty_state.add_action(
        "Primary Action", lambda: callback_called.append(True), primary=True
    )
    assert button.text() == "Primary Action"

    button.click()
    assert len(callback_called) == 1


def test_add_action_secondary(empty_state, qtbot):
    """Test adding a secondary action button."""
    callback_called = []
    button = empty_state.add_action(
        "Secondary Action", lambda: callback_called.append(True), primary=False
    )
    assert button.text() == "Secondary Action"

    button.click()
    assert len(callback_called) == 1


def test_add_multiple_actions(empty_state):
    """Test adding multiple action buttons."""
    btn1 = empty_state.add_action("Action 1", lambda: None, primary=True)
    btn2 = empty_state.add_action("Action 2", lambda: None, primary=False)
    btn3 = empty_state.add_action("Action 3", lambda: None)

    assert empty_state._button_layout.count() == 3
    assert btn1.text() == "Action 1"
    assert btn2.text() == "Action 2"
    assert btn3.text() == "Action 3"


def test_show_hide(empty_state):
    """Test show/hide visibility toggling."""
    assert empty_state.isHidden()
    empty_state.show()
    assert not empty_state.isHidden()
    empty_state.hide()
    assert empty_state.isHidden()


def assert_centered(state):
    title, description = state._title_label, state._description_label
    for label in (title, description):
        assert label.height() >= label.heightForWidth(label.width())
    flow = state._button_layout
    buttons = [flow.itemAt(i).widget() for i in range(flow.count())]
    rows = {}
    for button in buttons:
        rect = button.geometry()
        assert state.rect().contains(rect)
        rows[rect.top()] = rows.get(rect.top(), rect).united(rect)
    group = title.geometry().united(description.geometry())
    for rect in [title.geometry(), description.geometry(), *rows.values()]:
        assert abs(rect.center().x() - state.rect().center().x()) <= 1, (
            rect,
            state.size(),
        )
        group = group.united(rect)
    assert abs(group.center().y() - state.rect().center().y()) <= 2, (
        group,
        state.size(),
    )
    assert 0 < min(rows) - description.geometry().bottom() <= 10
    return len(rows)


def test_timeline_dock_fits_empty_content(qtbot, qapp, theme_presentation):
    from src.core.events import Event
    from src.gui.widgets.timeline import TimelineWidget

    dock = TimelineWidget()
    qtbot.addWidget(dock)
    dock.show()
    for width in (600, 320, 960):
        dock.resize(width, dock.sizeHint().height())
        qapp.processEvents()
        state = dock.view._empty_state
        qtbot.waitUntil(
            lambda: state.height() >= state.heightForWidth(state.width())
            and dock.width() == width
        )
        assert dock.view.viewport().rect().contains(state.geometry())
        assert dock.rect().contains(dock.view.geometry())
        assert_centered(state)
    empty_minimum = dock.minimumHeight()
    dock.view.set_events([Event("Arrival", 1)])
    qtbot.waitUntil(lambda: dock.minimumHeight() < empty_minimum)
    assert state.isHidden()
    dock.view.set_events([])
    dock.resize(960, dock.sizeHint().height())
    qtbot.waitUntil(lambda: state.height() >= state.heightForWidth(state.width()))
    assert_centered(state)
    assert state.isVisible()


def test_empty_group_reflows(empty_state, qapp):
    for text in ("Create Entity", "Create Event", "Open Map"):
        empty_state.add_action(text, lambda: None)
    empty_state.show()
    for width in (740, 240, 740):
        empty_state.resize(width, 420)
        qapp.processEvents()
        assert (assert_centered(empty_state) == 1) == (width == 740)


def test_timeline_reserves_ruler(qtbot, qapp, theme_delivery):
    from src.gui.widgets.timeline.timeline_view import TimelineView

    view = TimelineView()
    qtbot.addWidget(view)
    view.show()
    for width, height in ((800, 450), (320, 260), (920, 500)):
        view.resize(width, height)
        qapp.processEvents()
        state = view._empty_state
        assert state.geometry().top() >= view.RULER_HEIGHT
        assert state.geometry().bottom() == view.viewport().rect().bottom()
        assert_centered(state)

    # Compare a strip across the grid away from text and buttons.
    strip = state.geometry()
    strip.setHeight(16)
    visible = view.viewport().grab(strip).toImage()
    state.hide()
    assert visible == view.viewport().grab(strip).toImage()
    state.show()
    button = state._button_layout.itemAt(0).widget()
    with qtbot.waitSignal(view.create_event_requested):
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    point = state.mapTo(view, QPoint(30, 30))
    zoom = view._current_zoom
    QTest.wheelEvent(view.windowHandle(), point, QPoint(0, 120))
    assert view._current_zoom > zoom
    qtbot.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(80, 10))
    assert view._dragging_playhead
    qtbot.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(80, 10))


@pytest.mark.parametrize(
    "host", ["explorer", "events", "entities", "event", "entity", "map", "longform"]
)
def test_empty_host_geometry(host, qtbot, qapp, theme_presentation):
    from src.gui.widgets.entity_editor import EntityEditorWidget
    from src.gui.widgets.entity_list import EntityListWidget
    from src.gui.widgets.event_editor import EventEditorWidget
    from src.gui.widgets.event_list import EventListWidget
    from src.gui.widgets.longform.editor import LongformEditorWidget
    from src.gui.widgets.map_widget import MapWidget
    from src.gui.widgets.unified_list import UnifiedListWidget

    widget_type, loader = {
        "explorer": (UnifiedListWidget, "set_data"),
        "events": (EventListWidget, "set_events"),
        "entities": (EntityListWidget, "set_entities"),
        "event": (EventEditorWidget, None),
        "entity": (EntityEditorWidget, None),
        "map": (MapWidget, "set_maps"),
        "longform": (LongformEditorWidget, "load_sequence"),
    }[host]
    widget = widget_type()
    qtbot.addWidget(widget)
    if loader:
        getattr(widget, loader)(*([[], []] if host == "explorer" else [[]]))
    widget.show()
    for width in (960, 320, 960):
        widget.resize(width, 600)
        qapp.processEvents()
        state = widget.findChild(EmptyStateWidget)
        assert state.isVisible()
        assert widget.width() == width
        if host in ("events", "entities"):
            assert widget.btn_delete.geometry().bottom() < state.y()
            assert not widget.btn_delete.isEnabled()
            assert widget.btn_refresh.isVisible()
            assert widget.btn_delete.isVisible()
            assert widget.rect().contains(widget.btn_delete.geometry())
        assert state.height() > widget.height() / 2
        assert_centered(state)


@pytest.mark.parametrize(
    "alignment",
    [
        Qt.AlignmentFlag.AlignLeft,
        Qt.AlignmentFlag.AlignRight,
        Qt.AlignmentFlag.AlignHCenter,
    ],
)
def test_action_alignment_and_keyboard_order(empty_state, qtbot, qapp, alignment):
    buttons = [
        empty_state.add_action(text, lambda: None)
        for text in ("First", "Second", "Third")
    ]
    flow = empty_state._button_layout
    flow.setAlignment(alignment)
    empty_state.resize(720, 340)
    empty_state.show()
    empty_state.activateWindow()
    buttons[0].setFocus()
    qapp.processEvents()
    area = flow.contentsRect()
    row = buttons[0].geometry().united(buttons[-1].geometry())
    if alignment == Qt.AlignmentFlag.AlignRight:
        assert row.right() == area.right()
    elif alignment == Qt.AlignmentFlag.AlignLeft:
        assert row.left() == area.left()
    else:
        assert abs(row.center().x() - area.center().x()) <= 1
    buttons[1].setEnabled(False)
    empty_state.resize(200, 340)
    qapp.processEvents()
    qtbot.keyClick(buttons[0], Qt.Key.Key_Tab)
    assert buttons[2].hasFocus()
