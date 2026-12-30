"""Tests for the responsive overflow action row."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QPushButton,
)

from scripts.action_label_audit import button_failures
from src.core.theme_manager import ThemeManager
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.attribute_editor import AttributeEditorWidget
from src.gui.widgets.overflow_toolbar import OverflowToolBar
from src.gui.widgets.standard_buttons import StandardButton


class _LayoutRequests(QObject):
    count = 0

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.LayoutRequest:
            self.count += 1
        return False


@pytest.mark.ci_fast
def test_narrow_visible_menu_keyboard_invokes_original_action(qtbot):
    """Contract 7: a visible overflow menu reaches the original action."""
    toolbar = OverflowToolBar()
    primary = QPushButton("Create")
    secondary = QPushButton("Refine connection")
    toolbar.add_button(primary, pinned=True)
    toolbar.add_button(secondary)
    qtbot.addWidget(toolbar)
    toolbar.resize(180, 32)
    toolbar.show()
    qtbot.waitUntil(toolbar.overflow_button.isVisible)
    assert secondary in toolbar.overflowed_buttons()
    assert toolbar.overflow_button.accessibleName() == "More actions"
    calls = []
    secondary.clicked.connect(lambda: calls.append("refine"))

    def choose_action():
        menu = toolbar.overflow_menu
        menu.setActiveAction(menu.actions()[1])
        qtbot.keyClick(menu, Qt.Key.Key_Return)

    menu = toolbar.overflow_menu
    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, menu, choose_action))
    qtbot.mouseClick(toolbar.overflow_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: bool(calls))
    assert calls == ["refine"]
    assert primary.isVisible()


@pytest.mark.ci_fast
def test_idle_narrow_toolbar_stops_requesting_layout(qtbot) -> None:
    """A visible overflow menu must not keep re-laying out the row (KRT-316)."""
    toolbar = OverflowToolBar()
    toolbar.add_button(StandardButton("Create"), pinned=True)
    toolbar.add_button(StandardButton("Refine connection"))
    qtbot.addWidget(toolbar)
    toolbar.resize(180, 64)
    toolbar.show()
    qtbot.waitUntil(toolbar.overflow_button.isVisible)
    qtbot.wait(200)
    requests = _LayoutRequests()
    QApplication.instance().installEventFilter(requests)
    try:
        qtbot.wait(200)
    finally:
        QApplication.instance().removeEventFilter(requests)

    assert requests.count == 0


def test_narrow_toolbar_overflows_low_priority_without_clipping(qtbot) -> None:
    toolbar = OverflowToolBar()
    primary = QPushButton("Primary Action")
    secondary = QPushButton("Secondary Action")
    option = QCheckBox("Optional checks")
    toolbar.add_button(primary, priority=100, pinned=True)
    toolbar.add_button(secondary, priority=50)
    toolbar.add_button(option, priority=10)
    toolbar.resize(210, toolbar.sizeHint().height())
    qtbot.addWidget(toolbar)
    toolbar.show()
    toolbar.resize(210, toolbar.sizeHint().height())
    qtbot.wait(1)

    assert not primary.isHidden()
    assert primary.width() >= primary.sizeHint().width()
    assert option in toolbar.overflowed_buttons()
    assert not toolbar.overflow_button.isHidden()
    assert primary.text() == "Primary Action"


def test_attribute_toolbar_keeps_add_action_visible_without_clipping(qtbot) -> None:
    template = Path("src/resources/main.qss").read_text(encoding="utf-8")
    editor = AttributeEditorWidget()
    toolbar = editor.action_toolbar
    editor.setStyleSheet(ThemeManager().format_stylesheet(template))
    qtbot.addWidget(editor)
    editor.resize(150, 300)
    editor.show()
    qtbot.waitUntil(
        lambda: not button_failures(editor.btn_add, editor)
        and (
            not editor.btn_remove.isVisibleTo(editor)
            or not button_failures(editor.btn_remove, editor)
        )
    )

    assert not editor.btn_add.isHidden()
    assert editor.btn_add.text() == "Add Attribute"
    assert editor.btn_add.label_geometry().fits
    if editor.btn_remove.isVisibleTo(editor):
        assert not button_failures(editor.btn_remove, editor)
    else:
        assert editor.btn_remove in toolbar.overflowed_buttons()


def test_wide_toolbar_keeps_actions_packed_left(qtbot) -> None:
    toolbar = OverflowToolBar()
    buttons = [QPushButton(label) for label in ("One", "Two", "Three")]
    for button in buttons:
        toolbar.add_button(button)
    toolbar.resize(800, toolbar.sizeHint().height())
    qtbot.addWidget(toolbar)
    toolbar.show()
    qtbot.wait(1)

    assert buttons[0].geometry().left() == 0
    for previous, current in zip(buttons, buttons[1:]):
        gap = current.geometry().left() - previous.geometry().right() - 1
        assert gap == toolbar._layout.spacing()


def test_wide_toolbar_keeps_checkbox_at_right(qtbot) -> None:
    toolbar = OverflowToolBar()
    action = QPushButton("Action")
    option = QCheckBox("Optional checks")
    toolbar.add_button(action, priority=100)
    toolbar.add_button(option, priority=10)
    toolbar.resize(800, toolbar.sizeHint().height())
    qtbot.addWidget(toolbar)
    toolbar.show()
    qtbot.wait(1)

    assert action.geometry().left() == 0
    assert option.geometry().right() == toolbar.contentsRect().right()


def test_overflow_menu_action_uses_original_button_signal(qtbot) -> None:
    toolbar = OverflowToolBar()
    primary = QPushButton("Primary")
    secondary = QPushButton("Secondary")
    toolbar.add_button(primary, priority=100, pinned=True)
    toolbar.add_button(secondary, priority=10)
    toolbar.resize(120, toolbar.sizeHint().height())
    qtbot.addWidget(toolbar)
    toolbar.show()
    toolbar.resize(120, toolbar.sizeHint().height())
    qtbot.wait(1)
    clicked: list[bool] = []
    secondary.clicked.connect(lambda checked=False: clicked.append(checked))

    action = next(
        action
        for action in toolbar.overflow_menu.actions()
        if action.text() == "Secondary"
    )
    action.trigger()

    assert clicked == [False]


def test_checkbox_state_is_shared_with_overflow_action(qtbot) -> None:
    toolbar = OverflowToolBar()
    primary = QPushButton("Primary")
    option = QCheckBox("Editorial checks")
    toolbar.add_button(primary, priority=100, pinned=True)
    toolbar.add_button(option, priority=0)
    toolbar.resize(115, toolbar.sizeHint().height())
    qtbot.addWidget(toolbar)
    toolbar.show()
    toolbar.resize(115, toolbar.sizeHint().height())
    qtbot.wait(1)

    action = next(
        action
        for action in toolbar.overflow_menu.actions()
        if action.text() == "Editorial checks"
    )
    action.trigger()

    assert option.isChecked()
    assert action.isChecked()


def test_unavailable_context_action_is_absent_from_toolbar_and_menu(qtbot) -> None:
    toolbar = OverflowToolBar()
    primary = QPushButton("Primary")
    contextual = QPushButton("Context only")
    toolbar.add_button(primary, priority=100, pinned=True)
    toolbar.add_button(contextual, priority=50, available=False)
    qtbot.addWidget(toolbar)
    toolbar.show()
    toolbar.resize(500, toolbar.sizeHint().height())

    assert contextual.isHidden()
    assert contextual not in toolbar.overflowed_buttons()
    assert not toolbar.overflow_menu.actions()[1].isVisible()

    toolbar.set_button_available(contextual, True)

    assert not contextual.isHidden()


def test_overflow_button_is_spacious_and_theme_aware(qtbot, monkeypatch) -> None:
    toolbar = OverflowToolBar()
    qtbot.addWidget(toolbar)
    theme = ThemeManager().get_theme()

    assert toolbar.overflow_button.text() == "More actions"
    from src.gui.utils.action_label_metrics import intrinsic_action_size

    assert intrinsic_action_size(toolbar.overflow_button).width() >= (
        toolbar.overflow_button.fontMetrics().horizontalAdvance("More actions")
    )
    assert theme["surface"] in toolbar.overflow_button.styleSheet()
    assert theme["text_main"] in toolbar.overflow_button.styleSheet()
    assert "::menu-indicator" in toolbar.overflow_button.styleSheet()

    monkeypatch.setattr(
        StyleHelper,
        "get_overflow_button_style",
        staticmethod(lambda: "QToolButton { color: magenta; }"),
    )
    toolbar._apply_theme({})

    assert "QToolButton { color: magenta; }" in toolbar.overflow_button.styleSheet()
    assert toolbar.overflow_button.property("phosphorCaret") is True
