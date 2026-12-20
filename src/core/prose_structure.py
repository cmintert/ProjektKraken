"""Source transactions for list items and quotation lines."""

import re
from dataclasses import dataclass

from src.core.markdown_document import Replacement, Selection
from src.core.markdown_prose import ProseProjection, Run
from src.core.markdown_source import original_line_starts
from src.core.prose_blocks import Block

_ITEM = re.compile(r"( *)([-+*]|[0-9]{1,9}[.)])( +|$)")


@dataclass(frozen=True)
class StructureEdit:
    """One reversible gesture and its expected resulting container."""

    edit: Replacement
    after: Selection
    depth: int
    quote: int

    def validate(self, view: ProseProjection) -> None:
        """Only publish a gesture when the parser recognizes the intended structure."""
        if not view.rich:
            raise ValueError("This structure requires Source")
        span = view.to_visual(self.after)
        block = view.run_at(span.position).block
        if (block.depth, block.quote) != (self.depth, self.quote):
            raise ValueError("The change would alter the surrounding structure")


def _shift(span: Selection, delta: int) -> Selection:
    return Selection(span.anchor + delta, span.position + delta)


def _prefix(raw: str, block: Block) -> str:
    if block.depth:
        match = _ITEM.match(raw)
        if not match or match[2] != block.marker:
            raise ValueError("Unsupported list prefix")
        return match[0]
    if block.quote:
        match = re.match(r" *(?:> ?)+", raw)
        if not match or match[0].count(">") != block.quote:
            raise ValueError("Use Source for lazy quotation lines")
        return match[0]
    return ""


def _row(view: ProseProjection, span: Selection) -> tuple[Run, int, str, str]:
    run = view.run_at(span.position)
    if not view.rich or run.block.continuation or (run.block.depth and run.block.quote):
        raise ValueError("Choose a simple list item or quotation line")
    source = view.revision.source
    pos = view.to_source(span).position
    start = max(source.rfind("\n", 0, pos), source.rfind("\r", 0, pos)) + 1
    raw = re.split(r"[\r\n]", source[start:], maxsplit=1)[0]
    if not start <= view.to_source(span).anchor <= start + len(raw):
        raise ValueError("Choose one line")
    return run, start, raw, _prefix(raw, run.block)


def change_block(view: ProseProjection, span: Selection, marker: str) -> StructureEdit:
    """Set one top-level block to body, quotation, bullet or numbered item."""
    run, start, _, old = _row(view, span)
    if marker not in ("", ">", "-", "+", "*") and not re.fullmatch(
        r"[0-9]{1,9}[.)]", marker
    ):
        raise ValueError("Invalid block marker")
    if run.block.depth > 1 or run.block.quote > 1 or run.level:
        raise ValueError("Promote the item or remove its heading first")
    if run.block.depth and any(
        run.block.first < r.block.first < run.block.limit for r in view.runs
    ):
        raise ValueError("Move child items before changing the parent marker")
    prefix = marker + " " if marker else ""
    edit = Replacement(start, start + len(old), prefix)
    after = _shift(view.to_source(span), len(prefix) - len(old))
    return StructureEdit(edit, after, int(marker not in ("", ">")), int(marker == ">"))


def _new_line(source: str, point: int) -> str:
    match = re.search(r"\r\n|\n|\r", source[point:]) or re.search(r"\r\n|\n|\r", source)
    return match[0] if match else "\n"


def leave_block(view: ProseProjection, span: Selection) -> StructureEdit:
    """Remove one marker and keep body text separate from adjacent containers."""
    run, start, raw, prefix = _row(view, span)
    block = run.block
    if block.depth > 1:
        return nest_item(view, span, outdent=True)
    if block.quote > 1:
        shorter = prefix[: prefix.rfind(">")]
        return StructureEdit(
            Replacement(start, start + len(prefix), shorter),
            _shift(view.to_source(span), len(shorter) - len(prefix)),
            0,
            block.quote - 1,
        )
    source = view.revision.source
    newline = _new_line(source, start)
    before = source[:start]
    after = source[start + len(raw) :]
    # A single break makes the following line a lazy continuation. A blank
    # body paragraph needs a paragraph separator on both sides.
    left = newline if before and not before.endswith(newline * 2) else ""
    empty = not raw[len(prefix) :].strip()
    stop = start + (len(raw) if empty else len(prefix))
    # One editable line between blocks needs three breaks. Typing into it
    # supplies the second separator on the right when the paragraph is filled.
    if empty and before and after.startswith(newline * 2):
        stop += len(newline)
    point = start + len(left)
    caret = (
        Selection(point, point)
        if empty
        else _shift(view.to_source(span), len(left) - len(prefix))
    )
    return StructureEdit(Replacement(start, stop, left), caret, 0, 0)


def _split_quoted_task(
    view: ProseProjection, span: Selection, run: Run
) -> StructureEdit:
    source = view.revision.source
    pos = view.to_source(span).position
    start = source.rfind("\n", 0, pos) + 1
    line = source[start:].split("\n", 1)[0].rstrip("\r")
    match = re.fullmatch(r"( *> *)([-*+] +)\[[ xX]\] *(.*)", line)
    if not match or pos != start + len(line) or run.block.depth != 1:
        raise ValueError("Continue a quoted task at the end of its line")
    if not match[3]:
        point = start + len(match[1])
        return StructureEdit(Replacement(point, pos, ""), Selection(point, point), 0, 1)
    insert = _new_line(source, pos) + match[1] + match[2] + "[ ] "
    point = pos + len(insert)
    return StructureEdit(Replacement(pos, pos, insert), Selection(point, point), 1, 1)


def split_block(view: ProseProjection, span: Selection) -> StructureEdit:
    """Continue an item or quote. Enter on an empty row exits one level."""
    active = view.run_at(span.position)
    if active.block.depth and active.block.quote:
        return _split_quoted_task(view, span, active)
    run, start, raw, prefix = _row(view, span)
    block = run.block
    source = view.revision.source
    newline = _new_line(source, start)
    if not raw[len(prefix) :].strip():
        return leave_block(view, span)
    point = view.to_source(span).position
    if view.text[span.position : span.position + 1] in ("", "\n"):
        point = start + len(raw)
    elif run.bold or run.italic or run.wrapper or run.link:
        raise ValueError("Split outside formatted text")
    if block.depth and block.limit > block.first + 1:
        starts = original_line_starts(source)
        stop = starts[block.limit] if block.limit < len(starts) else len(source)
        if source[start + len(raw) : stop].strip():
            raise ValueError("Split after the final child or continuation")
    if block.number is not None:
        prefix = prefix.replace(
            block.marker, str(block.number + 1) + block.marker[-1], 1
        )
    if block.depth and re.match(r"\[[ xX]\](?: |$)", raw[len(prefix) :]):
        if not raw[len(prefix) + 3 :].strip():
            leave = leave_block(view, span)
            return StructureEdit(
                Replacement(start, start + len(raw), leave.edit.text),
                Selection(start + len(leave.edit.text), start + len(leave.edit.text)),
                0,
                0,
            )
        prefix += "[ ] "
    insert = newline + prefix
    caret = point + len(insert)
    return StructureEdit(
        Replacement(point, point, insert),
        Selection(caret, caret),
        block.depth,
        block.quote,
    )


def _indent_width(view: ProseProjection, block: Block, outdent: bool) -> int:
    source = view.revision.source
    starts = original_line_starts(source)
    for run in reversed(view.runs):
        other = run.block
        if other.first >= block.first or other.first < 0 or other.continuation:
            continue
        if outdent:
            if other.depth != block.depth - 1 or other.limit <= block.first:
                continue
        elif other.group != block.group:
            continue
        prefix = _prefix(source[starts[other.first] :].split("\n", 1)[0], other)
        return len(prefix.lstrip(" "))
    raise ValueError("Choose an item with a preceding sibling or parent")


def _separator(view: ProseProjection, block: Block, start: int) -> str:
    """Non-1 ordered markers cannot interrupt a paragraph in CommonMark."""
    if block.number is None or int(block.marker[:-1]) == 1:
        return ""
    source = view.revision.source
    starts = original_line_starts(source)
    if not source[starts[block.first - 1] : start].strip():
        return ""
    previous = next((r for r in reversed(view.runs) if r.end < start), None)
    if previous and previous.block.depth > block.depth:
        return ""
    return _new_line(source, start)


def nest_item(
    view: ProseProjection, span: Selection, *, outdent: bool
) -> StructureEdit:
    """Move a complete item subtree, preserving every authored line ending."""
    run, start, _, _ = _row(view, span)
    block = run.block
    if not block.depth or (outdent and block.depth == 1):
        raise ValueError("Cannot change nesting here")
    if outdent and any(
        r.block.group == block.group and r.block.first > block.first for r in view.runs
    ):
        raise ValueError("Promote later siblings first to avoid changing their parent")
    source = view.revision.source
    starts = original_line_starts(source)
    stop = starts[block.limit] if block.limit < len(starts) else len(source)
    width = _indent_width(view, block, outdent)
    rows = source[start:stop].splitlines(keepends=True)
    for i, row in enumerate(rows):
        if not row.strip():
            continue
        if outdent and not row.startswith(" " * width):
            raise ValueError("Mixed indentation requires Source")
        rows[i] = row[width:] if outdent else " " * width + row
    direction = -1 if outdent else 1
    separator = "" if outdent else _separator(view, block, start)
    return StructureEdit(
        Replacement(start, stop, separator + "".join(rows)),
        _shift(view.to_source(span), direction * width + len(separator)),
        block.depth + direction,
        0,
    )
