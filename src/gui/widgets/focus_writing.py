"""Temporary writing presentation for Event and Entity descriptions."""

from __future__ import annotations

from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, QMetaObject, QObject, QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import (
    QFontMetricsF,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QResizeEvent,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.core.settings_registry import DEFAULT_FOCUS_WRITING_WIDTH, FOCUS_WRITING_WIDTHS
from src.core.theme_manager import ThemeManager
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.editor_presentation import COMPACT_EDITOR_WIDTH
from src.gui.widgets.focus_chrome import WritingControls, WritingWindow
from src.gui.widgets.focus_writing_effects import FocusWritingEffects
from src.gui.widgets.standard_buttons import LabelSizedToolButton as QToolButton
from src.gui.widgets.standard_buttons import StandardButton as QPushButton

_PARAGRAPH_FOCUS_KEY = "writing/paragraph_focus"
_TYPEWRITER_SCROLLING_KEY = "writing/typewriter_scrolling"


class _FocusSurface(QWidget):
    """Named controls kept in the temporary writing view."""

    panel: QWidget
    title_row: QHBoxLayout
    controls: WritingControls
    title_label: QLabel
    status_label: QLabel
    failure: QLabel
    toolbar_button: QToolButton
    toc_button: QToolButton
    options_button: QToolButton
    exit_button: QPushButton
    writing_view: Any
    effects: FocusWritingEffects
    view_connections: tuple[QMetaObject.Connection, ...]

    def __init__(self, parent: QWidget, width_choice: str) -> None:
        super().__init__(parent)
        self.width_choice = width_choice
        self._reading_anchor: tuple[QTextCursor, int] | None = None
        self._restore_scroll = QTimer(self)
        self._restore_scroll.setSingleShot(True)
        self._restore_scroll.timeout.connect(self._restore_reading_position)

    def focus_targets(self) -> list[QWidget]:
        """Include floating controls in keyboard navigation order."""
        return [self.panel, self.exit_button, self.writing_view]

    def reflow(self) -> None:
        """Fill compact panes and cap wide panes at the preferred reading width."""
        view = self.writing_view
        # Leave room for the first line even before the floating rows fade.
        # Typewriter mode already supplies its own space above the caret.
        top = 48 if self.effects.scrolling_enabled else min(176, self.height() // 3)
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(12, top, 12, 48)
        available = max(1, self.contentsRect().width() - 24)
        document = view.editor.document()
        line_length = view.editor._typography.line_length
        if self.width_choice == "wide":
            line_length *= 1.15
        preferred = round(
            QFontMetricsF(document.defaultFont()).averageCharWidth() * line_length
            + document.documentMargin() * 2
            + view.editor.verticalScrollBar().sizeHint().width()
            + 6
        )
        if not view.toc_widget.isHidden() and available >= COMPACT_EDITOR_WIDTH:
            preferred += 200 + view._content_layout.spacing()
        width = (
            available if self.width_choice == "fill_pane" else min(available, preferred)
        )
        if view.minimumWidth() != width or view.maximumWidth() != width:
            editor = view.editor
            if (
                not self.effects.following_caret
                and editor.verticalScrollBar().value()
                and self._reading_anchor is None
            ):
                cursor = editor.cursorForPosition(
                    QPoint(int(document.documentMargin()), 0)
                )
                self._reading_anchor = (cursor, editor.cursorRect(cursor).top())
            view.setFixedWidth(width)
            self._restore_scroll.start()
        self.effects.refresh()

    def _restore_reading_position(self) -> None:
        anchor, self._reading_anchor = self._reading_anchor, None
        if anchor is not None and not self.effects.following_caret:
            cursor, offset = anchor
            editor = self.writing_view.editor
            if cursor.document() is editor.document():
                bar = editor.verticalScrollBar()
                bar.setValue(bar.value() + editor.cursorRect(cursor).top() - offset)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        """Recompute width from available space, never from a stale size hint."""
        super().resizeEvent(event)
        self.controls.position()
        self.reflow()


class FocusWritingController(QObject):
    """Own the shared focus view and workspace navigation behavior."""

    def __init__(self, window: Any, view_menu: QMenu) -> None:
        """Bind the two description editors to the live workspace."""
        super().__init__(window)
        self.window = window
        self.workspace = window.workspace
        self.editors = {"event": window.event_editor, "entity": window.entity_editor}
        self._active_panel_id = self.workspace.active_panel("center")
        self.active: Any | None = None
        self._restoring = False
        self._settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        self._width_choice = DEFAULT_FOCUS_WRITING_WIDTH
        self.fullscreen = False
        self.action = declare_inspection(
            view_menu.addAction("Focus writing"),
            "src-gui-widgets-focus-writing-focuswritingcontroller-init-self-action|writing.focus|help-inspect-src-gui-widgets-focus-writing-focuswritingcontroller-init-self-action",
        )
        # Both the window and View menu use F11. The controller owns its lifetime.
        self.action.setParent(self)
        self.action.setCheckable(True)
        self.action.setShortcut(QKeySequence("F11"))
        self.action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.action.triggered.connect(self.toggle)
        for editor in self.editors.values():
            editor._focus_controller = self
            editor.focus_writing_requested.connect(
                lambda selected=editor: self.toggle_for(selected)
            )
            editor.name_edit.textChanged.connect(
                lambda text, selected=editor: self._update_title(selected, text)
            )
            editor.dirty_changed.connect(
                lambda _dirty, selected=editor: self._update_status(selected)
            )
        self.workspace.panel_activated.connect(self._on_panel_activated)
        window.addAction(self.action)
        connect_theme(self, self._apply_theme)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.installEventFilter(self)
            app.focusChanged.connect(self._on_focus_changed)
            window.destroyed.connect(lambda: app.removeEventFilter(self))
        self._update_action()

    def _current_editor(self) -> Any | None:
        panel = self._active_panel_id
        editor = self.editors.get(panel)
        return (
            editor
            if editor is not None
            and editor._get_current_item_id()
            and not editor.desc_edit.editor.isReadOnly()
            else None
        )

    def _update_action(self) -> None:
        self.action.setEnabled(
            self.active is not None or self._current_editor() is not None
        )
        self.action.setChecked(self.active is not None)
        self.action.setText("Exit focus" if self.active else "Focus writing")
        for editor in self.editors.values():
            editor._presentation.focus_button.setChecked(self.active is editor)
            editor._presentation.focus_button.setEnabled(
                self.active is editor
                or bool(editor._get_current_item_id())
                and not editor.desc_edit.editor.isReadOnly()
            )

    def toggle(self, _checked: bool = False) -> None:
        """Toggle for the active Event or Entity editor."""
        from src.gui.utils.help_context import owns_assistance_input

        if owns_assistance_input(QApplication.focusWidget()):
            return
        if self.active is not None:
            self.exit()
        else:
            editor = self._current_editor()
            if editor is not None:
                self.enter(editor)

    def toggle_for(self, editor: Any) -> None:
        """Enter from the local control; only exit actions close focus mode."""
        if self.active is editor:
            editor._presentation.focus_button.setChecked(True)
        elif editor._get_current_item_id() and not editor.desc_edit.editor.isReadOnly():
            if self.active is not None:
                self.exit()
            self.enter(editor)

    def _make_surface(self, editor: Any) -> _FocusSurface:
        surface = _FocusSurface(self.workspace, self._width_choice)
        surface.writing_view = editor.desc_edit
        surface.effects = FocusWritingEffects(editor.desc_edit.editor, surface)
        surface.setObjectName("FocusWritingSurface")
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(12, 48, 12, 48)
        layout.setSpacing(8)
        surface.panel = QWidget(surface)
        surface.panel.setObjectName("WritingControls")
        surface.panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        surface.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        header = QVBoxLayout(surface.panel)
        header.setSpacing(4)
        title_row = QHBoxLayout()
        surface.title_row = title_row
        title = QLabel(editor.name_edit.text())
        title.setObjectName("FocusWritingTitle")
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        title.setWordWrap(True)
        status = QLabel()
        status.setAccessibleName("Save status")
        toolbar_button = declare_inspection(
            QToolButton(),
            "src-gui-widgets-focus-writing-focuswritingcontroller-make-surface-toolbar-button|writing.focus|help-inspect-src-gui-widgets-focus-writing-focuswritingcontroller-make-surface-toolbar-button",
        )
        toolbar_button.setText("Formatting")
        toolbar_button.setCheckable(True)
        toolbar_button.setAccessibleName("Show formatting toolbar")
        toolbar_button.setMinimumHeight(32)
        toolbar_button.toggled.connect(editor.desc_edit.toolbar.setVisible)
        toc_button = declare_inspection(
            QToolButton(),
            "src-gui-widgets-focus-writing-focuswritingcontroller-make-surface-toc-button|writing.focus|help-inspect-src-gui-widgets-focus-writing-focuswritingcontroller-make-surface-toc-button",
        )
        toc_button.setText("Contents")
        toc_button.setCheckable(True)
        toc_button.setAccessibleName("Show table of contents")
        toc_button.setMinimumHeight(32)
        toc_button.toggled.connect(
            lambda checked: editor.desc_edit._toggle_toc()
            if checked != editor.desc_edit.toc_widget.isVisible()
            else None
        )
        toc_button.toggled.connect(surface.reflow)
        options_button = self._make_options_button(surface)
        exit_button = declare_inspection(
            QPushButton("Exit focus"),
            "src-gui-widgets-focus-writing-focuswritingcontroller-make-surface-exit-button|writing.focus|help-inspect-src-gui-widgets-focus-writing-focuswritingcontroller-make-surface-exit-button",
        )
        exit_button.setMinimumHeight(32)
        exit_button.setParent(surface)
        exit_button.setToolTip("Exit focus (F11)")
        exit_button.clicked.connect(self.exit)
        title_row.addWidget(title, 1)
        title_row.addWidget(status)
        header.addLayout(title_row)
        from src.gui.widgets.action_flow_layout import ActionFlowLayout

        controls = ActionFlowLayout()
        controls.setSpacing(8)
        controls.addStretch()
        for widget in (toolbar_button, toc_button, options_button):
            controls.addWidget(widget)
        header.addLayout(controls)
        writing_row = QHBoxLayout()
        writing_row.setContentsMargins(0, 0, 0, 0)
        writing_row.addStretch(1)
        writing_row.addWidget(editor.desc_edit)
        writing_row.addStretch(1)
        layout.addLayout(writing_row, 1)
        surface.title_label = title
        surface.status_label = status
        surface.failure = QLabel("Save failed — changes retained", surface)
        surface.failure.setWordWrap(True)
        surface.failure.hide()
        surface.toolbar_button = toolbar_button
        surface.toc_button = toc_button
        surface.options_button = options_button
        surface.exit_button = exit_button
        surface.controls = WritingControls(surface, editor._presentation.focus_button)
        return surface

    def _make_options_button(self, surface: _FocusSurface) -> QToolButton:
        button = declare_inspection(
            QToolButton(),
            "focus-writing-options|writing.focus|help-inspect-focus-writing-options",
        )
        button.setText("Writing options")
        button.setMinimumHeight(32)
        menu = QMenu(button)
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        for label, key, apply, inspection in (
            (
                "Paragraph focus",
                _PARAGRAPH_FOCUS_KEY,
                surface.effects.set_paragraph_focus,
                "focus-writing-paragraph|writing.focus|help-inspect-focus-writing-paragraph",
            ),
            (
                "Typewriter scrolling",
                _TYPEWRITER_SCROLLING_KEY,
                surface.effects.set_typewriter_scrolling,
                "focus-writing-typewriter|writing.focus|help-inspect-focus-writing-typewriter",
            ),
        ):
            action = declare_inspection(menu.addAction(label), inspection)
            action.setCheckable(True)
            checked = bool(self._settings.value(key, False, type=bool))
            action.setChecked(checked)
            apply(checked)
            action.toggled.connect(apply)
            if key == _TYPEWRITER_SCROLLING_KEY:
                action.toggled.connect(surface.reflow)
            action.toggled.connect(
                lambda enabled, setting=key: self._settings.setValue(setting, enabled)
            )
        return button

    def set_width(self, choice: str) -> None:
        """Apply the saved width to the active surface and future F11 sessions."""
        self._width_choice = (
            choice if choice in FOCUS_WRITING_WIDTHS else DEFAULT_FOCUS_WRITING_WIDTH
        )
        self.reflow()

    def reflow(self) -> None:
        """Refresh width after writing preferences change."""
        if self.active is not None:
            surface = self.active._focus_surface
            surface.width_choice = self._width_choice
            surface.reflow()

    def enter(self, editor: Any) -> None:
        """Show the original live editor in a centered writing surface."""
        if (
            self.active is not None
            or not editor._get_current_item_id()
            or editor.desc_edit.editor.isReadOnly()
        ):
            return
        self._restoring = True
        try:
            self._enter_view(editor)
            editor._focus_surface.setGeometry(self.workspace.rect())
            editor._focus_surface.raise_()
        finally:
            self._restoring = False

    def _enter_view(self, editor: Any) -> None:
        """Move the view while ignoring intermediate Qt focus transitions."""
        self.active = editor
        view = editor.desc_edit
        editor._focus_return_state = {
            "splitter_sizes": editor.description_field.sizes(),
            "toolbar": not view.toolbar.isHidden(),
            "toc": not view.toc_widget.isHidden(),
            "focus": view.editor.hasFocus(),
            "scroll": view.editor.verticalScrollBar().value(),
            "details_scroll": editor.scroll_area.verticalScrollBar().value(),
            "maximum_width": view.maximumWidth(),
            "minimum_width": view.minimumWidth(),
        }
        view.minimum_width_changed.disconnect(
            editor.description_field._reset_to_minimum_width
        )
        self._window_session = WritingWindow(self.window, self.fullscreen)
        surface = self._make_surface(editor)
        editor._focus_surface = surface
        surface.view_connections = (
            view.editor.view_mode_changed.connect(surface.reflow),
            view.editor.writing_font_changed.connect(surface.reflow),
            view.toc_widget.header_clicked.connect(surface.effects.follow_cursor),
        )
        surface.setGeometry(self.workspace.rect())
        view.set_focus_presentation(True)
        view.toc_widget.hide()
        editor.header_widget.hide()
        editor._presentation.header_scroll.hide()
        editor.inspector.hide()
        view.editor.verticalScrollBar().setValue(editor._focus_return_state["scroll"])
        surface.show()
        surface.raise_()
        surface.reflow()
        self._apply_theme(ThemeManager().get_theme())
        self._update_status(editor)
        editor._presentation.focus_button.setChecked(True)
        self._update_action()
        view.editor.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def exit(self, *, restore_focus: bool = True) -> None:
        """Restore the field and visual state without touching its document."""
        editor = self.active
        if editor is None or self._restoring:
            return
        self._restoring = True
        self.active = None
        try:
            state = editor._focus_return_state
            view = editor.desc_edit
            surface = editor._focus_surface
            surface.effects.close()
            surface._restore_scroll.stop()
            for connection in surface.view_connections:
                QObject.disconnect(connection)
            focused_scroll = view.editor.verticalScrollBar().value()
            surface.hide()
            surface.controls.restore()
            view.set_focus_presentation(False)
            self._window_session.restore()
            view.setMinimumWidth(state["minimum_width"])
            view.setMaximumWidth(state["maximum_width"])
            editor.description_field.insertWidget(0, view)
            view.show()
            editor._presentation.focus_button.setText("Focus writing")
            editor.header_widget.show()
            editor._presentation.header_scroll.show()
            editor.inspector.show()
            editor._content_widget.layout().activate()
            editor.description_field.setSizes(state["splitter_sizes"])
            view.toolbar.setVisible(state["toolbar"])
            view.toc_widget.setVisible(state["toc"])
            editor.scroll_area.verticalScrollBar().setValue(state["details_scroll"])
            view.editor.verticalScrollBar().setValue(focused_scroll)
            if restore_focus and state["focus"]:
                view.editor.setFocus(Qt.FocusReason.OtherFocusReason)
            elif restore_focus:
                editor._presentation.focus_button.setFocus(
                    Qt.FocusReason.OtherFocusReason
                )
            view.minimum_width_changed.connect(
                editor.description_field._reset_to_minimum_width
            )
            surface.setParent(None)
            surface.deleteLater()
            editor._focus_surface = None
            editor._presentation.focus_button.setText("Focus writing")
            editor._presentation.focus_button.setChecked(False)
            self.active = None
            self._update_action()
        finally:
            self._restoring = False

    def _update_title(self, editor: Any, text: str) -> None:
        if self.active is editor:
            editor._focus_surface.title_label.setText(text)

    def show_save_result(self, success: bool) -> None:
        """Keep failed saves visible even with the writing controls hidden."""
        if self.active is None:
            return
        self.active._focus_surface.failure.setVisible(not success)
        self.active._focus_surface.controls.position()

    def _update_status(self, editor: Any) -> None:
        if self.active is editor:
            editor._focus_surface.status_label.setText(
                "Unsaved changes" if editor.has_unsaved_changes() else "Saved"
            )

    def _apply_theme(self, _theme: dict) -> None:
        if self.active is not None:
            surface = self.active._focus_surface
            theme = ThemeManager().get_theme()
            surface.setStyleSheet(StyleHelper.get_writing_canvas_style())
            surface.failure.setStyleSheet(f"color: {theme['error']};")
            surface.title_label.setStyleSheet(
                f"color: {theme['text_main']}; font-weight: 600;"
            )
            surface.status_label.setStyleSheet(f"color: {theme['text_dim']};")
            surface.reflow()
            for button in (
                surface.toolbar_button,
                surface.toc_button,
                surface.options_button,
                surface.exit_button,
            ):
                button.setStyleSheet(
                    StyleHelper.get_tool_button_style()
                    + StyleHelper.get_inspector_focus_style()
                )

    def _active_zone(self) -> str | None:
        """Return the workspace zone containing the focused editor."""
        if self.active is None:
            return None
        panel_id = "event" if self.active is self.editors["event"] else "entity"
        return self.workspace.panel_zone(panel_id)

    def _on_panel_activated(self, panel_id: str) -> None:
        self._active_panel_id = panel_id
        if self.active is not None:
            active_id = "event" if self.active is self.editors["event"] else "entity"
            if panel_id != active_id:
                self.exit(restore_focus=False)
        self._update_action()

    def _on_focus_changed(self, _old: QWidget | None, now: QWidget | None) -> None:
        from src.gui.utils.help_context import owns_assistance_input

        if owns_assistance_input(now):
            return
        if now is None or self._restoring or not shiboken6.isValid(self.window):
            return
        if any(
            pane.isAncestorOf(now)
            for zone, pane in self.workspace.panes.items()
            if zone != (self._active_zone() or "center")
        ):
            self.exit(restore_focus=False)
            self._active_panel_id = None
            self._update_action()
        elif any(editor.isAncestorOf(now) for editor in self.editors.values()):
            self._active_panel_id = (
                "event" if self.editors["event"].isAncestorOf(now) else "entity"
            )
            self._update_action()

    def _key(self, watched: QWidget, event: QKeyEvent) -> bool:
        if self.active is None:
            return False
        surface = self.active._focus_surface
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return False
        if event.key() == Qt.Key.Key_F10:
            surface.controls.reveal()
            surface.toolbar_button.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if event.key() == Qt.Key.Key_Escape:
            completer = self.active.desc_edit.editor._completer
            popup = completer.popup() if completer is not None else None
            if popup is None or not popup.isVisible():
                self.exit()
                return True
        elif watched is surface.writing_view.editor and (
            event.text().isprintable()
            and event.text()
            or event.key()
            in (
                Qt.Key.Key_Delete,
                Qt.Key.Key_Backspace,
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
            )
        ):
            surface.controls.typing()
        return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Handle writing gestures without taking input from Help or popups."""
        if self.active is None or self._restoring:
            return False
        surface = self.active._focus_surface
        if watched is self.workspace and event.type() == QEvent.Type.Resize:
            surface.setGeometry(self.workspace.rect())
            surface.raise_()
        if event.type() not in (
            QEvent.Type.KeyPress,
            QEvent.Type.MouseMove,
            QEvent.Type.InputMethod,
        ):
            return False
        if not isinstance(watched, QWidget) or not shiboken6.isValid(self.window):
            return False
        if watched is not surface and not surface.isAncestorOf(watched):
            return False
        from src.gui.utils.help_context import owns_assistance_input

        if owns_assistance_input(watched):
            return False
        if isinstance(event, QMouseEvent):
            point = watched.mapTo(surface, event.position().toPoint())
            surface.controls.pointer(point.y())
        elif isinstance(event, QKeyEvent):
            return self._key(watched, event)
        elif watched is surface.writing_view.editor:
            surface.controls.typing()
        return False
