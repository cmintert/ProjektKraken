"""Transfer complete Markdown constructs across visual selection boundaries."""

from src.core.markdown_document import Revision, Selection, Utf16Offsets
from src.core.markdown_prose import ProseProjection, Run


def native_edit(
    view: ProseProjection, new: str, position: int, removed: int, added: int
) -> tuple[Selection, str]:
    """Translate Qt's exact UTF-16 change, including its final paragraph sentinel."""
    old = view.text
    offsets = Utf16Offsets(new)
    start = view.offsets.from_utf16(position)
    old_limit = view.offsets.to_utf16(len(old))
    new_limit = offsets.to_utf16(len(new))
    if position + removed > old_limit + 1 or position + added > new_limit + 1:
        raise ValueError("Invalid replacement range")
    end = view.offsets.from_utf16(min(position + removed, old_limit))
    stop = offsets.from_utf16(min(position + added, new_limit))
    if old[:start] != new[:start] or old[end:] != new[stop:]:
        raise ValueError("Cannot map this replacement. Edit in Source.")
    return Selection(start, end), new[start:stop]


def _wrapped(run: Run) -> tuple[int, int]:
    start, end = run.link.span if run.link else (run.start, run.end)
    if run.wrapper:
        start -= len(run.wrapper.prefix)
        end += len(run.wrapper.suffix)
    return start, end


def inline_bounds(run: Run, source: str) -> tuple[int, int]:
    """Include the delimiters directly adjacent to a styled run."""
    start, end = _wrapped(run)
    width = (
        2 * int(run.bold) + int(run.italic) + 2 * int(run.strike) + 2 * int(run.marked)
    )
    for _ in range(width):
        if start and source[start - 1] in "*_~=":
            start -= 1
        if source[end : end + 1] in ("*", "_", "~", "="):
            end += 1
    return start, end


def transfer_range(view: ProseProjection, selection: Selection) -> tuple[int, int]:
    """Include wrappers only for fully selected content. Keep cells independent."""
    a, b = sorted((selection.anchor, selection.position))
    span = view.to_source(Selection(a, b))
    start, end = span.anchor, span.position
    if not view.rich or a == b:
        return start, end
    source = view.revision.source
    if a == 0 and b == len(view.text):
        return 0, len(source)
    first, last = view.run_at(a), view.run_at(b, left=True)
    if first.cell != last.cell or first.table_edge or last.table_edge:
        raise ValueError("Select one cell or use Source")
    if first.visual == a and first.stop <= b:
        start = inline_bounds(first, source)[0]
    if last.stop == b and last.visual >= a:
        end = inline_bounds(last, source)[1]
    if first == last and (a, b) == (first.visual, first.stop):
        # A link can occupy just the start or end of a longer emphasis.
        left, right = _wrapped(first)
        if source[start:left] != source[right:end][::-1]:
            start, end = left, right
    if (
        not first.cell
        and (not a or view.text[a - 1] == "\n")
        and view.text[b : b + 1] in ("", "\n")
    ):
        start = max(source.rfind("\n", 0, start), source.rfind("\r", 0, start)) + 1
    if first != last:
        # A partial link or emphasis at either end can expose closing syntax
        # or a hidden destination. Only transfer independently readable fragments.
        raw = source[start:end]
        if first.cell:
            raw = raw.replace("\\|", "|")
        fragment = ProseProjection.build(Revision(0, raw, Selection(0, 0)))
        if fragment.text != view.text[a:b]:
            raise ValueError("Select complete formatting or use Source")
    return start, end


def clipboard_markdown(view: ProseProjection, selection: Selection) -> str:
    """Keep authored syntax and avoid exporting fragments of hidden destinations."""
    a, b = sorted((selection.anchor, selection.position))
    try:
        start, end = transfer_range(view, selection)
    except ValueError:
        return view.text[a:b]
    raw = view.revision.source[start:end]
    if not view.rich or (a == 0 and b == len(view.text)):
        return raw
    if view.run_at(a).cell:
        raw = raw.replace("\\|", "|")
    return raw
