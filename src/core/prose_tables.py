"""GFM table geometry derived from the profile's parsed rows and source spelling."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.core.markdown_document import Revision
from src.core.markdown_source import original_line_starts

TABLE_TOKENS = {
    f"{kind}_{edge}"
    for kind in ("table", "thead", "tbody", "tr", "th", "td")
    for edge in ("open", "close")
}
ALIGNMENTS = {"left": ":---", "center": ":---:", "right": "---:", "default": "---"}


@dataclass(frozen=True)
class Cell:
    """Stable within one projection, independent of duplicate or empty labels."""

    table: int
    row: int
    column: int
    rows: int
    columns: int
    alignment: str


@dataclass(frozen=True)
class Row:
    """Retain edge pipes, padding and physical line endings for structural edits."""

    prefix: str
    fields: tuple[str, ...]
    suffix: str
    newline: str

    @property
    def raw(self) -> str:
        """Join existing source slices without normalizing the cells."""
        return self.prefix + "|".join(self.fields) + self.suffix

    def position(self, column: int) -> int:
        """Return the editable boundary, including the middle of an empty cell."""
        field = self.fields[column]
        padding = len(field) - len(field.lstrip()) if field.strip() else len(field) // 2
        return (
            len(self.prefix) + sum(len(s) + 1 for s in self.fields[:column]) + padding
        )


def _row(source: str, insertions: list[int]) -> Row:
    raw = source.rstrip("\r\n")
    newline = source[len(raw) :]
    aliases = {pos - index for index, pos in enumerate(insertions)}
    pipes = [
        m.start() for m in re.finditer(r"(?<!\\)\|", raw) if m.start() not in aliases
    ]
    start = 0
    if pipes and not raw[: pipes[0]].strip():
        start = pipes.pop(0) + 1
    end = len(raw)
    if pipes and not raw[pipes[-1] + 1 :].strip():
        end = pipes.pop()
    fields = []
    left = start
    for right in [*pipes, end]:
        fields.append(raw[left:right])
        left = right + 1
    return Row(raw[:start], tuple(fields), raw[end:], newline)


@dataclass(frozen=True)
class Grid:
    """A top-level table. The delimiter line belongs to the columns."""

    start: int
    end: int
    rows: tuple[Row, ...]
    delimiter: Row

    def cells(self, index: int) -> list[tuple[Cell, int]]:
        """Enumerate parsed cells in row order with their raw insertion points."""
        result = []
        width = len(self.delimiter.fields)
        pos = self.start
        for r, row in enumerate(self.rows):
            if r == 1:
                pos += len(self.delimiter.raw) + len(self.delimiter.newline)
            for c, field in enumerate(self.delimiter.fields):
                mark = field.strip()
                align = "default"
                if mark.endswith(":"):
                    align = "center" if mark.startswith(":") else "right"
                elif mark.startswith(":"):
                    align = "left"
                result.append(
                    (
                        Cell(index, r, c, len(self.rows), width, align),
                        pos + row.position(c),
                    )
                )
            pos += len(row.raw) + len(row.newline)
        return result


def grids(revision: Revision) -> list[Grid]:
    """Reject implicit cells or nested containers without unique editable ranges."""
    parsed = revision.parsed
    starts = original_line_starts(revision.source) + [len(revision.source)]
    inserted = parsed.environment["kraken_table_insertions"]
    result = []
    for token in parsed.tokens:
        if token.type != "table_open":
            continue
        if token.level or not token.map:
            raise ValueError("Nested tables require Source")
        first, stop = token.map
        lines = [
            _row(revision.source[starts[i] : starts[i + 1]], inserted.get(i, []))
            for i in range(first, stop)
        ]
        delimiter = lines.pop(1)
        if any(len(row.fields) != len(delimiter.fields) for row in lines):
            raise ValueError("Missing or excess table cells")
        result.append(
            Grid(
                starts[first],
                starts[stop]
                - len((lines[-1] if len(lines) > 1 else delimiter).newline),
                tuple(lines),
                delimiter,
            )
        )
    return result


def mapped_cells(revision: Revision) -> dict[int, tuple[Cell, int]]:
    """Require one source field per parser cell, including empty cells."""
    tokens = [t for t in revision.parsed.tokens if "kraken_table_columns" in t.meta]
    if not tokens:
        return {}
    cells = [item for i, grid in enumerate(grids(revision)) for item in grid.cells(i)]
    return {id(t): item for t, item in zip(tokens, cells, strict=True)}


def cell_literal(
    raw: str, visible: str, *, code: bool = False, partial: bool = False
) -> tuple[int, ...]:
    """Map boundaries through escaped Markdown punctuation and GFM pipes."""
    cuts = [0]
    for char in visible:
        pos = cuts[-1]
        if not code and char == " " and raw.startswith("&#32;", pos):
            cuts.append(pos + 5)
            continue
        if raw.startswith("\\" + char, pos) and (char == "|" or not code):
            pos += 1
        if raw[pos : pos + 1] != char:
            raise ValueError("Unmapped cell character")
        cuts.append(pos + 1)
    if not partial and cuts[-1] != len(raw):
        raise ValueError("Unmapped cell suffix")
    return tuple(cuts)


def escape_cell(text: str) -> str:
    """Keep typed punctuation and edge spaces visible after GFM trimming."""
    escaped = re.sub(r"([\\`*_\[\]<>~|&])", r"\\\1", text)
    if not escaped.strip(" "):
        return "&#32;" * len(escaped)
    left = len(escaped) - len(escaped.lstrip(" "))
    right = len(escaped) - len(escaped.rstrip(" "))
    return "&#32;" * left + escaped.strip(" ") + "&#32;" * right
