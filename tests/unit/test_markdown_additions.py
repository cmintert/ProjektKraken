"""Cross-surface contracts for Markdown writing."""

import pytest

from src.core.markdown_content import RenderTarget, parse_content, render_content
from src.core.markdown_document import Selection
from src.core.prose_session import ProseSession

SOURCE = (
    "> [!faq]- History\n> See [[Moon]] and ==old== text\n> - [x] Read\n\n- [ ] Write"
)


def test_fold_and_task():
    s = ProseSession(SOURCE)
    assert s.view.rich, s.view.revision.parsed.source_reasons
    assert s.view.text == "History\nSee Moon and old text\nRead\nWrite"
    assert [a.checked for a in s.view.revision.parsed.annotations] == [
        None,
        True,
        False,
    ]
    html = render_content(s.view.revision.parsed, RenderTarget.PUBLISHED)
    assert (
        "<details>" in html
        and "<summary>" in html
        and "<mark>old</mark>" in html
        and "☑" in html
    )
    assert "details" not in render_content(parse_content(SOURCE), RenderTarget.EXPORT)
    assert s.view.revision.source == SOURCE


@pytest.mark.parametrize(
    "source",
    [
        "- [ ] ",
        "- [X] **go**",
        "> [!note]\n> Text",
        "> [!note]+ Title\n> - [ ] Find 🐙",
    ],
)
def test_rich(source):
    s = ProseSession(source)
    assert s.view.rich
    assert "[" not in s.view.text


def test_nested():
    assert not ProseSession("> [!note]\n> > [!tip] Hello").view.rich
    assert not parse_content("```\n- [ ] fake\n```").annotations


def test_continue():
    s = ProseSession("- [x] abc")
    s.selection = Selection(3, 3)
    s.type_text("\n")
    assert s.document.current.source == "- [x] abc\n- [ ] "
    assert s.view.rich


def test_transactions():
    s = ProseSession("One 🐙\r\nTwo")
    s.selection = Selection(5, 0)
    s.highlight()
    assert s.view.rich and s.document.current.source == "==One 🐙==\r\nTwo"
    s.highlight()
    assert s.document.current.source == "One 🐙\r\nTwo"
    s.callout("faq", "+", "Check")
    assert s.document.current.source == "> [!faq]+ Check\r\n> One 🐙\r\n\r\nTwo"
    assert s.view.rich
    s.selection = Selection(0, 0)
    s.callout("note", "-", "")
    assert s.document.current.source.startswith("> [!note]-\r\n> One")
    s.travel()
    assert s.document.current.source.startswith("> [!faq]+ Check")
    assert "<details open" in render_content(
        s.document.current.parsed, RenderTarget.PUBLISHED
    )


def test_empty_and_quoted_task():
    s = ProseSession("> [!note]\n> - [x] Read")
    s.type_text("Title")
    assert s.document.current.source.startswith("> [!note] Title")
    end = len(s.view.text)
    s.selection = Selection(end, end)
    s.type_text("\n")
    assert s.document.current.source.endswith("\n> - [ ] ")
    s.type_text("Write")
    assert s.document.current.source.endswith("\n> - [ ] Write")
    assert s.view.rich


def test_types():
    from src.core.markdown_additions import ALIASES, ICONS

    for kind in [*ICONS, *ALIASES, "unrecognized"]:
        source = f"> [!{kind}]+ Title\n> **Body**"
        parsed = parse_content(source)
        assert parsed.annotations[0].icon == ICONS.get(
            ALIASES.get(kind, kind), ICONS["note"]
        )
        html = render_content(parsed, RenderTarget.PUBLISHED)
        assert "<summary>" in html and "<strong>Body</strong>" in html
        s = ProseSession(source)
        assert s.view.rich
        s.switch(False)
        assert s.view.text == source


def test_controls(qtbot, init_theme_manager):
    from PySide6.QtCore import Qt

    from src.gui.widgets.wiki_text_edit import WikiTextEdit

    w = WikiTextEdit(source_first=True)
    qtbot.addWidget(w)
    w.resize(360, 340)
    w.show()
    w.load_description("one", SOURCE)
    v = w.editor
    controls = v.prose.controls
    assert not v.document().find("Moon").block().isVisible()
    qtbot.mouseClick(
        v.viewport(), Qt.MouseButton.LeftButton, pos=controls.rect(0).center()
    )
    assert v.document().find("Moon").block().isVisible()
    assert v.prose.source == SOURCE
    qtbot.mouseClick(
        v.viewport(), Qt.MouseButton.LeftButton, pos=controls.rect(2).center()
    )
    assert v.prose.source == SOURCE.replace("[x]", "[ ]")
    v.undo()
    assert v.prose.source == SOURCE
    v.setReadOnly(True)
    controls.toggle(2)
    assert v.prose.source == SOURCE
    controls.toggle(0)
    assert not v.document().find("Moon").block().isVisible()
    v.setTextCursor(v.document().find("Moon"))
    assert v.textCursor().block().isVisible()
