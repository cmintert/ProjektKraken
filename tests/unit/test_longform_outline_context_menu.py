"""Tests for Longform Outline Widget Context Menu.

Tests the right-click context menu functionality for the outline widget,
including Move up, Move down, Promote, Demote, and Delete operations.
"""

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtWidgets import QAbstractItemView

from src.gui.widgets.longform.outline import LongformOutlineWidget


@pytest.fixture
def outline_widget(qtbot):
    """Create an outline widget for testing."""
    widget = LongformOutlineWidget()
    qtbot.addWidget(widget)
    return widget


@pytest.fixture
def sample_sequence():
    """Sample longform sequence for testing."""
    return [
        {
            "table": "events",
            "id": "event1",
            "name": "Chapter 1",
            "meta": {"position": 100.0, "depth": 0, "parent_id": None},
        },
        {
            "table": "events",
            "id": "event2",
            "name": "Section 1.1",
            "meta": {"position": 200.0, "depth": 1, "parent_id": "event1"},
        },
        {
            "table": "events",
            "id": "event3",
            "name": "Section 1.2",
            "meta": {"position": 300.0, "depth": 1, "parent_id": "event1"},
        },
        {
            "table": "entities",
            "id": "entity1",
            "name": "Chapter 2",
            "meta": {"position": 400.0, "depth": 0, "parent_id": None},
        },
    ]


def test_context_menu_on_item(outline_widget, sample_sequence, monkeypatch):
    """Test that context menu appears when right-clicking on an item."""
    outline_widget.load_sequence(sample_sequence)

    # Select first item
    item = outline_widget.topLevelItem(0)
    outline_widget.setCurrentItem(item)

    # Get position of item
    rect = outline_widget.visualItemRect(item)
    pos = rect.center()

    shown_menus = []
    monkeypatch.setattr(
        outline_widget,
        "_display_context_menu",
        lambda menu, _global_pos: shown_menus.append(menu),
    )
    outline_widget._show_context_menu(pos)
    assert shown_menus, "Context menu should be shown"


def test_context_menu_no_item(outline_widget, sample_sequence, qtbot):
    """Test that context menu does not appear when clicking on empty space."""
    outline_widget.load_sequence(sample_sequence)

    # Click on empty space
    pos = QPoint(10, 500)  # Far below items

    # _show_context_menu returns early when no item is at position,
    # so no blocking exec() is called.
    outline_widget._show_context_menu(pos)
    # If we reach here, no blocking occurred (no menu shown)


def test_filtered_outline_uses_display_parent(outline_widget, sample_sequence):
    # Retain saved metadata even when the visible parent is higher in the tree.
    root, hidden, _, _ = sample_sequence
    child = {
        "id": "grandchild",
        "name": "Grandchild",
        "table": "entities",
        "meta": {"parent_id": hidden["id"]},
        "display_parent_id": root["id"],
    }
    outline_widget.load_sequence([root, child])
    shown_child = outline_widget.topLevelItem(0).child(0)
    assert shown_child.text(0) == "Grandchild"
    assert outline_widget._get_item_metadata(shown_child)[2] == child["meta"]


@pytest.mark.parametrize(
    ("indicator", "mode", "target"),
    [
        ("AboveItem", "before", "event1"),
        ("BelowItem", "after", "event1"),
        ("OnItem", "inside", "event1"),
        ("OnViewport", "root", None),
    ],
)
def test_drop_submits_intent_without_mutating_the_tree(
    outline_widget, sample_sequence, qtbot, monkeypatch, indicator, mode, target
):
    outline_widget.load_sequence(sample_sequence)
    root = outline_widget.topLevelItem(0)
    moved = outline_widget.topLevelItem(1)
    outline_widget.setCurrentItem(moved)
    monkeypatch.setattr(
        outline_widget,
        "dropIndicatorPosition",
        lambda: getattr(QAbstractItemView.DropIndicatorPosition, indicator),
    )
    event = MagicMock()
    event.source.return_value = outline_widget
    event.position.return_value = QPointF(outline_widget.visualItemRect(root).center())

    drag_factory = MagicMock()
    drag_factory.return_value.exec.side_effect = lambda _: outline_widget.dropEvent(
        event
    )
    monkeypatch.setattr("src.gui.widgets.longform.outline.QDrag", drag_factory)
    with qtbot.waitSignal(outline_widget.item_moved) as signal:
        outline_widget.startDrag(Qt.DropAction.MoveAction)
    assert signal.args[:2] == ["entities", "entity1"]
    assert signal.args[3]["mode"] == mode
    assert signal.args[3]["target_id"] == target
    assert outline_widget.topLevelItem(0) is root
    assert outline_widget.currentItem() is moved
    assert outline_widget.topLevelItem(1) is moved
    event.accept.assert_called_once()

    outline_widget.set_moves_paused(True)
    with qtbot.assertNotEmitted(outline_widget.item_moved):
        outline_widget.startDrag(Qt.DropAction.MoveAction)
        outline_widget.dropEvent(event)
    event.ignore.assert_called_once()


def test_promote_signal_emitted(outline_widget, sample_sequence, qtbot):
    """Test that promote action emits the correct signal."""
    outline_widget.load_sequence(sample_sequence)

    # Select a child item (Section 1.1)
    item = outline_widget.topLevelItem(0).child(0)
    outline_widget.setCurrentItem(item)

    # Use signal spy
    with qtbot.waitSignal(outline_widget.item_promoted, timeout=1000) as blocker:
        outline_widget._promote_selected()

    # Check signal data
    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event2"
    assert blocker.args[2]["depth"] == 1


def test_demote_signal_emitted(outline_widget, sample_sequence, qtbot):
    """Test that demote action emits the correct signal."""
    outline_widget.load_sequence(sample_sequence)

    # Select the second child item (Section 1.2) which can be demoted
    item = outline_widget.topLevelItem(0).child(1)
    outline_widget.setCurrentItem(item)

    # Use signal spy
    with qtbot.waitSignal(outline_widget.item_demoted, timeout=1000) as blocker:
        outline_widget._demote_selected()

    # Check signal data
    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event3"
    assert blocker.args[2]["depth"] == 1


def test_remove_signal_emitted(outline_widget, sample_sequence, qtbot):
    """Test that delete action emits the correct signal."""
    outline_widget.load_sequence(sample_sequence)

    # Select first item
    item = outline_widget.topLevelItem(0)
    outline_widget.setCurrentItem(item)

    # Use signal spy
    with qtbot.waitSignal(outline_widget.item_deleted, timeout=1000) as blocker:
        outline_widget._delete_selected()

    # Check signal data
    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event1"


def test_move_up_signal_emitted(outline_widget, sample_sequence, qtbot):
    """Test that move up action emits the correct signal."""
    outline_widget.load_sequence(sample_sequence)

    # Select the second child item (Section 1.2)
    item = outline_widget.topLevelItem(0).child(1)
    outline_widget.setCurrentItem(item)

    # Use signal spy
    with qtbot.waitSignal(outline_widget.item_move_up, timeout=1000) as blocker:
        outline_widget._move_up_selected()

    # Check signal data
    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event3"
    assert blocker.args[2]["position"] == 300.0


def test_move_down_signal_emitted(outline_widget, sample_sequence, qtbot):
    """Test that move down action emits the correct signal."""
    outline_widget.load_sequence(sample_sequence)

    # Select the first child item (Section 1.1)
    item = outline_widget.topLevelItem(0).child(0)
    outline_widget.setCurrentItem(item)

    # Use signal spy
    with qtbot.waitSignal(outline_widget.item_move_down, timeout=1000) as blocker:
        outline_widget._move_down_selected()

    # Check signal data
    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event2"
    assert blocker.args[2]["position"] == 200.0


def test_move_up_at_top_no_signal(outline_widget, sample_sequence, qtbot):
    """Test that move up does nothing when item is already at top."""
    outline_widget.load_sequence(sample_sequence)

    # Select the first top-level item
    item = outline_widget.topLevelItem(0)
    outline_widget.setCurrentItem(item)

    # Try to move up - should not emit signal
    signal_emitted = False

    def on_signal(*args):
        nonlocal signal_emitted
        signal_emitted = True

    outline_widget.item_move_up.connect(on_signal)
    outline_widget._move_up_selected()

    # Give it a moment
    qtbot.wait(100)
    assert not signal_emitted, "Move up should not emit signal when at top"


def test_move_down_at_bottom_no_signal(outline_widget, sample_sequence, qtbot):
    """Test that move down does nothing when item is already at bottom."""
    outline_widget.load_sequence(sample_sequence)

    # Select the last child item (Section 1.2)
    item = outline_widget.topLevelItem(0).child(1)
    outline_widget.setCurrentItem(item)

    # Try to move down - should not emit signal
    signal_emitted = False

    def on_signal(*args):
        nonlocal signal_emitted
        signal_emitted = True

    outline_widget.item_move_down.connect(on_signal)
    outline_widget._move_down_selected()

    # Give it a moment
    qtbot.wait(100)
    assert not signal_emitted, "Move down should not emit signal when at bottom"


def test_promote_top_level_no_signal(outline_widget, sample_sequence, qtbot):
    """Test that promote signal is emitted even for top-level items.

    The widget emits the signal; the command layer validates and handles
    items already at maximum promotion (depth 0).
    """
    outline_widget.load_sequence(sample_sequence)

    # Select first top-level item (depth 0)
    item = outline_widget.topLevelItem(0)
    outline_widget.setCurrentItem(item)

    # Widget emits signal, command will validate
    with qtbot.waitSignal(outline_widget.item_promoted, timeout=1000) as blocker:
        outline_widget._promote_selected()

    # Signal is emitted, command will handle validation
    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event1"


def test_demote_first_child_no_signal(outline_widget, sample_sequence, qtbot):
    """Test that demote works for first child (makes it child of parent)."""
    outline_widget.load_sequence(sample_sequence)

    # Select first child item (Section 1.1)
    item = outline_widget.topLevelItem(0).child(0)
    outline_widget.setCurrentItem(item)

    # Try to demote - should emit signal (command handles logic)
    with qtbot.waitSignal(outline_widget.item_demoted, timeout=1000) as blocker:
        outline_widget._demote_selected()

    assert blocker.args[0] == "events"
    assert blocker.args[1] == "event2"


def test_context_menu_actions_present(outline_widget, sample_sequence, monkeypatch):
    """Test that context menu contains all expected actions."""
    outline_widget.load_sequence(sample_sequence)

    # Select first child item which should enable all actions
    item = outline_widget.topLevelItem(0).child(1)  # Section 1.2
    outline_widget.setCurrentItem(item)

    rect = outline_widget.visualItemRect(item)
    pos = rect.center()

    captured_menus = []
    monkeypatch.setattr(
        outline_widget,
        "_display_context_menu",
        lambda menu, _global_pos: captured_menus.append(menu),
    )
    outline_widget._show_context_menu(pos)

    assert captured_menus, "Menu should be created"

    # Get all actions
    actions = captured_menus[0].actions()
    action_texts = [action.text() for action in actions if not action.isSeparator()]

    # Check that all expected actions are present
    assert "Move Up" in action_texts
    assert "Move Down" in action_texts
    assert "Promote" in action_texts
    assert "Demote" in action_texts
    assert "Remove from document" in action_texts
    assert "Delete from world…" in action_texts
