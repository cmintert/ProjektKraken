"""Canonical routes and live-state preservation for the four-page inspector."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QUrl
from PySide6.QtGui import QFont, QFontDatabase, QTextCursor
from PySide6.QtWidgets import QAbstractButton, QListWidgetItem, QWidget

from src.core.authoring_context import (
    ContextItem,
    ContextTag,
    EntityAuthoringContext,
    EventAuthoringContext,
)
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.entities import Entity
from src.core.events import Event
from src.core.summary_data import SummaryData
from src.core.theme_manager import ThemeManager
from src.gui.widgets.editor_presentation import SupportingSectionHeader
from src.gui.widgets.entity_editor import EntityEditorWidget
from src.gui.widgets.event_editor import EventEditorWidget
from src.gui.widgets.splitter_tab_inspector import DraggableTabWidget, _move_tab

pytestmark = [
    pytest.mark.ci_fast,
    pytest.mark.usefixtures("isolated_theme_manager"),
]


@pytest.fixture(params=["entity", "event"])
def editor(request, qtbot):
    parent = QWidget()
    parent.worker = MagicMock()
    qtbot.addWidget(parent)
    if request.param == "entity":
        widget = EntityEditorWidget(parent)
        widget.load_entity(
            Entity(
                id="person",
                name="Ada",
                type="Character",
                description="Old harbor",
                attributes={"rank": "Scholar"},
            )
        )
    else:
        widget = EventEditorWidget(parent)
        widget.set_calendar_converter(
            CalendarConverter(CalendarConfig.create_default())
        )
        widget.load_event(
            Event(
                id="event",
                name="Arrival",
                lore_date=0.0,
                description="Old harbor",
                attributes={"rank": "Scholar"},
            )
        )
    qtbot.addWidget(widget)
    widget.resize(871, 720)
    widget.setWindowFlag(Qt.WindowType.Window, True)
    widget.show()
    return widget


@pytest.mark.parametrize("font_size", [10, 20])
def test_header_controls_align_after_theme_and_font_changes(editor, qtbot, font_size):
    manager = ThemeManager()
    editor.setFont(QFont("Segoe UI", font_size))
    editor.name_edit.setText("Unsaved name")
    for theme in manager.themes:
        manager.set_theme(theme, persist=False)
        editor.setStyleSheet(
            manager.format_stylesheet(
                Path("src/resources/main.qss").read_text("utf-8")
            ).replace("font-size: 10pt;", f"font-size: {font_size}pt;")
        )
        for width in (360, 900):
            editor.resize(width, 720)

            def aligned():
                heights = tuple(
                    (control.height(), control.minimumHeight())
                    for control in editor._presentation._header_controls
                )
                assert len({height for height, _minimum in heights}) == 1, (
                    theme,
                    width,
                    heights,
                )

            qtbot.waitUntil(aligned)
            assert editor.name_edit.font().pointSize() == font_size
            assert editor.name_edit.text() == "Unsaved name"
            assert editor.has_unsaved_changes()


def test_large_inspector_allocates_spare_height_to_its_body(editor, qtbot):
    editor.setStyleSheet(
        ThemeManager().format_stylesheet(
            Path("src/resources/main.qss").read_text("utf-8")
        )
    )
    editor.name_edit.setText("Unfinished name draft")
    editor.name_edit.setFocus()
    editor.name_edit.setSelection(3, 5)
    selection = editor.name_edit.selectedText()
    for width, height in ((800, 1100), (360, 720), (800, 1100)):
        editor.resize(width, height)
        header = editor._presentation.header_scroll

        def header_fits_content():
            natural = editor.header_widget.layout().totalHeightForWidth(
                header.viewport().width()
            )
            if natural < 0:
                natural = editor.header_widget.sizeHint().height()
            return header.height() == natural

        qtbot.waitUntil(header_fits_content)
        footer = editor.btn_save.parentWidget()
        assert footer.height() == footer.layout().heightForWidth(footer.width())
        assert editor.btn_save.geometry().right() == footer.contentsRect().right()
        assert editor.btn_save.y() >= editor.btn_discard.y()
        assert editor.btn_save.height() == editor.btn_discard.height()
        if height == 1100:
            assert editor.inspector.height() > 800
        assert editor.name_edit.text() == "Unfinished name draft"
        assert editor.name_edit.selectedText() == selection
        assert editor.name_edit.hasFocus()


def test_wrapped_footer_reserves_readable_body_space(editor, qtbot):
    from scripts.check_action_labels import _enlarge_fonts, _long_labels

    font_path = Path("C:/Windows/Fonts/segoeui.ttf")
    if font_path.exists():
        QFontDatabase.addApplicationFont(str(font_path))
    editor.setFont(QFont("Segoe UI", 10))
    editor.setStyleSheet(
        ThemeManager().format_stylesheet(
            Path("src/resources/main.qss").read_text("utf-8")
        )
    )
    _enlarge_fonts(editor, 2)
    _long_labels(editor)
    editor.resize(240, 720)

    def readable_body_height():
        required = max(
            (
                button.heightForWidth(button.width())
                for button in editor.scroll_area.findChildren(QAbstractButton)
                if button.isVisibleTo(editor)
                and callable(getattr(button, "label_geometry", None))
            ),
            default=0,
        )
        return editor.scroll_area.viewport().height() >= required

    qtbot.waitUntil(readable_body_height)
    footer = editor.btn_save.parentWidget()
    assert footer.height() == footer.layout().heightForWidth(footer.width())
    assert editor.btn_save.geometry().right() == footer.contentsRect().right()
    assert editor.btn_discard.geometry().right() == footer.contentsRect().right()
    assert editor.btn_save.height() == editor.btn_discard.height()


@pytest.mark.parametrize("editor", ["event"], indirect=True)
def test_event_overflow_commands_stay_available_across_themes(
    editor, qtbot, monkeypatch
):
    manager = ThemeManager()
    before = editor.desc_edit.get_wiki_text()
    for name in ("dark_mode", "fantasy_mode", "light_mode"):
        monkeypatch.setattr(manager, "current_theme_name", name)
        theme = manager.get_theme()
        manager.theme_changed.emit(theme)
        qtbot.wait(1)
        tabs = editor.inspector.main_tabs
        tabs._populate_overflow()
        assert editor.show_world_at_event_action in tabs.overflow_menu.actions()
        assert editor.inject_menu.menuAction() in tabs.overflow_menu.actions()
        assert editor.desc_edit.get_wiki_text() == before


def test_canonical_destinations_and_details_are_live_views(editor):
    inspector = editor.inspector
    tabs = inspector.main_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Overview",
        "Connections",
        "Details",
        "Media",
    ]
    composition = editor._presentation.composition
    assert composition.details_views.currentIndex() == 0
    assert composition.details.isAncestorOf(editor.tag_editor)
    assert composition.details_views.widget(0).isAncestorOf(editor.attribute_editor)
    assert composition.sheet_home.content.isAncestorOf(editor.sheet_builder)
    for key, section in zip(
        ("overview", "connections", "details", "media"),
        (
            editor.tab_details,
            editor.tab_relations,
            composition.details,
            editor.tab_gallery,
        ),
        strict=True,
    ):
        inspector.activate_section_id(key)
        assert tabs.currentWidget() is section
        assert section.isVisible()
        assert all(
            tabs.widget(i).isHidden()
            for i in range(tabs.count())
            if tabs.widget(i) is not section
        )
    assert not editor.has_unsaved_changes()


@pytest.mark.parametrize("section_id", ["world_context", "sheet"])
def test_auxiliary_split_return_and_reset_preserve_live_content(editor, section_id):
    inspector = editor.inspector
    composition = editor._presentation.composition
    home = (
        composition.context_home
        if section_id == "world_context"
        else composition.sheet_home
    )
    content = home.content
    document = editor.desc_edit.editor.document()
    original = editor.desc_edit.get_wiki_text()
    editor.desc_edit.editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.desc_edit.editor.insertPlainText(" rebuilt")
    cursor = editor.desc_edit.editor.textCursor()
    selection = (cursor.anchor(), cursor.position())
    views = composition.details_views
    views.setCurrentIndex(1)
    inspector.activate_section_id(section_id)
    inspector.open_auxiliary_below(section_id)
    assert home.detached
    assert home.placeholder.isVisibleTo(home)
    assert home.pane.isAncestorOf(content)
    assert inspector.splitter.count() == 2
    inspector.open_auxiliary_below(section_id)
    assert inspector.splitter.count() == 2
    assert inspector._pane_for(home.pane).currentWidget() is home.pane
    inspector.return_auxiliary(section_id)
    assert not home.detached
    assert content.parentWidget() is home
    assert inspector.splitter.count() == 1
    assert views.currentIndex() == 1
    inspector.open_auxiliary_below(section_id)
    inspector.reset_layout()
    assert not home.detached
    assert tabs_count(inspector) == 4
    assert views.currentIndex() == 1
    assert editor.desc_edit.editor.document() is document
    assert editor.desc_edit.get_wiki_text().endswith(" rebuilt")
    cursor = editor.desc_edit.editor.textCursor()
    assert (cursor.anchor(), cursor.position()) == selection
    assert editor.has_unsaved_changes()
    editor.desc_edit.editor.undo()
    assert editor.desc_edit.get_wiki_text() == original
    editor.desc_edit.editor.redo()
    assert editor.desc_edit.get_wiki_text() == original + " rebuilt"


def tabs_count(inspector):
    return sum(pane.count() for pane in inspector.findChildren(DraggableTabWidget))


def test_more_menu_has_visible_layout_and_support_routes(editor):
    tabs = editor.inspector.main_tabs
    assert tabs.overflow_button.isVisible()
    assert tabs.overflow_button.text() == "More actions"
    assert tabs.overflow_button.geometry().left() >= 0
    assert tabs.overflow_button.geometry().right() <= tabs.rect().right()
    tabs._populate_overflow()
    actions = {action.text(): action for action in tabs.overflow_menu.actions()}
    assert {
        "Overview",
        "Connections",
        "Details",
        "Media",
        "Split active section below",
        "Open World context below",
        "Open Sheet below",
        "Reset inspector layout",
    } <= actions.keys()
    actions["Open World context below"].trigger()
    assert editor._presentation.composition.context_home.detached
    assert not editor.authoring_context._embedded
    tabs._populate_overflow()
    next(
        action
        for action in tabs.overflow_menu.actions()
        if action.text() == "Return World context here"
    ).trigger()
    assert editor.authoring_context._embedded
    assert editor.authoring_context.scroll_area.isHidden()
    assert editor._presentation.context_disclosure.isChecked()
    assert not editor.has_unsaved_changes()


def test_split_content_can_be_dragged_and_returned_to_its_home(editor):
    inspector = editor.inspector
    inspector.open_auxiliary_below("sheet")
    home = editor._presentation.composition.sheet_home
    source = inspector._pane_for(home.pane)
    target = inspector.main_tabs
    assert _move_tab(source, target, 0, 0)
    inspector.return_auxiliary("sheet")
    assert home.content.parentWidget() is home
    assert target.count() == 4
    assert inspector.splitter.count() == 1
    inspector.reset_layout()
    assert not editor.has_unsaved_changes()


@pytest.mark.parametrize("partial_insert", [False, True])
def test_failed_auxiliary_split_restores_original_home(
    editor, monkeypatch, partial_insert
):
    inspector = editor.inspector
    home = editor._presentation.composition.context_home
    insert = DraggableTabWidget.addTab

    def fail(target, *args):
        if partial_insert:
            insert(target, *args)
        raise RuntimeError("Rejected pane insertion")

    monkeypatch.setattr(DraggableTabWidget, "addTab", fail)
    inspector.open_auxiliary_below("world_context")
    assert not home.detached
    assert home.content.parentWidget() is home
    assert home.pane.parentWidget() is home
    assert inspector.splitter.count() == 1
    assert inspector.main_tabs.count() == 4
    assert editor.authoring_context._embedded
    assert not editor.has_unsaved_changes()


def test_same_object_and_new_object_keep_destination_and_details_view(editor):
    inspector = editor.inspector
    inspector.activate_section_id("details")
    editor._presentation.composition.details_views.setCurrentIndex(1)
    inspector.open_auxiliary_below("world_context")
    editor._presentation.context_disclosure.setChecked(True)
    editor.sheet_builder.set_layout_editing(True)
    current_id = editor._get_current_item_id()
    for item_id in (current_id, "next"):
        if isinstance(editor, EntityEditorWidget):
            editor.load_entity(
                Entity(
                    id=item_id,
                    name="Next",
                    type="Character",
                    attributes={"rank": "Scholar"},
                )
            )
        else:
            editor.load_event(
                Event(
                    id=item_id,
                    name="Next",
                    lore_date=0.0,
                    attributes={"rank": "Scholar"},
                )
            )
        assert (
            inspector.main_tabs.currentWidget()
            is editor._presentation.composition.details
        )
        assert editor._presentation.composition.details_views.currentIndex() == 1
        assert editor.sheet_builder.layout_button.isChecked() == (item_id == current_id)
        assert editor._presentation.composition.context_home.detached
        assert editor._presentation.context_disclosure.isChecked()
        assert not editor.has_unsaved_changes()


def test_partial_content_relocation_returns_widget_home(editor, monkeypatch):
    home = editor._presentation.composition.context_home
    insert = home._pane_layout.addWidget

    def fail(*args):
        insert(*args)
        raise RuntimeError("Content relocation failed after insertion")

    monkeypatch.setattr(home._pane_layout, "addWidget", fail)
    editor.inspector.open_auxiliary_below("world_context")
    assert not home.detached
    assert home.content.parentWidget() is home
    assert home._layout.indexOf(home.content) == 0
    assert home.placeholder.isHidden()
    assert editor.authoring_context._embedded
    assert editor.inspector.splitter.count() == 1
    assert not editor.has_unsaved_changes()


def test_context_navigation_retains_original_signals_and_renderer(editor, qtbot):
    renderer = editor.authoring_context
    if isinstance(editor, EntityEditorWidget):
        renderer.set_entity_context(EntityAuthoringContext(entity_id="person"))
    else:
        renderer.set_context(
            EventAuthoringContext(
                event_id="event",
                context_date=0.0,
                participants=(ContextItem("person", "entity", "Ada"),),
            )
        )
    html = renderer.primary_view.toHtml()
    editor.inspector.open_auxiliary_below("world_context")
    with qtbot.waitSignal(editor.navigate_to_relation) as signal:
        renderer.primary_view.anchorClicked.emit(QUrl("kraken://person"))
    assert signal.args == ["person"]
    editor.inspector.return_auxiliary("world_context")
    assert renderer.primary_view.toHtml() == html
    assert not editor.has_unsaved_changes()


def test_same_context_refresh_preserves_nested_disclosure(editor):
    renderer = editor.authoring_context
    if isinstance(editor, EntityEditorWidget):
        context = EntityAuthoringContext(
            entity_id="person",
            tags=tuple(ContextTag(str(i), f"Tag {i}") for i in range(5)),
        )
        present = renderer.set_entity_context
        other = replace(context, entity_id="next")
    else:
        context = EventAuthoringContext(
            event_id="event",
            context_date=0,
            participants=tuple(
                ContextItem(str(i), "entity", f"Person {i}") for i in range(5)
            ),
        )
        present = renderer.set_context
        other = replace(context, event_id="next")
    present(context)
    editor.inspector.activate_section_id("world_context")
    renderer.more_button.setChecked(True)
    renderer.set_loading()
    present(context)
    assert renderer.more_button.isChecked()
    assert not renderer.sections_host.isHidden()
    editor.inspector.open_auxiliary_below("world_context")
    editor.inspector.return_auxiliary("world_context")
    assert renderer.more_button.isChecked()
    present(other)
    assert not renderer.more_button.isChecked()
    assert not editor.has_unsaved_changes()


def test_tags_and_sheet_edits_remain_dirty_through_view_changes(editor, qtbot):
    editor.inspector.activate_section_id("details")
    qtbot.keyClicks(editor.tag_editor.tag_input, "historical")
    qtbot.keyClick(editor.tag_editor.tag_input, Qt.Key.Key_Return)
    assert editor.tag_editor.get_tags() == ["historical"]
    editor.inspector.activate_section_id("sheet")
    editor.sheet_builder._pairs["rank"].value_edit.setPlainText("Master")
    editor.inspector.open_auxiliary_below("sheet")
    editor.inspector.return_auxiliary("sheet")
    editor._presentation.composition.details_views.setCurrentIndex(0)
    assert editor.attribute_editor.get_attributes()["rank"] == "Master"
    assert editor.sheet_builder.get_attributes()["rank"] == "Master"
    assert editor.has_unsaved_changes()


@pytest.mark.parametrize("editor", ["entity"], indirect=True)
def test_media_attachment_navigation_follows_dragged_destination(editor):
    assert isinstance(editor, EntityEditorWidget)
    inspector = editor.inspector
    inspector.activate_section_id("media")
    inspector.split_active_section()
    item = QListWidgetItem("Caption")
    item.setData(Qt.ItemDataRole.UserRole, "attachment")
    editor.gallery.list_widget.addItem(item)
    inspector.activate_section_id("overview")
    editor._show_context_attachment("attachment")
    assert inspector._pane_for(editor.tab_gallery).currentWidget() is editor.tab_gallery
    assert editor.gallery.list_widget.currentItem() is item
    assert not editor.has_unsaved_changes()


@pytest.mark.parametrize("editor", ["event"], indirect=True)
def test_invalid_date_and_newer_prose_survive_section_navigation(editor, qtbot):
    assert isinstance(editor, EventEditorWidget)
    field = editor.date_edit.txt_date
    field.setFocus()
    field.selectAll()
    qtbot.keyClicks(field, "not a date")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    editor.desc_edit.editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.desc_edit.editor.insertPlainText(" again")
    editor.inspector.activate_section_id("details")
    editor.inspector.open_auxiliary_below("sheet")
    editor.inspector.reset_layout()
    assert field.text() == "not a date"
    assert editor.temporal_widget.has_pending_draft()
    assert editor.desc_edit.get_wiki_text().endswith(" again")
    assert not editor.btn_save.isEnabled()
    requests = []
    editor.save_requested.connect(requests.append)
    editor.autosave_manager._perform_autosave()
    assert len(requests) == 1
    assert requests[0]["__preserve_timing"] is True
    assert "lore_date" not in requests[0]
    assert editor.temporal_widget.has_pending_draft()
    qtbot.keyClick(field, Qt.Key.Key_Escape)
    assert editor.has_unsaved_changes()


@pytest.mark.parametrize("editor", ["event"], indirect=True)
def test_local_pane_width_reflows_date_without_changing_semantics(editor, qtbot):
    assert isinstance(editor, EventEditorWidget)
    field = editor.date_edit
    field.txt_date.setText("c. 1218")
    field._on_draft_edited("c. 1218")
    assert field.commit_draft()
    expression = field.get_expression().to_dict()
    field.date_fields_button.setChecked(True)
    field.resize(300, field.height())
    qtbot.waitUntil(lambda: field._structured_compact)
    grid = field._structured_grid
    assert [
        grid.getItemPosition(grid.indexOf(control))[0]
        for control in (field.spin_year, field.combo_month, field.combo_day)
    ] == [1, 3, 5]
    field.resize(700, field.height())
    assert not field._structured_compact
    assert field.get_expression().to_dict() == expression
    assert "uncertainty" in field.date_fields_button.text()


def test_auxiliary_reset_does_not_leave_deferred_deletion_with_content(editor, qtbot):
    inspector = editor.inspector
    inspector.open_auxiliary_below("world_context")
    inspector.open_auxiliary_below("sheet")
    source = inspector._pane_for(editor._presentation.composition.sheet_home.pane)
    assert _move_tab(source, inspector.main_tabs, 0, 0)
    source._cleanup_empty_pane(source, inspector.splitter)
    inspector.reset_layout()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qtbot.wait(250)
    inspector.open_auxiliary_below("sheet")
    inspector.return_auxiliary("sheet")
    assert editor.sheet_builder.get_attributes()["rank"] == "Scholar"
    assert not editor.has_unsaved_changes()


def test_selection_scroll_and_undo_survive_navigation_and_resize(editor, qtbot):
    text = editor.desc_edit.editor
    original = "\n".join(f"Paragraph {i}" for i in range(100))
    text.setPlainText(original)
    text.moveCursor(QTextCursor.MoveOperation.End)
    text.insertPlainText(" newer draft")
    cursor = text.textCursor()
    cursor.setPosition(10)
    cursor.setPosition(25, QTextCursor.MoveMode.KeepAnchor)
    text.setTextCursor(cursor)
    document = text.document()
    scroll = text.verticalScrollBar()
    scroll.setValue(scroll.maximum() // 2)
    position = scroll.value()
    editor.inspector.activate_section_id("details")
    editor.inspector.open_auxiliary_below("sheet")
    editor.inspector.reset_layout()
    editor.resize(331, 720)
    editor.resize(871, 720)
    qtbot.wait(10)
    assert text.document() is document
    assert (text.textCursor().anchor(), text.textCursor().position()) == (10, 25)
    assert scroll.value() == position
    text.undo()
    assert text.get_wiki_text() == original
    assert editor.has_unsaved_changes()
    text.redo()
    assert text.get_wiki_text() == original + " newer draft"


def test_collapsed_summary_indicates_retained_content(editor):
    editor.summary_widget.set_summary(
        SummaryData(text="Saved summary", hash="source", timestamp=0, model="test")
    )
    assert not editor.summary_checkbox.isChecked()
    assert editor.summary_checkbox.text() == "Summary…"
    assert not editor._presentation.summary_availability.isHidden()
    editor.inspector.open_auxiliary_below("world_context")
    editor.inspector.reset_layout()
    assert not editor._presentation.summary_availability.isHidden()
    editor.summary_widget.clear_summary()
    assert editor.summary_checkbox.text() == "Summary…"
    assert editor._presentation.summary_availability.isHidden()
    assert not editor.has_unsaved_changes()


def test_narrow_toolbar_menus_reuse_authored_actions(editor, qtbot):
    editor.resize(331, 720)
    (sheet,) = editor._presentation._toolbar_more_buttons
    writing = editor.desc_edit.toolbar_presentation
    qtbot.waitUntil(writing.menu_row.isVisible)
    assert editor.desc_edit.action_toggle_mode in writing._menus["View"].actions()
    editor.inspector.activate_section_id("sheet")
    assert not sheet.isVisible()
    editor.sheet_builder.layout_button.click()
    qtbot.waitUntil(sheet.isVisible)
    assert editor.sheet_builder._act_add_header in sheet.menu().actions()
    sheet.menu().actions()[2].trigger()  # The existing Add Divider action.
    assert any("divider" in str(row) for row in editor.sheet_builder.get_layout())
    assert editor.has_unsaved_changes()


def test_supporting_tools_are_contextual_and_start_closed(editor):
    presentation = editor._presentation
    assert presentation.writing_column.isAncestorOf(editor.description_field)
    assert presentation.writing_column.isAncestorOf(presentation.writing_actions)
    assert presentation.writing_column.isAncestorOf(editor.summary_container)
    assert presentation.writing_column.isAncestorOf(editor.llm_container)
    assert editor.summary_checkbox.text() == "Summary…"
    assert editor.llm_checkbox.text() == "Draft with AI…"
    assert presentation.writing_actions.isAncestorOf(editor.summary_checkbox)
    assert presentation.writing_actions.isAncestorOf(editor.llm_checkbox)
    assert editor.summary_container.isHidden()
    assert editor.llm_container.isHidden()
    assert isinstance(presentation.history_disclosure, SupportingSectionHeader)
    assert presentation.history_disclosure.accessibleName() == "History & context"
    assert not presentation.history_disclosure.isChecked()
    assert presentation.composition.history_body.isHidden()
    assert not editor.raster_appearances_checkbox.isVisibleTo(editor)
    if isinstance(editor, EntityEditorWidget):
        assert not hasattr(editor, "timeline_checkbox")
        assert not editor.linked_events_section.isVisibleTo(editor)
    else:
        assert all(
            getattr(label, "text", lambda: "")() != "Linked events"
            for label in presentation.composition.history_body.findChildren(QWidget)
        )
    assert not editor.has_unsaved_changes()


def test_entity_source_caption_tracks_its_field_visibility(editor):
    if not isinstance(editor, EntityEditorWidget):
        return
    label = editor._presentation._source_label
    assert editor.description_source_label.isHidden()
    assert label.isHidden()
    editor.description_source_label.show()
    assert not label.isHidden()
    editor.description_source_label.hide()
    assert label.isHidden()


def test_entity_source_caption_shares_a_row_at_inspector_widths(editor, qtbot):
    if not isinstance(editor, EntityEditorWidget):
        return
    label = editor._presentation._source_label
    value = editor.description_source_label
    value.setText("Entity baseline")
    value.show()
    for width in (360, 900):
        editor.resize(width, 720)

        def aligned():
            assert label.isVisible()
            assert value.isVisible()
            assert label.geometry().top() == value.geometry().top()
            assert label.geometry().right() < value.geometry().left()

        qtbot.waitUntil(aligned)


def test_opening_supporting_tools_never_generates_or_mutates(editor, qtbot):
    if isinstance(editor, EventEditorWidget):
        editor._presentation.writing_disclosure.setChecked(True)
    summary_requests = []
    generated_text = []
    saves = []
    editor.summary_generation_requested.connect(summary_requests.append)
    editor.llm_generator.text_generated.connect(generated_text.append)
    editor.save_requested.connect(saves.append)
    text = editor.desc_edit.get_wiki_text()
    for button in (
        editor.summary_checkbox,
        editor.llm_checkbox,
        editor._presentation.history_disclosure,
    ):
        button.setFocus()
        qtbot.keyClick(button, Qt.Key.Key_Space)
        assert button.isChecked()
    assert editor.summary_container.isVisibleTo(editor)
    assert editor.llm_container.isVisibleTo(editor)
    assert editor._presentation.composition.history_body.isVisibleTo(editor)
    assert editor.desc_edit.get_wiki_text() == text
    assert not summary_requests and not generated_text and not saves
    assert not editor.has_unsaved_changes()


def test_concurrent_summary_edit_and_generation_inputs_survive_toggle(editor):
    if isinstance(editor, EventEditorWidget):
        editor._presentation.writing_disclosure.setChecked(True)
    summary = editor.summary_widget
    summary.set_summary(
        SummaryData(text="Old summary", hash="source", timestamp=0, model="test")
    )
    editor.summary_checkbox.click()
    editor.llm_checkbox.click()
    summary._begin_edit()
    inner = summary.text_display.editor
    inner.moveCursor(QTextCursor.MoveOperation.End)
    inner.insertPlainText(" unsaved")
    cursor = inner.textCursor()
    cursor.setPosition(3)
    cursor.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
    inner.setTextCursor(cursor)
    document = inner.document()
    generator = editor.llm_generator
    generator.custom_prompt_edit.setPlainText("Keep the shoreline unchanged")
    prompt_document = generator.custom_prompt_edit.editor.document()
    generator.temperature_spin.setValue(33)
    generator.max_tokens_spin.setValue(1024)
    generator.rag_cb.setChecked(False)
    committed = []
    summary.edit_committed.connect(committed.append)
    editor.summary_checkbox.click()
    assert editor.llm_container.isVisibleTo(editor)
    editor.summary_checkbox.click()
    editor.llm_checkbox.click()
    assert editor.summary_container.isVisibleTo(editor)
    editor.llm_checkbox.click()
    editor.inspector.open_auxiliary_below("world_context")
    editor.inspector.reset_layout()
    assert summary.text_display.get_wiki_text().endswith(" unsaved")
    assert not summary.text_display.isReadOnly()
    assert inner.document() is document
    assert (inner.textCursor().anchor(), inner.textCursor().position()) == (3, 8)
    assert inner.document().isUndoAvailable()
    assert generator.custom_prompt_edit.editor.document() is prompt_document
    assert generator.custom_prompt_edit.toPlainText() == "Keep the shoreline unchanged"
    assert generator.temperature_spin.value() == 33
    assert generator.max_tokens_spin.value() == 1024
    assert not generator.rag_cb.isChecked()
    assert editor.summary_checkbox.isChecked() and editor.llm_checkbox.isChecked()
    assert not committed


def test_same_object_refresh_and_reset_keep_supporting_choices(editor):
    editor.summary_checkbox.setChecked(True)
    editor.llm_checkbox.setChecked(True)
    editor._presentation.history_disclosure.setChecked(True)
    if isinstance(editor, EntityEditorWidget):
        editor.load_entity(Entity(id="person", name="Ada", type="Character"))
    else:
        editor.load_event(Event(id="event", name="Arrival", lore_date=0))
    editor.inspector.open_auxiliary_below("world_context")
    editor.inspector.open_auxiliary_below("sheet")
    editor.inspector.reset_layout()
    assert editor.summary_checkbox.isChecked()
    assert editor.llm_checkbox.isChecked()
    assert editor._presentation.history_disclosure.isChecked()
    assert not editor.has_unsaved_changes()


@pytest.mark.parametrize("editor", ["entity"], indirect=True)
@pytest.mark.parametrize("width", [360, 1100])
@pytest.mark.parametrize("has_events", [False, True])
def test_linked_events_actions_stay_reachable_and_preserve_drafts(
    editor, qtbot, width, has_events
):
    editor.resize(width, 900)
    section = editor.linked_events_section
    text = editor.desc_edit.editor
    text.insertPlainText("Unsaved history draft")
    cursor = text.textCursor()
    cursor.setPosition(2)
    cursor.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
    text.setTextCursor(cursor)
    relations = (
        [
            {
                "id": "link",
                "source_id": "event",
                "source_kind": "event",
                "source_event_name": "Arrival",
                "source_event_date": 1,
                "rel_type": "involved",
                "attributes": {},
            }
        ]
        if has_events
        else []
    )
    editor._load_entity_relations([], relations)
    original_text = text.toPlainText()
    original_entity = editor._current_entity_id
    editor.timeline_display.set_playhead_time(42)
    button = section.add_event_button if has_events else section.empty_action
    manager = ThemeManager()
    for theme in manager.themes:
        manager.set_theme(theme, persist=False)
        editor._presentation.history_disclosure.setChecked(True)
        editor.scroll_area.ensureWidgetVisible(button)
        qtbot.waitUntil(lambda: button.isVisibleTo(editor))
        editor.activateWindow()
        disclosure = editor._presentation.history_disclosure
        disclosure.setFocus()
        qtbot.waitUntil(disclosure.hasFocus)
        qtbot.keyClick(disclosure, Qt.Key.Key_Tab)
        assert button.hasFocus()
        assert button.isEnabled()
        assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert section.picker_anchor() is button
        assert button.width() >= button.minimumSizeHint().width()
        assert section.display.isVisibleTo(editor)
        assert section.isAncestorOf(section.display)
        assert "Record and manage linked events" in (
            editor._presentation.composition.history_caption.text()
        )
        assert text.toPlainText() == original_text
        assert text.textCursor().selectionStart() == 2
        assert text.textCursor().selectionEnd() == 8
        assert editor._current_entity_id == original_entity
        assert editor.timeline_display._playhead_time == 42
        assert editor.has_unsaved_changes()
        editor._presentation.history_disclosure.setChecked(False)
        assert not button.isVisibleTo(editor)
    editor._presentation.history_disclosure.setChecked(True)
    editor._load_entity_relations([], [])
    qtbot.waitUntil(lambda: section.empty_action.isVisibleTo(editor))
    assert not section.add_event_button.isVisibleTo(editor)
    assert section.picker_anchor() is section.empty_action


@pytest.mark.parametrize("editor", ["entity"], indirect=True)
@pytest.mark.parametrize("has_events", [False, True])
def test_history_picker_uses_visible_anchor_and_local_cancel(editor, qtbot, has_events):
    from src.app.coordinators.editor_coordinator import EditorCoordinator
    from src.gui.widgets.wiki_link_authoring import EntryLinkPicker

    host = editor.parentWidget()
    host.entity_editor = editor
    host.data_coordinator = MagicMock()
    event = Event(name="Shared council", lore_date=5)
    host.data_coordinator.cached_events = [event]
    coordinator = EditorCoordinator(host)
    editor.linked_events_section.set_has_events(has_events)
    editor._presentation.history_disclosure.setChecked(True)
    anchor = editor.linked_events_section.picker_anchor()
    editor.scroll_area.ensureWidgetVisible(anchor)
    editor.desc_edit.editor.insertPlainText("Keep this draft")
    draft = editor.desc_edit.toPlainText()
    commands = []
    coordinator.command_requested.connect(commands.append)
    intent = {"entity_id": "person", "key": "involved"}
    coordinator._pick_lifecycle_event(intent)
    picker = anchor.findChild(EntryLinkPicker)
    assert picker is not None and picker.isVisible()
    assert picker.parentWidget() is anchor
    assert not picker.link_button.isEnabled()
    qtbot.keyClick(picker.search, Qt.Key.Key_Escape)
    assert not commands
    assert editor.desc_edit.toPlainText() == draft
    coordinator._pick_lifecycle_event(intent)
    picker = next(p for p in anchor.findChildren(EntryLinkPicker) if p.isVisible())
    picker.results.setCurrentRow(0)
    assert picker.link_button.isEnabled()
    qtbot.mouseClick(picker.link_button, Qt.MouseButton.LeftButton)
    assert len(commands) == 1
    assert commands[0].intent == {**intent, "event_id": event.id}
    assert editor.desc_edit.toPlainText() == draft
    assert editor._current_entity_id == "person"


@pytest.mark.parametrize("editor", ["entity"], indirect=True)
def test_linked_events_fit_the_existing_document_without_nested_scroll(editor, qtbot):
    assert isinstance(editor, EntityEditorWidget)
    view = editor.timeline_display._text_display
    document = view.document()
    editor.timeline_display.set_relations(
        [
            {
                "id": str(i),
                "source_id": f"event-{i}",
                "source_event_date": float(i),
                "source_event_name": "A council meeting with a long name",
                "attributes": {"payload": {"rank": "Master"}},
            }
            for i in range(6)
        ]
    )
    editor.resize(331, 720)
    editor._presentation.history_disclosure.setChecked(True)
    qtbot.waitUntil(lambda: editor.scroll_area.verticalScrollBar().maximum() > 0)
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() == 0)
    assert view.document() is document
    assert view.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert view.height() >= view.document().size().height()
    assert editor.scroll_area.verticalScrollBar().maximum() > 0
    assert not editor.has_unsaved_changes()


def test_writing_tool_toggles_preserve_prose_selection_scroll_and_undo(editor, qtbot):
    if isinstance(editor, EventEditorWidget):
        editor._presentation.writing_disclosure.setChecked(True)
    text = editor.desc_edit.editor
    text.setPlainText("\n".join(f"Paragraph {i}" for i in range(100)))
    text.moveCursor(QTextCursor.MoveOperation.End)
    text.insertPlainText(" newer draft")
    cursor = text.textCursor()
    cursor.setPosition(10)
    cursor.setPosition(25, QTextCursor.MoveMode.KeepAnchor)
    text.setTextCursor(cursor)
    scroll = text.verticalScrollBar()
    scroll.setValue(scroll.maximum() // 2)
    position = scroll.value()
    document = text.document()
    for button in (
        editor.summary_checkbox,
        editor.llm_checkbox,
        editor._presentation.history_disclosure,
    ):
        button.setFocus()
        qtbot.keyClick(button, Qt.Key.Key_Space)
        qtbot.keyClick(button, Qt.Key.Key_Space)
    assert text.document() is document
    assert (text.textCursor().anchor(), text.textCursor().position()) == (10, 25)
    assert scroll.value() == position
    text.undo()
    assert not text.toPlainText().endswith(" newer draft")
    assert editor.has_unsaved_changes()


def test_quiet_support_styles_survive_theme_changes(editor, qapp, monkeypatch):
    monkeypatch.setattr(qapp, "setStyleSheet", editor.setStyleSheet)
    monkeypatch.setattr(qapp, "setPalette", editor.setPalette)
    manager = ThemeManager()
    for theme in ("light_mode", "dark_mode"):
        manager.set_theme(theme, qapp)
        for button in (editor.summary_checkbox, editor.llm_checkbox):
            assert not button.icon().isNull()
            for role in (
                "action_quiet_normal_text",
                "action_quiet_hover_bg",
                "action_quiet_checked_bg",
                "action_quiet_disabled_text",
                "focus_ring",
            ):
                assert manager.get_theme()[role] in button.styleSheet()
            assert manager.get_theme()["entity_main"] not in button.styleSheet()
            assert manager.get_theme()["event_main"] not in button.styleSheet()
        assert manager.get_theme()["text_dim"] in (
            editor._presentation.composition.history_container.styleSheet()
        )


def test_writing_disclosures_expose_state_and_keep_panels_independent(editor, qtbot):
    """Both quiet actions show direction and announce their expanded state."""
    if isinstance(editor, EventEditorWidget):
        editor._presentation.writing_disclosure.setChecked(True)
    summary = editor.summary_checkbox
    draft = editor.llm_checkbox
    assert summary.accessibleDescription().startswith("Collapsed. ")
    assert draft.accessibleDescription().startswith("Collapsed. ")
    assert summary.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    assert draft.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon

    summary.setFocus()
    qtbot.keyClick(summary, Qt.Key.Key_Space)
    assert summary.isChecked()
    assert summary.accessibleDescription().startswith("Expanded. ")
    assert editor.summary_container.isVisibleTo(editor)
    assert not draft.isChecked()

    draft.click()
    assert draft.accessibleDescription().startswith("Expanded. ")
    assert editor.llm_container.isVisibleTo(editor)
    draft.setEnabled(False)
    draft.click()
    assert draft.isChecked()
    assert draft.accessibleDescription().startswith("Expanded. ")
    draft.setEnabled(True)
    summary.click()
    assert summary.accessibleDescription().startswith("Collapsed. ")
    assert not editor.summary_container.isVisibleTo(editor)
    assert editor.llm_container.isVisibleTo(editor)
    assert not editor.has_unsaved_changes()


def test_summary_action_retains_generation_and_staged_edit_signals(editor, qtbot):
    editor.summary_checkbox.click()
    with qtbot.waitSignal(editor.summary_generation_requested) as request:
        editor.summary_widget.generate_btn.click()
    assert request.args[0].id == editor._get_current_item_id()
    assert not editor.has_unsaved_changes()
    editor.summary_widget.set_summary(
        SummaryData(text="Original summary", hash="source", timestamp=0, model="test")
    )
    editor.summary_widget.edit_btn.click()
    editor.summary_widget.text_display.editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.summary_widget.text_display.editor.insertPlainText(" refined")
    with qtbot.waitSignal(editor.summary_widget.edit_committed) as commit:
        editor.summary_widget.done_btn.click()
    assert commit.args == ["Original summary refined"]
    assert editor.has_unsaved_changes()
    assert not editor._presentation.summary_availability.isHidden()
