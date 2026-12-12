"""Editable structures must retain authored identities, syntax and direction."""

import pytest

from src.core.markdown_document import Selection
from src.core.markdown_prose import ProseProjection
from src.core.prose_session import ProseSession

pytestmark = pytest.mark.ci_fast


def select(session, word):
    a = session.view.text.rindex(word)
    session.selection = Selection(a + len(word), a)


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("- item", "item"),
        ("> quote", "quote"),
        ("`code`", "code"),
        ("[a](https://example.com)", "a"),
    ],
)
def test_phase_two_fallback_now_edits_in_rich(source, text):
    session = ProseSession(source)
    assert session.view.rich and session.view.text == text
    session.type_text("new ")
    assert session.document.current.source == source.replace(text, "new " + text, 1)
    session.travel()
    assert session.document.current.source == source


@pytest.mark.parametrize("marker", ["-", "*", "+", "3.", "5)", ">"])
def test_set_replace_remove_and_undo_block_marker(marker):
    original = "Before\r\n\r\n\r\n**Moon**\r\n\r\nAfter"
    session = ProseSession(original)
    select(session, "Moon")
    span = session.selection
    session.set_block(marker)
    assert session.document.current.source == original.replace(
        "**Moon**", marker + " **Moon**"
    )
    assert session.view.rich and session.selection == span
    session.set_block("")
    assert session.document.current.source == original
    session.travel()
    assert session.selection == span
    session.travel()
    assert session.document.current.source == original and session.selection == span


@pytest.mark.parametrize(
    ("marker", "following"),
    [("-", "-"), ("+", "+"), ("9)", "10)"), ("0.", "1."), (">", ">")],
)
def test_enter_continue_exit_and_replay(marker, following):
    source = f"Before\r\n\r\n{marker} **[[id:1|Moon]]**"
    session = ProseSession(source)
    n = len(session.view.text)
    session.selection = Selection(n, n)
    session.type_text("\n")
    assert session.document.current.source == source + "\r\n" + following + " "
    assert session.view.rich and session.view.text.endswith("Moon\n")
    session.type_text("\n")
    session.type_text("Next")
    assert session.document.current.source == source + "\r\n\r\nNext"
    assert session.view.rich and session.view.runs[-1].block.depth == 0
    for _ in range(3):
        session.travel()
    assert session.document.current.source == source and session.selection == Selection(
        n, n
    )
    for _ in range(3):
        session.travel(redo=True)
    assert session.document.current.source.endswith("\r\n\r\nNext")


def test_split_item_midword_keeps_later_marker_spelling():
    session = ProseSession("4. RedMoon\n1. Green")
    session.selection = Selection(3, 3)
    session.type_text("\n")
    assert session.document.current.source == "4. Red\n5. Moon\n1. Green"
    assert [r.block.number for r in session.view.runs] == [4, 5, 6]
    assert session.selection == Selection(4, 4)


def test_subtree_reindent_preserves_continuations_and_link_identity():
    source = "10) First\r\n11) Second\r\n    continuation\r\n    - [[id:x|Third]]\r\n12) Last"
    session = ProseSession(source)
    select(session, "Second")
    session.indent()
    assert session.document.current.source == (
        "10) First\r\n\r\n    11) Second\r\n        continuation\r\n        - [[id:x|Third]]\r\n12) Last"
    )
    assert [r.block.depth for r in session.view.runs] == [1, 2, 2, 3, 1]
    assert session.view.runs[2].block.continuation
    session.indent(outdent=True)
    assert session.document.current.source == source.replace(
        "First\r\n", "First\r\n\r\n"
    )
    assert session.document.current.parsed.occurrences[0].target == "id:x"
    session.travel()
    session.travel()
    assert session.document.current.source == source


def test_empty_nested_item_promotes_then_exits():
    session = ProseSession("- Parent\n  - Child\n  - ")
    end = len(session.view.text)
    session.selection = Selection(end, end)
    session.type_text("\n")
    assert session.document.current.source == "- Parent\n  - Child\n- "
    session.type_text("\n")
    assert session.document.current.source == "- Parent\n  - Child\n\n"


def test_nested_quote_and_literal_code_and_duplicate_labels():
    source = (
        "> Moon\n> > `[[Moon]]`\n\n- **[[id:x|Moon]]**\n  - [Moon](https://example.org)"
    )
    session = ProseSession(source)
    assert session.view.rich and [r.block.quote for r in session.view.runs] == [
        1,
        2,
        0,
        0,
    ]
    assert session.view.text == "Moon\n[[Moon]]\nMoon\nMoon"
    select(session, "Moon")
    span = session.selection
    session.switch(False)
    assert session.selection.position == source.rindex("Moon")
    session.switch(True)
    assert session.selection == span
    session.type_text("Luna")
    assert session.document.current.source == source.replace("[Moon](", "[Luna](")
    assert [x.target for x in session.document.current.parsed.occurrences] == ["id:x"]


def test_links_keep_nested_parentheses_and_title_on_label_edit():
    source = '[[id:a|Same]] [Same](https://example.org/a_(b) "A title")'
    session = ProseSession(source)
    select(session, "Same")
    session.type_text("Other")
    assert session.document.current.source == source.replace("[Same]", "[Other]")
    assert session.view.runs[-1].wrapper.href == "https://example.org/a_(b)"
    session.travel()
    assert session.document.current.source == source


def test_ordinary_link_creation_update_unlink_and_undo():
    session = ProseSession("Read a page")
    select(session, "a page")
    session.ordinary_link("https://example.org")
    session.ordinary_link("https://example.org/a_(b)")
    assert (
        session.document.current.source == "Read [a page](<https://example.org/a_(b)>)"
    )
    session.ordinary_link(None)
    assert session.document.current.source == "Read a page"
    session.travel()
    assert session.view.runs[-1].wrapper.href == "https://example.org/a_(b)"


@pytest.mark.parametrize(
    "href",
    [
        "javascript:alert(1)",
        "file:///tmp/x",
        "id:x",
        "//example.org",
        "https://bad host",
    ],
)
def test_rejected_link_does_not_change_source_or_history(href):
    session = ProseSession("Read")
    select(session, "Read")
    with pytest.raises(ValueError):
        session.ordinary_link(href)
    assert not session.document.can_undo and session.document.current.source == "Read"


def test_code_select_replace_backticks_and_strip():
    session = ProseSession("Value x")
    select(session, "x")
    session.inline_code()
    assert session.document.current.source == "Value `x`"
    session.type_text("a`b")
    assert session.document.current.source == "Value ``a`b``"
    select(session, "a`b")
    session.inline_code()
    assert session.document.current.source == "Value a`b"


def test_code_wikilink_stays_literal_and_cannot_be_activated_by_removal():
    session = ProseSession("`[[Moon]]`")
    assert not session.document.current.parsed.occurrences
    select(session, "[[Moon]]")
    with pytest.raises(ValueError):
        session.inline_code()
    assert not session.document.can_undo


def test_typing_before_structures_matches_fresh_parser():
    session = ProseSession(
        "Start\n\n- **Text**\n  - [A](https://example.org)\n\n> [[id:1|B]] `C`"
    )
    assert session.view.rich
    session.selection = Selection(2, 2)
    assert session.type_text("abc")
    assert session.view == ProseProjection.build(session.document.current)


def test_illegal_first_item_indent_preserves_history():
    session = ProseSession("- First\n- Second")
    with pytest.raises(ValueError):
        session.indent()
    assert not session.document.can_undo


def test_destination_change_preserves_title_spacing_and_angle_brackets():
    source = '[Label](  <https://example.org/a_(b)>   "Title" )'
    session = ProseSession(source)
    select(session, "Label")
    session.ordinary_link("https://example.org/new")
    assert session.document.current.source == source.replace("a_(b)", "new")
    session.travel()
    assert session.document.current.source == source


def test_cannot_orphan_children_or_reparent_unselected_siblings():
    session = ProseSession("- Parent\n  - First\n  - Last")
    with pytest.raises(ValueError):
        session.set_block("")
    select(session, "First")
    with pytest.raises(ValueError):
        session.indent(outdent=True)
    assert not session.document.can_undo


def test_quote_line_enter_under_nested_quote():
    session = ProseSession("> > First")
    session.selection = Selection(5, 5)
    session.type_text("\n")
    assert session.document.current.source == "> > First\n> > "
    session.type_text("\n")
    assert session.document.current.source == "> > First\n> "
    assert session.view.runs[-1].block.quote == 1


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("- item", "item"),
        ("1. item", "item"),
        ("> body", "body"),
        ("`code`", "code"),
        ("[Guide](#anchor)", "Guide"),
        ("[Guide](https://example.org)", "Guide"),
        ("- [[id:a|Moon]]", "Moon"),
    ],
)
def test_typed_markup_preserves_terminal_caret(source, text):
    session = ProseSession("")
    for key in source:
        session.type_text(key)
    assert session.view.rich and session.view.text == text
    assert session.selection == Selection(len(text), len(text))
    session.type_text(" ")
    assert session.document.current.source == source + " "


def test_closing_link_in_explicit_source_keeps_source_view():
    session = ProseSession("Text ")
    session.switch(False)
    session.selection = Selection(5, 5)
    for key in "[Guide](https://example.org)":
        session.type_text(key)
    assert (
        not session.view.rich
        and session.view.text == "Text [Guide](https://example.org)"
    )
