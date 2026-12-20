"""Phase 2 source parity, ownership and invalidation boundaries."""

import pytest

from src.core.markdown_document import Selection
from src.core.markdown_prose import ProseProjection
from src.core.prose_session import ProseSession

pytestmark = pytest.mark.ci_fast


@pytest.mark.parametrize(
    "source",
    [
        "- - multiple markers",
        "> ~~~\n> code\n> ~~~",
        "#### deep",
        "`multiline\ncode`",
        "| X |\n| --- |\n| cell | excess |",
        "[**a**](https://example.com)",
        "A &amp; B",
        "<b>tag</b>",
        "![alt](image.png)",
    ],
)
def test_fallback_is_editable_and_exact(source):
    session = ProseSession(source)
    assert not session.view.rich
    session.type_text("new ")
    assert session.document.current.source == "new " + source
    session.travel()
    assert session.document.current.source == source


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_editable_blank_lines_keep_history_and_mode(nl):
    source = nl + "A" + nl * 4 + "B" + nl * 3
    session = ProseSession(source)
    assert session.view.text == "\nA\n\n\nB\n\n"
    for run in session.view.runs:
        if run.blank:
            session.selection = Selection(run.visual, run.visual)
            session.switch(False)
            session.switch(True)
            assert session.selection.position == run.visual
    session.selection = Selection(5, 5)
    session.type_text("\n")
    assert session.view.text == "\nA\n\n\n\nB\n\n"
    session.travel()
    assert session.document.current.source == source


def test_repeated_labels_emoji_and_reverse_selection_across_modes():
    source = "# 🌒\r\n\r\n\r\n[[id:a|Same]] and ***[[id:b|Same]]***"
    session = ProseSession(source)
    assert session.view.text == "🌒\n\nSame and Same"
    end = len(session.view.text)
    original = session.selection = Selection(end, end - 4)
    session.switch(False)
    assert session.selection.anchor > session.selection.position
    assert (
        session.view.text[session.selection.position : session.selection.anchor]
        == "Same"
    )
    session.switch(True)
    assert session.selection == original
    session.type_text("Moon")
    assert session.document.current.source == source.replace("b|Same", "b|Moon")
    session.travel()
    assert session.selection == original
    assert session.document.current.source == source


@pytest.mark.parametrize("level", [1, 2, 3])
def test_heading_and_emphasis_roundtrip(level):
    session = ProseSession("Before\n\n\nWater\n\nAfter")
    start = session.view.text.index("Water")
    original = session.selection = Selection(start + len("Water"), start)
    session.heading(level)
    session.emphasis(bold=True)
    session.emphasis(bold=False)
    assert (
        session.document.current.source
        == f"Before\n\n\n{'#' * level} ***Water***\n\nAfter"
    )
    assert session.view.run_at(start).italic and session.view.run_at(start).bold
    session.emphasis(bold=True)
    session.emphasis(bold=False)
    session.heading(0)
    assert session.document.current.source == "Before\n\n\nWater\n\nAfter"
    assert session.selection == original


def test_link_and_formatting_preserve_identity():
    session = ProseSession("Aldric leads")
    session.selection = Selection(6, 0)
    session.link("id:42")
    session.emphasis(bold=True)
    assert session.document.current.source == "**[[id:42|Aldric]]** leads"
    session.emphasis(bold=True)
    session.type_text("Chris")
    assert session.document.current.source == "[[id:42|Chris]] leads"


def test_edit_implicit_label_keeps_original_target():
    session = ProseSession("[[Tower]]")
    session.selection = Selection(0, 5)
    session.type_text("Keep")
    assert session.document.current.source == "[[Tower|Keep]]"
    session.type_text("!")
    assert session.document.current.source == "[[Tower|Keep]]!"


def test_reject_unsafe_edits_without_publishing_or_losing_redo():
    session = ProseSession("One **two** [[id:1|A]]")
    session.type_text("x")
    session.travel()
    revision = session.document.current
    session.selection = Selection(1, 7)
    with pytest.raises(ValueError):
        session.type_text("")
    session.selection = Selection(8, 9)
    with pytest.raises(ValueError):
        session.type_text("]]")
    session.selection = Selection(0, 4)
    with pytest.raises(ValueError):
        session.emphasis(bold=True)
    assert session.document.current is revision and session.document.can_redo


def test_local_updates_match_fresh_mapping_after_each_character():
    session = ProseSession("A plain sentence\n\n# 🌒\n\n**bold** and [[id:x|Link]]")
    session.selection = Selection(4, 4)
    for key in "alphabet":
        assert session.type_text(key)
        assert "parsed" not in vars(session.document.current)
        assert session.view == ProseProjection.build(session.document.current)
    assert not session.type_text("*")
    assert "parsed" in vars(session.document.current)


@pytest.mark.parametrize(
    "source,offset,key",
    [
        ("***bold***", 2, "x"),
        ("[[id:x|Label]]", 1, "t"),
        ("Body", 0, "A"),
        ("Text", 2, "."),
        ("One word", 3, "X"),
        ("Text", 1, "🌒"),
        ("abc.xyz", 1, "x"),
        ("A simple line", 4, "\n"),
    ],
)
def test_uncertain_edits_reproject(source, offset, key):
    session = ProseSession(source)
    session.selection = Selection(offset, offset)
    assert not session.type_text(key)
    assert session.view == ProseProjection.build(
        session.document.current, rich=session.view.rich
    )


def test_paragraph_enter_join_and_crlf():
    session = ProseSession("Before\r\n\r\nBody")
    session.selection = Selection(11, 11)
    session.type_text("\n")
    assert session.view.rich and session.view.text == "Before\nBody\n"
    session.type_text("New")
    assert session.document.current.source == "Before\r\n\r\nBody\r\n\r\nNew"
    session.selection = Selection(12, 11)
    session.type_text("")
    assert session.document.current.source == "Before\r\n\r\nBodyNew"


def test_unmappable_source_selection_stays_in_source():
    session = ProseSession("**Hello**")
    session.switch(False)
    session.selection = Selection(1, 1)
    with pytest.raises(ValueError):
        session.switch(True)
    assert not session.view.rich and not session.document.can_undo


@pytest.mark.parametrize(
    "body", ["**word**", "_word_", "***word***", "**[[id:a|word]]**"]
)
def test_delete_complete_run_removes_orphan_wrappers(body):
    session = ProseSession("A " + body + " B")
    session.selection = Selection(2, 6)
    session.type_text("")
    assert session.document.current.source == "A  B"
    session.travel()
    assert session.document.current.source == "A " + body + " B"


def test_end_of_heading_starts_new_paragraph():
    session = ProseSession("# Title")
    session.selection = Selection(5, 5)
    session.type_text("\n")
    session.type_text("B")
    assert session.type_text("ody")
    assert session.view == ProseProjection.build(session.document.current)
    assert session.view.runs[-1].level == 0
    assert session.document.current.source == "# Title\n\nBody"


def test_unrelated_autolink_forces_source_without_data_loss():
    session = ProseSession("One\n\nBody")
    session.selection = Selection(8, 8)
    session.type_text(" https://example.org")
    assert not session.view.rich
    assert session.document.current.source == "One\n\nBody https://example.org"
    session.travel()
    assert session.view.rich


def test_user_chosen_source_is_sticky_across_history():
    session = ProseSession("Body")
    session.switch(False)
    session.type_text("**")
    session.travel()
    assert not session.view.rich


@pytest.mark.parametrize("wrapper", ["**{}**", "*{}*", "**[[id:x|{}]]**"])
def test_replacement_at_mark_boundary(wrapper):
    session = ProseSession(wrapper.format("Moon") + " rises")
    session.selection = Selection(4, 0)
    for key in "Sun":
        session.type_text(key)
    assert session.document.current.source == wrapper.format("Sun") + " rises"


def test_paragraph_after_emphasized_link_leaves_all_delimiters():
    session = ProseSession("**[[id:x|Moon]]**")
    session.selection = Selection(4, 4)
    session.type_text("\n")
    session.type_text("New")
    assert session.document.current.source == "**[[id:x|Moon]]**\n\nNew"
    assert session.view.rich
