"""Table gestures are source transactions, including empty and repeated cells."""

import pytest

from src.core.markdown_document import Selection
from src.core.markdown_prose import ProseProjection
from src.core.prose_session import ProseSession
from src.core.prose_tables import grids

pytestmark = pytest.mark.ci_fast

TABLE = (
    "| **Name** | Role | Note |\r\n"
    "| :---- | ---: | :---: |\r\n"
    "| [[id:a\\|Moon]] | ~~Old~~ | a\\|b |\r\n"
    "| [[id:b|Moon]] | *New* | `x\\|y` |\r\n"
    "| 🌒 |  | [Guide](https://example.org) |"
)


def choose(session, row, column, table=0):
    run = next(
        r
        for r in session.view.runs
        if r.cell and (r.cell.table, r.cell.row, r.cell.column) == (table, row, column)
    )
    session.selection = Selection(run.stop, run.visual)
    return run


def test_mixed_document_prose_edit_keeps_table_byte_exact():
    source = (
        "- List\r\n  - **Item**\r\n\r\n" + TABLE + "\r\n\r\n> Quote\r\n\r\n\r\nAfter"
    )
    session = ProseSession(source)
    assert session.view.rich
    n = len(session.view.text)
    session.selection = Selection(n, n)
    assert session.type_text("word")
    assert session.document.current.source == source + "word"
    assert session.view == ProseProjection.build(session.document.current)
    session.travel()
    assert session.document.current.source == source


@pytest.mark.parametrize(
    ("r", "c", "old", "new"),
    [
        (0, 0, "Name", "Caption"),
        (1, 1, "Old", "Former"),
        (2, 1, "New", "Now"),
        (3, 0, "🌒", "☀"),
        (3, 2, "Guide", "Visit"),
        (2, 2, "x\\|y", "New"),
    ],
)
def test_replacement_preserves_every_other_character(r, c, old, new):
    session = ProseSession(TABLE)
    choose(session, r, c)
    span = session.selection
    session.type_text(new)
    assert session.view.rich and session.document.current.source == TABLE.replace(
        old, new, 1
    )
    session.travel()
    assert session.selection == span and session.document.current.source == TABLE
    session.travel(redo=True)
    assert session.view == ProseProjection.build(session.document.current)


def test_repeated_identity_labels_across_tables_and_source():
    source = TABLE + "\r\n\r\n" + TABLE
    session = ProseSession(source)
    choose(session, 2, 0, 1)
    selection = session.selection
    session.switch(False)
    assert session.selection.position == session.view.text.rindex("Moon")
    session.switch(True)
    assert session.selection == selection
    session.type_text("New")
    assert session.document.current.source == TABLE + "\r\n\r\n" + TABLE.replace(
        "id:b|Moon", "id:b|New"
    )
    assert [link.target for link in session.document.current.parsed.occurrences] == [
        "id:a",
        "id:b",
    ] * 2


@pytest.mark.parametrize("column", [0, 1, 2])
def test_alignment_changes_only_one_delimiter(column):
    session = ProseSession(TABLE)
    choose(session, 2, column)
    session.tables.align("default")
    marker = [":----", "---:", ":---:"][column]
    parts = TABLE.split("\r\n")
    fields = parts[1].split("|")
    fields[column + 1] = fields[column + 1].replace(marker, marker.strip(":"))
    parts[1] = "|".join(fields)
    assert session.document.current.source == "\r\n".join(parts)
    assert all(
        r.cell.alignment == "default"
        for r in session.view.runs
        if r.cell and r.cell.column == column
    )


@pytest.mark.parametrize(
    ("operation", "options", "shape"),
    [
        ("row", {"after": False}, (5, 3)),
        ("row", {}, (5, 3)),
        ("row", {"delete": True}, (3, 3)),
        ("column", {"after": False}, (4, 4)),
        ("column", {}, (4, 4)),
        ("column", {"delete": True}, (4, 2)),
    ],
)
def test_structure_is_single_reversible_edit(operation, options, shape):
    source = "Before\r\n\r\n" + TABLE + "\r\n\r\nAfter"
    session = ProseSession(source)
    choose(session, 1, 1)
    before = session.selection
    getattr(session.tables, operation)(**options)
    edited = session.document.current.source
    cell = session.view.run_at(session.selection.position).cell
    assert (cell.rows, cell.columns) == shape
    assert edited.startswith("Before\r\n\r\n") and edited.endswith("\r\n\r\nAfter")
    assert "\n" not in edited.replace("\r\n", "")
    assert "[[id:b|Moon]]" in edited
    session.travel()
    assert session.document.current.source == source and session.selection == before
    assert not session.document.can_undo
    session.travel(redo=True)
    assert session.document.current.source == edited


def test_promote_header_and_preserve_markers():
    session = ProseSession(TABLE)
    choose(session, 0, 0)
    session.tables.row(delete=True)
    lines = TABLE.split("\r\n")
    assert session.document.current.source == "\r\n".join(
        [lines[2], lines[1], *lines[3:]]
    )
    assert session.view.run_at(session.selection.position).link.target == "id:a"


@pytest.mark.parametrize("column", [0, 1])
@pytest.mark.parametrize("row", [0, 1])
def test_clear_borderless_edge_preserves_grid_and_caret(row, column):
    source = "A | B\n---|---\n**C** | D"
    session = ProseSession(source)
    choose(session, row, column)
    session.type_text("")
    assert session.view.rich
    active = session.view.run_at(session.selection.position)
    assert (active.cell.row, active.cell.column, active.cell.columns) == (
        row,
        column,
        2,
    )
    session.type_text("New")
    assert "New" in session.view.text
    session.travel()
    session.travel()
    assert session.document.current.source == source


def test_borderless_table_narrows_and_last_column_deletes():
    source = "A | B\n---|---:\nC | D"
    session = ProseSession(source)
    choose(session, 1, 0)
    session.tables.column(delete=True)
    assert session.view.rich and grids(session.document.current)[
        0
    ].delimiter.fields == ("---:",)
    session.tables.column(delete=True)
    assert session.document.current.source == ""
    session.travel()
    session.travel()
    assert session.document.current.source == source


def test_insert_fill_empty_cells_and_delete_only_table():
    session = ProseSession("")
    session.tables.insert()
    cell = choose(session, 2, 1)
    assert (cell.cell.rows, cell.cell.columns) == (3, 2)
    session.type_text("Hello\r\nworld | **literal** ")
    assert session.view.rich and "Hello world | **literal** " in session.view.text
    assert "world \\| \\*\\*literal" in session.document.current.source
    session.tables.delete()
    assert session.document.current.source == ""
    session.travel()
    assert session.view.rich and "world" in session.view.text


def test_escaped_character_has_exact_selection_and_deletion():
    session = ProseSession(TABLE)
    run = choose(session, 1, 2)
    session.selection = Selection(run.visual + 1, run.visual + 2)
    span = session.view.to_source(session.selection)
    assert TABLE[span.anchor : span.position] == "\\|"
    session.type_text("")
    assert session.document.current.source == TABLE.replace("a\\|b", "ab")


def test_strike_and_link_are_explicit_commands():
    session = ProseSession("| X |\n| --- |\n| cell |")
    choose(session, 1, 0)
    session.strike()
    assert "~~cell~~" in session.document.current.source
    session.strike()
    session.link("id:entry")
    assert "[[id:entry\\|cell]]" in session.document.current.source
    session.emphasis(bold=True)
    assert session.view.runs[-2].bold
    assert session.document.current.parsed.occurrences[0].target == "id:entry"


@pytest.mark.parametrize(
    "source",
    [
        "| A | B |\n| - | - |\n| one | two | three |",
        "| A | B |\n| - | - |\n| only |",
        "> | A |\n> | - |\n> | one |",
        "<table><tr><td colspan='2'>A</td></tr></table>",
    ],
)
def test_nonrectangular_or_nested_content_stays_exact_source(source):
    session = ProseSession(source)
    assert not session.view.rich
    with pytest.raises(ValueError):
        session.tables.delete()
    assert session.document.current.source == source and not session.document.can_undo
