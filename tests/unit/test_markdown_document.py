"""Source transactions, Unicode positions and parser provenance."""

import random
from unittest.mock import patch

import pytest

from src.core.markdown_content import (
    RenderTarget,
    extract_wikilinks,
    parse_content,
    render_content,
)
from src.core.markdown_document import (
    MarkdownDocument,
    Replacement,
    Selection,
    Utf16Offsets,
)

pytestmark = pytest.mark.ci_fast

ZERO = Selection(0, 0)


def apply(doc, *edits, before=ZERO, after=ZERO):
    return doc.apply(doc.current, edits, before=before, after=after)


def test_format_as_one_transaction_and_restore_reverse_selection():
    source = "🌒 **Water**\r\n\r\n\r\n| X |\r\n| --- |\r\n| Water |  \r\n"
    doc = MarkdownDocument(source)
    original = doc.current
    result = apply(
        doc,
        Replacement(4, 4, "*"),
        Replacement(9, 9, "*"),
        before=Selection(9, 4),
        after=Selection(10, 5),
    )
    assert result.source == source.replace("**Water**", "***Water***")
    assert original.source == source
    undo = doc.undo(result)
    assert undo.source == source and undo.selection == Selection(9, 4)
    assert not doc.can_undo and doc.can_redo
    redo = doc.redo(undo)
    assert redo.number == 3 and redo.source == result.source
    assert redo.selection == Selection(10, 5)


def test_aba_foreign_and_stale_history_are_rejected():
    doc = MarkdownDocument("a")
    old = doc.current
    new = apply(doc, Replacement(0, 1, "b"))
    restored = doc.undo(new)
    for wrong in [old, new, MarkdownDocument("a").current]:
        with pytest.raises(ValueError):
            doc.apply(wrong, (), before=ZERO, after=ZERO)
        with pytest.raises(ValueError):
            doc.undo(wrong)
        with pytest.raises(ValueError):
            doc.redo(wrong)
    assert doc.current is restored and doc.can_redo


@pytest.mark.parametrize(
    "edits,before,after",
    [
        ((Replacement(0, 1, "x"), Replacement(0, 2, "y")), ZERO, ZERO),
        ((Replacement(2, 2, "x"), Replacement(1, 1, "y")), ZERO, ZERO),
        ((Replacement(1, 0, "x"),), ZERO, ZERO),
        ((Replacement(-1, 0, "x"),), ZERO, ZERO),
        ((Replacement(1, 3, "x"),), ZERO, ZERO),
        ((Replacement(0, 2, ""),), ZERO, Selection(1, 0)),
        ((Replacement(0, 0, "x"),), Selection(0, 3), ZERO),
    ],
)
def test_rejection_is_atomic(edits, before, after):
    doc = MarkdownDocument("ab")
    base = doc.undo(apply(doc, Replacement(0, 1, "c")))
    with pytest.raises(ValueError):
        doc.apply(base, edits, before=before, after=after)
    assert doc.current is base and doc.can_redo and not doc.can_undo
    assert doc.redo(base).source == "cb"


def test_limit_and_noop_preserve_redo_until_real_branch():
    doc = MarkdownDocument("", history_limit=1)
    assert doc.undo(doc.current) is doc.current
    apply(doc, Replacement(0, 0, "A"))
    apply(doc, Replacement(1, 1, "B"))
    base = doc.undo(doc.current)
    assert base.source == "A" and not doc.can_undo
    assert apply(doc, Replacement(0, 1, "A")) is base and doc.can_redo
    apply(doc, Replacement(0, 1, "C"))
    assert not doc.can_redo and doc.redo(doc.current) is doc.current
    with pytest.raises(ValueError):
        MarkdownDocument("", history_limit=0)


def test_many_adjacent_and_empty_edits_against_reverse_slice_oracle():
    rng = random.Random(199)
    doc = MarkdownDocument("🌒A\r\n**x** [[id:a|A]]")
    expected = [doc.current.source]
    for _ in range(100):
        value = expected[-1]
        points = sorted(rng.choices(range(len(value) + 1), k=8))
        edits = [
            Replacement(a, b, rng.choice(["", "*", "🌒", "ab", "\r\n"]))
            for a, b in zip(points[::2], points[1::2], strict=True)
        ]
        for edit in reversed(edits):
            value = value[: edit.start] + edit.text + value[edit.end :]
        assert apply(doc, *edits).source == value
        if value != expected[-1]:
            expected.append(value)
    for value in reversed(expected[:-1]):
        assert doc.undo(doc.current).source == value
    for value in expected[1:]:
        assert doc.redo(doc.current).source == value


def test_utf16_boundaries_and_split_surrogates():
    source = "🌒🌒e\u0301\r\n👩‍💻"
    offsets = Utf16Offsets(source)
    valid = set()
    for i in range(len(source) + 1):
        units = len(source[:i].encode("utf-16-le")) // 2
        valid.add(units)
        assert offsets.to_utf16(i) == units
        assert offsets.from_utf16(units) == i
    for invalid in set(range(-1, max(valid) + 2)) - valid:
        with pytest.raises(ValueError):
            offsets.from_utf16(invalid)
    with pytest.raises(ValueError):
        offsets.to_utf16(len(source) + 1)


def test_lazy_parse_cache_and_distant_syntax_change():
    source = "# Notes\n\n[[A]]\n\n[[B]]"
    with patch(
        "src.core.markdown_document.parse_content", wraps=parse_content
    ) as parser:
        doc = MarkdownDocument(source)
        old = doc.current
        assert old.offsets is old.offsets
        parser.assert_not_called()
        assert len(old.parsed.occurrences) == 2 and old.parsed is old.parsed
        new = apply(doc, Replacement(0, 0, "```\n"))
        assert parser.call_count == 1
        assert new.parsed.occurrences == ()
        assert parser.call_count == 2
        assert doc.undo(new).parsed.occurrences == old.parsed.occurrences


@pytest.mark.parametrize(
    "source",
    [
        "A\r\n\r\n- Water\r\n  - **Water**\r\n  - [[id:1|Water]]",
        "| X | Y |\n| --- | --- |\n| [[id:2\\|A]] | [[id:3|B]] |",
        "Quote[^q]\n\n[^q]: [[A]] and [[B]]",
        "> Quote 🌒\n> next\n\n`[[literal]]`",
        "![alt](image.png) and [label](https://example.org)",
    ],
)
def test_position_aware_parse_matches_public_profile(source):
    tracked = MarkdownDocument(source).current.parsed
    normal = parse_content(source)
    assert tracked.occurrences == tuple(extract_wikilinks(source))
    assert tracked.source_reasons == normal.source_reasons
    for target in RenderTarget:
        assert render_content(tracked, target) == render_content(normal, target)


def test_repeated_text_table_escapes_and_invalid_provenance():
    source = "Water\r\n\r\n| X | Y |\r\n| --- | --- |\r\n| Water | a\\|b |"
    parsed = MarkdownDocument(source).current.parsed
    tokens = [t for t in parsed.tokens if t.type == "inline"]
    first, second, escaped = tokens[0], tokens[-2], tokens[-1]
    assert parsed.inline_range(first, 0, 5) == (0, 5)
    assert parsed.inline_range(second, 0, 5)[0] == source.rindex("Water")
    assert parsed.inline_range(escaped, 2, 3)[0] == source.rindex("b")
    with pytest.raises(ValueError):
        parsed.inline_range(escaped, 0, 3)
    with pytest.raises(ValueError):
        MarkdownDocument(source).current.parsed.inline_range(first, 0, 5)
    with pytest.raises(ValueError):
        parsed.inline_range(first, 0, 0)
    with pytest.raises(ValueError):
        _ = parse_content(source).occurrences
