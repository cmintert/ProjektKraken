"""Focused writing presentation preserves live editor and workspace behavior."""

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QMouseEvent, QTextCursor
from PySide6.QtWidgets import QAbstractSlider, QApplication, QMainWindow, QWidget

from src.core.entities import Entity
from src.core.events import Event
from src.core.settings_registry import DUOSPACE_FONT_CHOICE
from src.gui.widgets.entity_editor import EntityEditorWidget
from src.gui.widgets.event_editor import EventEditorWidget
from src.gui.widgets.focus_writing import FocusWritingController
from src.gui.workspace.workspace_shell import WorkspaceShell
from src.services.language_tool_service import LTMatch


@pytest.fixture(params=["event", "entity"])
def focus_setup(qtbot, request, tmp_path, monkeypatch):
    window = QMainWindow()
    window.worker = MagicMock()
    window.statusBar()
    workspace = WorkspaceShell(window)
    window.workspace = workspace
    window.setCentralWidget(workspace)
    window.event_editor = EventEditorWidget(window)
    window.entity_editor = EntityEditorWidget(window)
    workspace.register_panel("project", "Project", QWidget(), "left")
    workspace.register_panel("event", "Event", window.event_editor, "center")
    workspace.register_panel("entity", "Entity", window.entity_editor, "center")
    window.event_editor.load_event(
        Event(id="event", name="Arrival", lore_date=0.0, description="First paragraph")
    )
    window.entity_editor.load_entity(
        Entity(id="entity", name="Ada", type="Character", description="First paragraph")
    )
    workspace.show_panel(request.param)
    settings_path = str(tmp_path / "focus.ini")
    monkeypatch.setattr(
        "src.gui.widgets.focus_writing.QSettings",
        lambda *_: QSettings(settings_path, QSettings.Format.IniFormat),
    )
    controller = FocusWritingController(window, window.menuBar().addMenu("View"))
    qtbot.addWidget(window)
    window.resize(1050, 750)
    window.show()
    editor = window.event_editor if request.param == "event" else window.entity_editor
    yield window, editor, controller
    controller.exit()


def test_focus_mode_preserves_live_document_and_state(focus_setup, qtbot):
    window, editor, controller = focus_setup
    view = editor.desc_edit
    document = view.editor.document()
    original_sizes = editor.description_field.sizes()
    cursor = view.editor.textCursor()
    cursor.setPosition(5)
    view.editor.setTextCursor(cursor)
    editor.inspector.main_tabs.setCurrentIndex(2)
    controller.enter(editor)
    assert controller.active is editor
    assert view.editor.document() is document
    assert view.isAncestorOf(view.editor)
    assert not editor.has_unsaved_changes()
    assert not editor.header_widget.isVisible()
    assert not window.menuBar().isVisible()
    assert not window.statusBar().isVisible()
    assert editor._focus_surface.geometry() == window.workspace.rect()
    qtbot.keyClicks(view.editor, " new")
    assert editor.has_unsaved_changes()
    assert " new" in view.editor.toPlainText()
    controller.exit()
    assert editor.description_field.indexOf(view) == 0
    assert window.menuBar().isVisible()
    assert window.statusBar().isVisible()
    assert view.editor.document() is document
    assert editor.inspector.main_tabs.currentIndex() == 2
    assert view.editor.textCursor().position() == 9
    assert editor.has_unsaved_changes()
    assert len(editor.description_field.sizes()) == len(original_sizes)
    view.editor.undo()
    assert view.editor.toPlainText() == "First paragraph"
    assert window.workspace.active_panel("center") in {"event", "entity"}


def test_exit_restores_inspector_with_detached_observers(focus_setup):
    _, editor, controller = focus_setup
    view = editor.desc_edit
    controller.enter(editor)
    surface = editor._focus_surface
    assert QObject.disconnect(surface.effects._document_connection)
    assert QObject.disconnect(surface.view_connections[0])

    controller.exit()

    assert controller.active is None
    assert editor._focus_surface is None
    assert editor.inspector.isVisible()
    assert editor.description_field.indexOf(view) == 0


def test_workspace_switch_exits_focus_without_reloading_dirty_inspector(
    focus_setup, qtbot, tmp_path
):
    from PySide6.QtCore import QSettings

    from src.app.coordinators.workspace_coordinator import WorkspaceCoordinator
    from src.services.workspace_store import WorkspaceStore

    window, editor, focus = focus_setup
    kind = "event" if editor is window.event_editor else "entity"
    coordinator = WorkspaceCoordinator(
        window.workspace,
        WorkspaceStore(
            QSettings(str(tmp_path / "focus.ini"), QSettings.Format.IniFormat)
        ),
        lambda: kind,
        lambda: focus.exit(restore_focus=False) if focus.active else None,
        window,
    )
    coordinator.restore()
    window.workspace.show_panel(kind)
    focus.enter(editor)
    view = editor.desc_edit.editor
    document = view.document()
    qtbot.keyClicks(view, " draft")
    text = view.toPlainText()
    cursor = view.textCursor()
    position, anchor = cursor.position(), cursor.anchor()
    selected_id = editor._get_current_item_id()
    assert editor.has_unsaved_changes()
    coordinator.activate("writing")
    coordinator.activate("chronology")
    coordinator.activate("overview")
    assert focus.active is None
    assert view.document() is document
    assert view.toPlainText() == text
    assert view.textCursor().position() == position
    assert view.textCursor().anchor() == anchor
    assert editor._get_current_item_id() == selected_id
    assert editor.has_unsaved_changes()
    view.undo()
    assert view.toPlainText() == "First paragraph"


def test_workspace_roundtrip_retains_real_inspector_scroll(
    focus_setup, qtbot, tmp_path
):
    from PySide6.QtCore import QSettings

    from src.app.coordinators.workspace_coordinator import WorkspaceCoordinator
    from src.services.workspace_store import WorkspaceStore

    window, editor, focus = focus_setup
    kind = "event" if editor is window.event_editor else "entity"
    coordinator = WorkspaceCoordinator(
        window.workspace,
        WorkspaceStore(
            QSettings(str(tmp_path / "scroll.ini"), QSettings.Format.IniFormat)
        ),
        lambda: kind,
        lambda: focus.exit(restore_focus=False) if focus.active else None,
        window,
    )
    coordinator.restore()
    view = editor.desc_edit.editor
    view.setPlainText("Paragraph with enough text for scrolling.\n" * 150)
    qtbot.wait(1)
    view.verticalScrollBar().setValue(100)
    position = view.verticalScrollBar().value()
    coordinator.activate("writing")
    coordinator.activate("chronology")
    coordinator.activate("overview")
    qtbot.wait(1)
    assert view.verticalScrollBar().value() == position


def test_escape_and_local_button_restore_layout(focus_setup, qtbot):
    _window, editor, controller = focus_setup
    editor._presentation.focus_button.click()
    assert controller.active is editor
    qtbot.keyClick(editor.desc_edit.editor, Qt.Key.Key_Escape)
    assert controller.active is None
    assert editor.header_widget.isVisible()
    assert not editor.has_unsaved_changes()


def test_focus_action_uses_secondary_writing_row(focus_setup):
    _window, editor, _controller = focus_setup
    view = editor.desc_edit
    layout = view.layout()
    row = editor._presentation.focus_button.parentWidget()
    assert layout.indexOf(view.toolbar_presentation.menu_row) < layout.indexOf(
        view.toolbar
    )
    assert row is view.link_toolbar
    assert layout.indexOf(view.toolbar) < layout.indexOf(row)
    assert any(
        item.button is editor._presentation.focus_button and item.pinned
        for item in row._items
    )
    assert editor._presentation.focus_button.toolTip() == "Focus writing (F11)"


def test_local_focus_control_stays_checked_until_exit(focus_setup):
    _window, editor, controller = focus_setup
    button = editor._presentation.focus_button
    button.click()
    assert controller.active is editor
    assert button.isChecked()
    controller.toggle_for(editor)
    assert controller.active is editor
    assert button.isChecked()
    controller.exit()
    assert not button.isChecked()


def test_read_only_entity_cannot_enter(focus_setup):
    _window, editor, controller = focus_setup
    if not isinstance(editor, EntityEditorWidget):
        pytest.skip("Only Entity has a temporal read-only mode")
    editor.set_read_only_mode(True)
    assert not editor._presentation.focus_button.isEnabled()
    assert not controller.action.isEnabled()
    controller.enter(editor)
    assert controller.active is None
    editor.set_read_only_mode(False)
    assert editor._presentation.focus_button.isEnabled()


@pytest.mark.parametrize("width", [360, 560, 800, 1200])
def test_focus_controls_fit_available_width(focus_setup, qtbot, width):
    window, editor, controller = focus_setup
    window.resize(width, 650)
    controller.enter(editor)
    qtbot.wait(10)
    assert editor._focus_surface.width() == window.workspace.width()
    assert editor._focus_surface.exit_button.isVisible()
    assert editor._focus_surface.toc_button.isVisible()
    assert editor._focus_surface.toolbar_button.isVisible()
    assert editor._focus_surface.options_button.isVisible()
    surface = editor._focus_surface
    assert (
        surface.options_button.mapTo(surface, QPoint(0, 0)).y()
        > surface.exit_button.geometry().bottom()
    )


def test_width_presets_apply_to_live_editor(focus_setup, qtbot):
    window, editor, controller = focus_setup
    window.resize(1600, 800)
    view = editor.desc_edit
    view.apply_description_font(DUOSPACE_FONT_CHOICE)
    original_limits = (view.minimumWidth(), view.maximumWidth())
    controller.enter(editor)
    surface = editor._focus_surface
    text = view.editor
    document = text.document()
    cursor = text.textCursor()
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    text.setTextCursor(cursor)
    source = view.get_wiki_text()
    wide = view.width()
    controller.set_width("standard")
    qtbot.waitUntil(lambda: view.width() < wide)
    standard = view.width()
    surface.toc_button.setChecked(True)
    qtbot.waitUntil(lambda: view.width() > standard)
    controller.set_width("fill_pane")
    qtbot.waitUntil(lambda: view.width() == surface.contentsRect().width() - 24)
    assert text.document() is document
    assert text.textCursor().selectedText() == cursor.selectedText()
    assert view.get_wiki_text() == source
    assert not editor.has_unsaved_changes()
    controller.exit()
    assert (view.minimumWidth(), view.maximumWidth()) == original_limits


def test_paragraph_focus_keeps_spelling_and_survives_mode_switch(focus_setup, qtbot):
    _, editor, controller = focus_setup
    view = editor.desc_edit
    view.set_wiki_text("First paragraph\n\nSecond paragraph")
    text = view.editor
    text.moveCursor(QTextCursor.MoveOperation.Start)
    controller.enter(editor)
    surface = editor._focus_surface
    paragraph, scrolling = surface.options_button.menu().actions()
    assert not paragraph.isChecked()
    assert not scrolling.isChecked()
    text.spell_check._matches = [LTMatch(0, 5, "Test", [], "SPELL", "misspelling")]
    text.spell_check._render()
    paragraph.trigger()
    qtbot.waitUntil(lambda: len(text.extraSelections()) > 1)
    assert not scrolling.isChecked()
    assert {item.cursor.selectedText() for item in text.extraSelections()} == {
        "First",
        "Second paragraph",
    }
    source = view.get_wiki_text()
    view.toggle_view_mode()
    qtbot.waitUntil(lambda: bool(text.extraSelections()))
    assert view.get_wiki_text() == source
    controller.exit()
    assert not text.extraSelections()
    controller._settings.sync()
    controller._settings = QSettings(
        controller._settings.fileName(), QSettings.Format.IniFormat
    )
    controller.enter(editor)
    paragraph, scrolling = editor._focus_surface.options_button.menu().actions()
    assert paragraph.isChecked()
    assert not scrolling.isChecked()


def test_paragraph_focus_keeps_an_entire_markdown_unit(focus_setup, qtbot):
    _, editor, controller = focus_setup
    view = editor.desc_edit
    original = "First line\nSecond line\n\n```\nliteral\n```\n\nLast paragraph"
    view.set_wiki_text(original)
    text = view.editor
    text.moveCursor(QTextCursor.MoveOperation.Start)
    controller.enter(editor)
    editor._focus_surface.options_button.menu().actions()[0].trigger()
    qtbot.waitUntil(lambda: bool(text.extraSelections()))
    assert {item.cursor.selectedText() for item in text.extraSelections()} == {
        "```",
        "literal",
        "Last paragraph",
    }
    text.setTextCursor(text.document().find("literal"))
    qtbot.waitUntil(
        lambda: any(
            item.cursor.selectedText() == "Second line"
            for item in text.extraSelections()
        )
    )
    assert not any(
        item.cursor.selectedText() in {"```", "literal"}
        for item in text.extraSelections()
    )
    assert view.get_wiki_text() == original


def test_writing_options_keyboard_menu_closes_before_focus_writing(focus_setup, qtbot):
    _, editor, controller = focus_setup
    controller.enter(editor)
    button = editor._focus_surface.options_button
    menu = button.menu()
    opened = []
    menu.aboutToShow.connect(lambda: opened.append(True))
    button.setFocus()
    QTimer.singleShot(100, lambda: qtbot.keyClick(menu, Qt.Key.Key_Escape))
    qtbot.keyClick(button, Qt.Key.Key_Space)
    # The menu may open with or without blocking the key press.
    qtbot.waitUntil(lambda: bool(opened) and not menu.isVisible())
    assert controller.active is editor
    qtbot.keyClick(button, Qt.Key.Key_Escape)
    assert controller.active is None


def test_paragraph_focus_keeps_both_cells_in_the_active_table_row(focus_setup, qtbot):
    _, editor, controller = focus_setup
    view = editor.desc_edit
    view.set_wiki_text(
        "Before\n\n| Left | Right |\n| --- | --- |\n| Ada | Bea |\n| Cai | Dee |"
    )
    text = view.editor
    cursor = text.document().find("Ada")
    cursor.clearSelection()
    text.setTextCursor(cursor)
    controller.enter(editor)
    editor._focus_surface.options_button.menu().actions()[0].trigger()
    qtbot.waitUntil(lambda: bool(text.extraSelections()))
    dimmed = {item.cursor.selectedText() for item in text.extraSelections()}
    assert {"Cai", "Dee"} <= dimmed
    assert not ({"Ada", "Bea"} & dimmed)


def test_focus_scrollbar_keeps_drag_target_and_ignores_auto_scroll(focus_setup, qtbot):
    from PySide6.QtWidgets import QStyle, QStyleOptionSlider

    _, editor, controller = focus_setup
    view = editor.desc_edit
    view.set_wiki_text("\n\n".join(f"Paragraph {i}" for i in range(80)))
    bar = view.editor.verticalScrollBar()
    original = bar.styleSheet()
    controller.enter(editor)
    qtbot.waitUntil(lambda: bar.isVisible() and bar.maximum() > 0)
    effect = bar.graphicsEffect()
    idle = effect.opacity()
    bar.setValue(bar.maximum() // 2)
    assert effect.opacity() == idle
    option = QStyleOptionSlider()
    bar.initStyleOption(option)
    control = QStyle.ComplexControl.CC_ScrollBar
    thumb = QStyle.SubControl.SC_ScrollBarSlider
    rect = bar.style().subControlRect(control, option, thumb, bar)
    for x in (1, bar.width() - 2):
        point = QPoint(x, rect.center().y())
        assert bar.style().hitTestComplexControl(control, option, point, bar) == thumb
    bar.triggerAction(QAbstractSlider.SliderAction.SliderPageStepAdd)
    assert idle < effect.opacity() < 1
    controller.exit()
    assert bar.graphicsEffect() is None
    assert bar.styleSheet() == original


def test_typewriter_centers_keyboard_edits_after_manual_positioning(focus_setup, qtbot):
    _, editor, controller = focus_setup
    view = editor.desc_edit
    view.set_wiki_text("\n\n".join(f"## Section {row}" for row in range(60)))
    controller.enter(editor)
    surface = editor._focus_surface
    text = view.editor
    paragraph, scrolling = surface.options_button.menu().actions()
    scrolling.trigger()
    assert not paragraph.isChecked()
    surface.toc_button.setChecked(True)
    position = text.get_headings()[25][2]
    view.toc_widget.header_clicked.emit(position)

    def centered():
        return (
            abs(text.cursorRect().center().y() - text.viewport().rect().center().y())
            <= 1
        )

    qtbot.waitUntil(centered)
    view.toc_widget.header_clicked.emit(position)
    qtbot.waitUntil(centered)
    text.setFocus()
    qtbot.keyClick(text, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
    assert text.textCursor().position() == 0
    qtbot.waitUntil(centered)
    qtbot.keyClick(text, Qt.Key.Key_Right)
    qtbot.waitUntil(
        lambda: abs(
            text.cursorRect().center().y() - text.viewport().rect().center().y()
        )
        <= 1
    )
    bar = text.verticalScrollBar()
    bar.triggerAction(QAbstractSlider.SliderAction.SliderPageStepAdd)
    browsed = bar.value()
    qtbot.wait(10)
    assert bar.value() == browsed
    paragraph.trigger()
    text.moveCursor(QTextCursor.MoveOperation.Start)
    qtbot.keyClicks(text, "Text ")
    qtbot.waitUntil(lambda: bool(text.extraSelections()))
    qtbot.waitUntil(
        lambda: abs(text.cursorRect().center().y() - text.viewport().height() // 2) <= 1
    )
    controller.exit()
    controller.enter(editor)
    assert editor._focus_surface.options_button.menu().actions()[1].isChecked()


def test_typewriter_centers_empty_draft_through_wraps_and_final_line(
    focus_setup, qtbot
):
    _, editor, controller = focus_setup
    view = editor.desc_edit
    view.set_wiki_text("")
    text = view.editor
    policy = text.verticalScrollBarPolicy()
    controller.enter(editor)
    action = editor._focus_surface.options_button.menu().actions()[1]
    action.trigger()

    def centered():
        return (
            abs(text.cursorRect().center().y() - text.viewport().rect().center().y())
            <= 1
        )

    qtbot.waitUntil(centered)
    assert not text.document().isUndoAvailable()
    text.setFocus()
    for _ in range(12):
        qtbot.keyClicks(text, "writing through a soft wrap ")
        qtbot.waitUntil(centered)
    qtbot.keyClick(text, Qt.Key.Key_Return)
    qtbot.waitUntil(centered)
    qtbot.keyClicks(text, "Last line")
    qtbot.waitUntil(centered)
    view.toggle_view_mode()
    qtbot.waitUntil(centered)
    text.setFocus()
    text.moveCursor(QTextCursor.MoveOperation.Start)
    qtbot.keyClicks(text, "First ")
    qtbot.waitUntil(centered)
    text.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClick(text, Qt.Key.Key_Return)
    qtbot.keyClicks(text, "Source ending")
    qtbot.waitUntil(centered)
    controller.exit()
    assert text.verticalScrollBar().minimum() == 0
    assert text.verticalScrollBarPolicy() == policy
    controller.enter(editor)
    qtbot.waitUntil(centered)


def test_typewriter_stays_centered_when_window_is_maximized(focus_setup, qtbot):
    window, editor, controller = focus_setup
    view = editor.desc_edit
    view.set_wiki_text("Long paragraph " * 12 + "\n\nAnother paragraph")
    controller.enter(editor)
    text = view.editor
    text.moveCursor(QTextCursor.MoveOperation.Start)
    editor._focus_surface.options_button.menu().actions()[1].trigger()

    def centered():
        return (
            abs(text.cursorRect().center().y() - text.viewport().rect().center().y())
            <= 1
        )

    qtbot.waitUntil(centered)
    # Qt can see a modifier key before Windows handles the maximize shortcut.
    qtbot.keyClick(text, Qt.Key.Key_Meta)
    qtbot.keyClick(text, Qt.Key.Key_Up, Qt.KeyboardModifier.MetaModifier)
    window.showMaximized()
    qtbot.wait(50)
    assert window.isMaximized()
    assert controller.active is editor
    assert text.textCursor().position() == 0
    qtbot.waitUntil(centered)
    window.showNormal()
    qtbot.wait(50)
    qtbot.waitUntil(centered)


def test_focus_writing_wraps_an_overwide_word_without_editing_it(focus_setup, qtbot):
    window, editor, controller = focus_setup
    window.workspace.hide_zone("left")
    window.resize(700, 750)
    view = editor.desc_edit
    view.set_wiki_text("A draft begins")
    controller.enter(editor)
    text = view.editor
    qtbot.waitUntil(lambda: text.viewport().width() > 280)
    text.moveCursor(QTextCursor.MoveOperation.End)
    word = "a" * 140
    qtbot.keyClicks(text, " " + word)

    def assert_soft_wrap():
        document = text.document()
        assert document.blockCount() == 1
        assert document.firstBlock().layout().lineCount() > 1
        assert text.horizontalScrollBar().maximum() == 0
        assert text.verticalScrollBar().maximum() == 0
        assert view.get_wiki_text() == "A draft begins " + word

    assert_soft_wrap()
    view.toggle_view_mode()
    assert_soft_wrap()


def test_navigation_closes_focus_without_blocking_panel(focus_setup):
    window, editor, controller = focus_setup
    controller.enter(editor)
    window.workspace.show_panel("project")
    assert controller.active is None
    assert window.workspace.active_panel("left") == "project"
    assert editor._focus_surface is None


@pytest.mark.parametrize("zone", ["left", "center", "right", "bottom"])
def test_focus_covers_every_pane(focus_setup, qtbot, zone):
    window, editor, controller = focus_setup
    workspace = window.workspace
    panel_id = "event" if isinstance(editor, EventEditorWidget) else "entity"
    if zone != "center":
        workspace.move_panel(panel_id, zone)
    for pane_zone in ("left", "right", "bottom"):
        workspace.show_zone(pane_zone)

    controller.enter(editor)
    assert controller.active is editor
    assert editor._focus_surface.geometry() == workspace.rect()
    qtbot.mouseClick(editor.desc_edit.editor.viewport(), Qt.MouseButton.LeftButton)
    assert controller.active is editor


def test_floating_controls_preserve_geometry(focus_setup, qtbot):
    window, editor, controller = focus_setup
    window.activateWindow()
    controller.enter(editor)
    qtbot.wait(30)
    surface = editor._focus_surface
    view = editor.desc_edit
    before = view.geometry()
    qtbot.keyClicks(view.editor, "a")
    assert not surface.panel.isVisible()
    assert surface.exit_button.isVisible()
    assert not view.link_toolbar.isVisible()
    assert not view.toolbar_presentation.menu_row.isVisible()
    # Deliver a local move without relying on the OS cursor or desktop focus.
    point = QPoint(20, 6)
    QApplication.sendEvent(
        surface,
        QMouseEvent(
            QEvent.Type.MouseMove,
            point.toPointF(),
            surface.mapToGlobal(point).toPointF(),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )
    qtbot.waitUntil(surface.panel.isVisible, timeout=1000)
    assert view.editor.hasFocus()
    qtbot.keyClicks(view.editor, "b")
    assert not surface.panel.isVisible()
    qtbot.keyClick(view.editor, Qt.Key.Key_F10)
    assert surface.toolbar_button.hasFocus()
    assert surface.panel.isVisible()
    assert view.geometry() == before
    controller.exit()
    assert view.link_toolbar.isVisible()
    assert view.toolbar_presentation.menu_row.isVisible()


@pytest.mark.parametrize("initial", ["normal", "maximized", "fullscreen"])
def test_fullscreen_restores_window_state(focus_setup, qtbot, initial):
    window, editor, controller = focus_setup
    if initial == "maximized":
        window.showMaximized()
    elif initial == "fullscreen":
        window.showFullScreen()
    qtbot.wait(20)
    original = window.windowState()
    controller.fullscreen = True
    controller.enter(editor)
    qtbot.waitUntil(window.isFullScreen)
    controller.exit()
    qtbot.waitUntil(lambda: window.windowState() == original, timeout=1500)


def test_failure_stays_visible_until_save_succeeds(focus_setup, qtbot):
    _, editor, controller = focus_setup
    controller.enter(editor)
    qtbot.keyClicks(editor.desc_edit.editor, " text")
    editor.finish_save(editor.begin_save(), False)
    assert editor._focus_surface.failure.isVisible()
    assert not editor._focus_surface.panel.isVisible()
    editor.finish_save(editor.begin_save(), True)
    assert not editor._focus_surface.failure.isVisible()


def test_same_item_reload_keeps_focus_new_item_exits(focus_setup):
    _window, editor, controller = focus_setup
    controller.enter(editor)
    if isinstance(editor, EventEditorWidget):
        editor.load_event(
            Event(id="event", name="Arrival", lore_date=0.0, description="Again")
        )
        assert controller.active is editor
        editor.load_event(Event(id="other", name="Elsewhere", lore_date=0.0))
    else:
        editor.load_entity(
            Entity(id="entity", name="Ada", type="Character", description="Again")
        )
        assert controller.active is editor
        editor.load_entity(Entity(id="other", name="Elsewhere", type="Character"))
    assert controller.active is None


def test_repeated_entry_restores_width_and_chrome(focus_setup, qtbot):
    _window, editor, controller = focus_setup
    view = editor.desc_edit
    # Allow queued layout updates before recording the state to restore. Some
    # font backends keep a vertical scrollbar even at this window size.
    qtbot.wait(20)
    original_limits = (view.minimumWidth(), view.maximumWidth())
    original_sizes = editor.description_field.sizes()
    for _ in range(3):
        editor._presentation.focus_button.click()
        qtbot.wait(10)
        assert controller.active is editor
        assert editor.inspector.isHidden()
        surface = editor._focus_surface
        available = surface.width() - 24
        assert view.width() == view.minimumWidth() == view.maximumWidth()
        assert view.width() <= available
        surface.toc_button.click()
        surface.toc_button.click()
        surface.exit_button.click()
        qtbot.wait(10)
        assert controller.active is None
        assert not editor.inspector.isHidden()
        assert (view.minimumWidth(), view.maximumWidth()) == original_limits
        # A scrollbar appearing or disappearing can change the splitter's
        # available width by one gutter without changing the user allocation.
        gutter = editor.scroll_area.verticalScrollBar().sizeHint().width()
        assert all(
            abs(restored - original) <= gutter
            for restored, original in zip(
                editor.description_field.sizes(), original_sizes, strict=True
            )
        )
        assert not editor.has_unsaved_changes()


def test_keyboard_navigation_keeps_destination_focus(focus_setup, qtbot):
    from PySide6.QtWidgets import QLineEdit

    window, editor, controller = focus_setup
    project = window.workspace.panel("project")
    field = QLineEdit(project)
    field.show()
    controller.enter(editor)
    field.setFocus()
    qtbot.wait(10)
    assert controller.active is None
    assert field.hasFocus()
