"""Reversible GFM table operations on original Markdown slices."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from src.core.markdown_document import Replacement, Revision, Selection
from src.core.markdown_prose import ProseProjection
from src.core.prose_tables import ALIGNMENTS, Cell, Grid, Row, grids

if TYPE_CHECKING:
    from src.core.prose_session import ProseSession


def _column(row: Row, index: int, field: str | None) -> Row:
    fields = list(row.fields)
    if field is None:
        fields.pop(index)
    else:
        fields.insert(index, field)
    # Explicit edges keep a single column or an empty outer field unambiguous.
    prefix, suffix = row.prefix, row.suffix
    if not prefix and (len(fields) == 1 or not fields[0].strip()):
        prefix = "|"
    if not suffix and (len(fields) == 1 or not fields[-1].strip()):
        suffix = "|"
    return Row(prefix, tuple(fields), suffix, row.newline)


def _serialize(grid: Grid) -> str:
    lines = [grid.rows[0], grid.delimiter, *grid.rows[1:]]
    newline = next((r.newline for r in lines if r.newline), "\n")
    return "".join(r.raw + (r.newline or newline) for r in lines[:-1]) + lines[-1].raw


class TableCommands:
    """Derive the active cell from the current revision on every gesture."""

    def __init__(self, session: ProseSession) -> None:
        """Share the enclosing prose history and selection."""
        self.session = session

    def _active(self) -> tuple[Cell, Grid]:
        run, _, _ = self.session._range()
        if not run.cell:
            raise ValueError("Choose a Rich table cell")
        return run.cell, grids(self.session.view.revision)[run.cell.table]

    def _apply(
        self,
        edit: Replacement,
        table: int,
        row: int,
        column: int,
        shape: tuple[int, int] | None = None,
    ) -> None:
        # A promoted header can begin with hidden syntax. Locate its first
        # visible character before recording the redo selection.
        base = self.session.view.revision
        source = base.source[: edit.start] + edit.text + base.source[edit.end :]
        candidate = ProseProjection.build(
            Revision(base.number + 1, source, Selection(0, 0))
        )
        for run in candidate.runs:
            cell = run.cell
            if cell and (cell.table, cell.row, cell.column) == (table, row, column):
                if shape and (cell.rows, cell.columns) != shape:
                    break
                self.session._commit(edit, Selection(run.start, run.start))
                return
        raise ValueError("Cannot preserve the requested table shape")

    def _rewrite(self, grid: Grid, cell: Cell, row: int, column: int) -> None:
        edit = Replacement(grid.start, grid.end, _serialize(grid))
        self._apply(
            edit, cell.table, row, column, (len(grid.rows), len(grid.delimiter.fields))
        )

    def clear_cell(self, start: int, end: int) -> bool:
        """Keep the caret in a fully cleared field even with asymmetric padding."""
        cell, grid = self._active()
        row = grid.rows[cell.row]
        field = row.fields[cell.column]
        _, point = grid.cells(cell.table)[cell.row * cell.columns + cell.column]
        if (start, end) != (point, point + len(field.strip())):
            return False
        fields = list(row.fields)
        fields[cell.column] = field.replace(field.strip(), "", 1)
        rows = list(grid.rows)
        rows[cell.row] = Row(
            row.prefix or ("|" if cell.column == 0 else ""),
            tuple(fields),
            row.suffix or ("|" if cell.column == cell.columns - 1 else ""),
            row.newline,
        )
        self._rewrite(replace(grid, rows=tuple(rows)), cell, cell.row, cell.column)
        return True

    def insert(self, markdown: str | None = None) -> None:
        """Insert a header and two rows or paste a complete GFM table."""
        view = self.session.view
        run, a, b = self.session._range()
        if (
            not view.rich
            or run.cell
            or run.block.depth
            or run.block.quote
            or run.link
            or run.wrapper
            or run.level
            or run.bold
            or run.italic
        ):
            raise ValueError("Insert in ordinary prose outside a table")
        source = view.revision.source
        nl = "\r\n" if "\r\n" in source else "\n"
        body = (
            markdown
            if markdown is not None
            else nl.join(("|  |  |", "| --- | --- |", "|  |  |", "|  |  |"))
        )
        left = source[:a]
        right = source[b:]
        if left:
            body = (
                nl * max(0, 2 - (len(left) - len(left.rstrip("\r\n"))) // len(nl))
                + body
            )
        if right:
            body += nl * max(0, 2 - (len(right) - len(right.lstrip("\r\n"))) // len(nl))
        index = sum(g.end <= a for g in grids(view.revision))
        self._apply(Replacement(a, b, body), index, 0, 0)

    def delete(self) -> None:
        """Remove only this table and land in the closest surviving paragraph."""
        _, grid = self._active()
        source = self.session.view.revision.source
        start, end = grid.start, grid.end
        if not source[:start].strip():
            end += len(source[end:]) - len(source[end:].lstrip("\r\n"))
        elif not source[end:].strip():
            start = len(source[:start].rstrip("\r\n"))
        point = len(source[:start].rstrip("\r\n"))
        self.session._commit(Replacement(start, end, ""), Selection(point, point))

    def row(self, *, after: bool = True, delete: bool = False) -> None:
        """Insert beside a row or delete it, promoting the next header if needed."""
        cell, grid = self._active()
        rows = list(grid.rows)
        index = cell.row
        if delete:
            if cell.rows == 1:
                self.delete()
                return
            rows.pop(index)
            index = min(index, len(rows) - 1)
        else:
            index += int(after)
            rows.insert(
                index, Row("|", ("  ",) * cell.columns, "|", grid.rows[0].newline)
            )
        self._rewrite(replace(grid, rows=tuple(rows)), cell, index, cell.column)

    def column(self, *, after: bool = True, delete: bool = False) -> None:
        """Change one column across header, alignment row and body."""
        cell, grid = self._active()
        if delete and cell.columns == 1:
            self.delete()
            return
        index = cell.column + int(after and not delete)
        updated = replace(
            grid,
            rows=tuple(
                _column(row, index, None if delete else "  ") for row in grid.rows
            ),
            delimiter=_column(grid.delimiter, index, None if delete else " --- "),
        )
        self._rewrite(
            updated, cell, cell.row, min(index, len(updated.delimiter.fields) - 1)
        )

    def align(self, alignment: str) -> None:
        """Change just the active delimiter, preserving padding and dash count."""
        if alignment not in ALIGNMENTS:
            raise ValueError("Invalid column alignment")
        cell, grid = self._active()
        old = grid.delimiter.fields[cell.column]
        marker = ALIGNMENTS[alignment].replace("---", "-" * old.count("-"))
        header = grid.rows[0]
        start = (
            grid.start
            + len(header.raw)
            + len(header.newline)
            + grid.delimiter.position(cell.column)
        )
        stop = start + len(old.strip())
        before = self.session.view.to_source(self.session.selection)
        shift = len(marker) - (stop - start) if cell.row else 0
        after = Selection(before.anchor + shift, before.position + shift)

        def verify(view: ProseProjection) -> None:
            target = view.run_at(self.session.selection.position).cell
            if target != replace(cell, alignment=alignment):
                raise ValueError("Invalid column alignment")

        self.session._commit(Replacement(start, stop, marker), after, verify)
