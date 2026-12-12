"""Project rendered Markdown inline positions back to authored source."""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from markdown_it.rules_block import StateBlock
from markdown_it.rules_block.table import getLine, table
from markdown_it.rules_core import StateCore
from markdown_it.rules_inline import StateInline
from markdown_it.rules_inline.link import link
from markdown_it.token import Token


@dataclass(frozen=True)
class WikiLinkOccurrence:
    """A rendered WikiLink and its half-open span in the original Python string."""

    target: str
    label: str
    explicit_label: bool
    in_table: bool
    span: tuple[int, int]


def original_line_starts(source: str) -> list[int]:
    """Use the same physical lines as Markdown normalization."""
    return [0, *(match.end() for match in re.finditer(r"\r\n|\r|\n", source))]


def _strip_positions(content: str, positions: list[int]) -> list[int]:
    return positions[len(content) - len(content.lstrip()) : len(content.rstrip())]


def _table_columns(row: str, column: int) -> list[list[int]]:
    """Mirror markdown-it's escapedSplit and trim while recording source columns."""
    cells: list[list[int]] = []
    characters: list[str] = []
    positions: list[int] = []
    for index, character in enumerate(row):
        if character == "|" and index > 0 and row[index - 1] == "\\":
            characters.pop()
            positions.pop()
        elif character == "|":
            cells.append(_strip_positions("".join(characters), positions))
            characters, positions = [], []
            continue
        characters.append(character)
        positions.append(column + index)
    cells.append(_strip_positions("".join(characters), positions))
    # escapedSplit drops the empty edge cells produced by enclosing delimiters.
    if row.startswith("|"):
        cells.pop(0)
    if row.endswith("|") and not row.endswith("\\|"):
        cells.pop()
    return cells


def table_with_source(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """Retain the source columns of the cells emitted by the GFM table rule."""
    first_token = len(state.tokens)
    matched = table(state, start, end, silent)
    if not matched or silent or "kraken_source_positions" not in state.env:
        return matched
    cells: list[list[int]] = []
    next_cell = 0
    for token in state.tokens[first_token:]:
        if token.type == "tr_open" and token.map is not None:
            line = token.map[0]
            row = getLine(state, line)
            column = (
                state.tShift[line]
                + state.bMarks[line]
                - state.src.rfind("\n", 0, state.bMarks[line])
                - 1
            )
            cells = _table_columns(row.strip(), column + len(row) - len(row.lstrip()))
            next_cell = 0
        elif token.type == "inline":
            token.meta["kraken_table_columns"] = (
                cells[next_cell] if next_cell < len(cells) else []
            )
            next_cell += 1
    return matched


def link_with_source(state: StateInline, silent: bool) -> bool:
    """Retain the destination boundary computed by markdown-it, including titles."""
    matched = link(state, silent)
    if matched and not silent:
        state.tokens[-1].meta["kraken_link_end"] = state.pos
    return matched


def with_label_source(
    rule: Callable[[StateInline, bool], bool],
) -> Callable[[StateInline, bool], bool]:
    """Track the source of a subparse after an image or inline footnote opener."""

    def parse(state: StateInline, silent: bool) -> bool:
        start = state.pos
        matched = rule(state, silent)
        if matched and not silent:
            state.tokens[-1].meta["kraken_label_start"] = start + 2
        return matched

    return parse


class _SourcePositions:
    def __init__(self, state: StateCore) -> None:
        self.lines = state.src.split("\n")
        self.line_starts: list[int] = state.env["kraken_source_positions"]
        self.insertions: dict[int, list[int]] = state.env["kraken_table_insertions"]

    def _offset(self, line: int, column: int) -> int:
        return (
            self.line_starts[line]
            + column
            - bisect_left(self.insertions.get(line, []), column)
        )

    def inline(self, token: Token, first_line: int) -> list[int]:
        if "kraken_table_columns" in token.meta:
            return [
                self._offset(first_line, column)
                for column in token.meta["kraken_table_columns"]
            ]
        offsets = []
        for line, content in enumerate(token.content.split("\n"), first_line):
            # Block rules strip container markers and can expand an indentation
            # tab into synthetic spaces. The remaining text is an exact slice.
            visible = content.lstrip(" \t")
            column = self.lines[line].rfind(visible)
            if column < 0:
                raise ValueError(
                    f"Cannot locate Markdown inline content on line {line + 1}"
                )
            offsets.extend([-1] * (len(content) - len(visible)))
            offsets.extend(
                self._offset(line, column + index) for index in range(len(visible))
            )
            offsets.append(-1)  # Normalized line break, outside WikiLink spans.
        return offsets


def _locate_inline(
    children: list[Token],
    offsets: list[int],
    footnotes: dict[int, dict[str, Any]],
    in_table: bool,
    *,
    render_links: bool = True,
) -> None:
    for child in children:
        if child.type == "kraken_wikilink" and render_links:
            start = offsets[child.meta["start"]]
            end = offsets[child.meta["end"] - 1] + 1
            child.meta["kraken_occurrence"] = WikiLinkOccurrence(
                child.meta["target"],
                child.content,
                child.meta["explicit_label"],
                in_table,
                (start, end),
            )
        elif "kraken_label_start" in child.meta:
            start = child.meta["kraken_label_start"]
            if child.type == "image":
                # The renderer flattens alt text but its footnotes still render.
                _locate_inline(
                    child.children or [],
                    offsets[start : start + len(child.content)],
                    footnotes,
                    in_table,
                    render_links=False,
                )
            else:
                note = footnotes[child.meta["id"]]
                _locate_inline(
                    note["tokens"],
                    offsets[start : start + len(note["content"])],
                    footnotes,
                    in_table,
                )


def locate_wikilinks(state: StateCore) -> None:
    """Locate inline tokens before footnotes move to their rendered positions."""
    if "kraken_source_positions" not in state.env:
        return
    source = _SourcePositions(state)
    footnotes = state.env.get("footnotes", {}).get("list", {})
    for token in state.tokens:
        if token.type != "inline" or token.map is None or not token.children:
            continue
        track_inline = state.env.get("kraken_inline_offsets")
        if not track_inline and not any(
            child.type == "kraken_wikilink" or "kraken_label_start" in child.meta
            for child in token.children
        ):
            continue
        offsets = source.inline(token, token.map[0])
        if track_inline:
            # One entry per raw inline character. Synthetic whitespace and
            # normalized breaks have no unique authored character.
            token.meta["kraken_offsets"] = tuple(
                None if i < 0 else i for i in offsets[: len(token.content)]
            )
        _locate_inline(
            token.children,
            offsets,
            footnotes,
            "kraken_table_columns" in token.meta,
        )
