"""Verify that extraction and rewriting follow rendered Markdown WikiLinks."""

import re
from html import unescape

import pytest

from src.core.markdown_content import (
    RenderTarget,
    extract_wikilinks,
    parse_content,
    render_content,
    rewrite_wikilinks_in_source,
)
from src.services.text_parser import WikiLinkParser

pytestmark = pytest.mark.ci_fast


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "😀 [[Aldric]] and `[[Code]]` and \\[[Escaped]]\r\n"
            "\r\n```md\r\n[[Fence]]\r\n```\r\n"
            "\r\n    [[Indent]]\r\n"
            "\r\n<span title='[[Attribute]]'><code>[[HTML]]</code></span> "
            "[Example](https://example.com/[[Destination]]) "
            "![alt [[Image]]](https://example.com/picture.png) [[Last]]",
            [("[[Aldric]]", "Aldric", False), ("[[Last]]", "Last", False)],
        ),
        (
            "| A | B |\r\n|---|---|\r\n"
            "| 😀 [[Aldric\\|the ruler]] | [[Aldric|the ruler]] | [[Excess]] |",
            [
                ("[[Aldric\\|the ruler]]", "Aldric", True),
                ("[[Aldric|the ruler]]", "Aldric", True),
            ],
        ),
        (
            "> | A | B |\n> |---|---|\n> | [[Twin\\|one]] | [[Twin\\|one]] |",
            [
                ("[[Twin\\|one]]", "Twin", True),
                ("[[Twin\\|one]]", "Twin", True),
            ],
        ),
        (
            "- > # Heading [[A &amp; B]] #\r  > Paragraph [[Y]][[Y]]\n\n"
            "Term [[T]]\n: [[Definition]]",
            [
                ("[[A &amp; B]]", "A & B", False),
                ("[[Y]]", "Y", False),
                ("[[Y]]", "Y", False),
                ("[[T]]", "T", False),
                ("[[Definition]]", "Definition", False),
            ],
        ),
        (
            "Ref[^2] then [^1], inline ^[see [[Inline]]].\n\n"
            "[^1]: [[First]]\n\n[^2]: [[Second]]\n\n[^unused]: [[Unused]]",
            [
                ("[[Inline]]", "Inline", False),
                ("[[First]]", "First", False),
                ("[[Second]]", "Second", False),
            ],
        ),
        (
            "![alt [[Image]] ^[see [[Footnote]]]](https://example.com/picture.png)",
            [("[[Footnote]]", "Footnote", False)],
        ),
    ],
)
def test_source_spans_and_rewrites_agree_with_rendering(source, expected):
    remaining = 0
    expected_spans = []
    for raw, _target, _in_table in expected:
        start = source.index(raw, remaining)
        remaining = start + len(raw)
        expected_spans.append((start, remaining))

    occurrences = extract_wikilinks(source)
    assert [item.span for item in occurrences] == expected_spans
    assert [
        (source[slice(*item.span)], item.target, item.in_table) for item in occurrences
    ] == expected

    rendered = render_content(parse_content(source), RenderTarget.PUBLISHED)
    targets = re.findall(r'data-target="([^"]+)"', rendered)
    assert sorted(map(unescape, targets)) == sorted(item[1] for item in expected)

    rewritten = source
    for start, end in reversed(expected_spans):
        rewritten = rewritten[:start] + "REPLACED" + rewritten[end:]
    assert rewrite_wikilinks_in_source(source, lambda *_: "REPLACED") == rewritten
    assert rewrite_wikilinks_in_source(source, lambda *_: None) == source


def test_link_candidates_keep_source_and_decoded_label():
    source = "😀 [[A &amp; B| the &amp; title ]] [[A &amp; B]]"
    labeled, plain = WikiLinkParser.extract_semantic_links(source)
    assert labeled.name == plain.name == "A & B"
    assert labeled.modifier == " the & title "
    assert plain.modifier is None
    assert labeled.raw_text == "[[A &amp; B| the &amp; title ]]"
    assert labeled.span == (2, 33)


def test_historical_extractor_preserves_the_migration_grammar():
    source = "`[[Old literal example]]`"
    assert WikiLinkParser.extract_semantic_links(source) == []
    assert WikiLinkParser.extract_links(source)[0].name == "Old literal example"
