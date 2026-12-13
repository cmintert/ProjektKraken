"""Reversible projection of simple Markdown prose. No HTML or Qt offsets."""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, replace
from functools import cached_property

from markdown_it.token import Token

from src.core.markdown_document import Revision, Selection, Utf16Offsets
from src.core.markdown_source import WikiLinkOccurrence, original_line_starts
from src.core.prose_blocks import CONTAINERS, Block, block_lines
from src.core.prose_inline import Wrapper, existing_code, existing_link
from src.core.prose_tables import TABLE_TOKENS, Cell, cell_literal, mapped_cells


@dataclass(frozen=True)
class Run:
    """A literal slice of source with a single visual style and identity."""

    start: int
    end: int
    visual: int
    level: int = 0
    bold: bool = False
    italic: bool = False
    link: WikiLinkOccurrence | None = None
    block: Block = Block()
    wrapper: Wrapper | None = None
    cell: Cell | None = None
    table_edge: bool = False
    strike: bool = False
    literal: str | None = None
    cuts: tuple[int, ...] = ()

    @property
    def stop(self) -> int:
        """Return the end in projected Python characters."""
        return self.visual + (
            len(self.literal) if self.literal is not None else self.end - self.start
        )


def _cell_text(
    revision: Revision,
    token: Token,
    style: Run,
    local: int,
    text: str,
    wrapper: Wrapper | None = None,
) -> tuple[Run, int]:
    offsets = token.meta["kraken_offsets"]
    prefix, suffix = (wrapper.prefix, wrapper.suffix) if wrapper else ("", "")
    body = local + len(prefix)
    size = (
        len(text)
        if wrapper
        else cell_literal(token.content[body:], text, partial=True)[-1]
    )
    stop = body + size + len(suffix)
    if not size or stop > len(offsets):
        raise ValueError("Invalid cell offsets")
    start = offsets[local] + len(prefix)
    end = offsets[stop - 1] + 1 - len(suffix)
    if not prefix and revision.source[start - 1 : start + 1] == "\\|":
        start -= 1
    raw = revision.source[start:end]
    cuts = cell_literal(raw, text, code=bool(wrapper and not wrapper.href))
    if (
        wrapper
        and revision.source[start - len(prefix) : end + len(suffix)]
        != prefix + raw + suffix
    ):
        raise ValueError("Unmapped cell wrapper")
    return replace(
        style, start=start, end=end, wrapper=wrapper, literal=text, cuts=cuts
    ), stop


def _literal(
    revision: Revision, token: Token, child: Token, local: int, style: Run
) -> tuple[Run, int]:
    link = None
    if child.type == "kraken_wikilink":
        link = child.meta["kraken_occurrence"]
        if child.meta["start"] != local:
            raise ValueError("Unexpected link position")
        local = child.meta["end"] - 2 - len(child.content)
    elif child.type != "text":
        raise ValueError("Unsupported inline syntax")
    elif style.cell:
        return _cell_text(revision, token, style, local, child.content)
    stop = local + len(child.content)
    start, end = revision.parsed.inline_range(token, local, stop)
    if revision.source[start:end] != child.content:
        raise ValueError("Transformed text needs Source")
    return replace(style, start=start, end=end, link=link), stop + (2 if link else 0)


def _wrapped(
    revision: Revision, token: Token, style: Run, index: int, local: int
) -> tuple[Run, int]:
    children = token.children or []
    child = children[index]
    if child.type == "link_open":
        text, wrapper = existing_link(token.content, children, index, local)
    else:
        text, wrapper = existing_code(token.content, child, local)
    if style.cell:
        return _cell_text(revision, token, style, local, text, wrapper)
    stop = local + len(wrapper.prefix) + len(text) + len(wrapper.suffix)
    start, end = revision.parsed.inline_range(token, local, stop)
    if not text or revision.source[start:end] != wrapper.prefix + text + wrapper.suffix:
        raise ValueError("Unmapped wrapper")
    return replace(
        style,
        start=start + len(wrapper.prefix),
        end=end - len(wrapper.suffix),
        wrapper=wrapper,
    ), stop


def _inline(revision: Revision, token: Token, style: Run) -> list[Run]:
    result = []
    local = 0
    skip = 0
    for index, child in enumerate(token.children or ()):
        if index < skip:
            continue
        if child.type in {"link_open", "code_inline"}:
            run, local = _wrapped(revision, token, style, index, local)
            result.append(run)
            style = replace(style, visual=run.stop)
            skip = index + 3 if child.type == "link_open" else index + 1
            continue
        if style.cell and child.type in {"s_open", "s_close"}:
            if not token.content.startswith("~~", local):
                raise ValueError("Invalid strike")
            style = replace(style, strike=child.nesting == 1)
            local += 2
        elif child.type in {"strong_open", "strong_close", "em_open", "em_close"}:
            if not token.content.startswith(child.markup, local):
                raise ValueError("Unmapped emphasis")
            local += len(child.markup)
            opening = child.nesting == 1
            active = style.bold if child.tag == "strong" else style.italic
            if active == opening:
                raise ValueError("Nested duplicate emphasis")
            style = (
                replace(style, bold=opening)
                if child.tag == "strong"
                else replace(style, italic=opening)
            )
        elif child.type == "softbreak":
            # The parser drops one pending word space from the text token.
            # Skip it here and let _trailing_spaces restore its caret position.
            local += 2 if token.content.startswith(" \n", local) else 1
            style = replace(style, visual=style.visual + 1)
        elif child.content:
            run, local = _literal(revision, token, child, local, style)
            result.append(run)
            style = replace(style, visual=run.stop)
        elif child.type != "text":
            raise ValueError("Unsupported inline break")
    if local != len(token.content) or not result:
        raise ValueError("Incomplete inline mapping")
    return result


def _containers(revision: Revision, runs: list[Run]) -> list[Run]:
    blocks = block_lines(revision)
    if not blocks:
        return runs
    source = revision.source
    starts = original_line_starts(source)
    by_line: dict[int, list[Run]] = {}
    for run in runs:
        line = bisect_right(starts, run.start) - 1
        by_line.setdefault(line, []).append(
            replace(run, block=blocks.get(line, Block()))
        )
    for line, block in blocks.items():
        if line in by_line or (block.continuation and not block.quote):
            continue
        stop = starts[line + 1] if line + 1 < len(starts) else len(source)
        raw = source[starts[line] : stop].rstrip("\r\n")
        if not raw.strip():
            continue
        if raw.strip(" >") != block.marker:
            raise ValueError("Unmapped container content")
        end = starts[line] + len(raw)
        by_line[line] = [Run(end, end, 0, block=block)]
    result: list[Run] = []
    for line in sorted(by_line):
        visual = result[-1].stop + 1 if result else 0
        for run in by_line[line]:
            if (
                run.cell
                and result
                and result[-1].cell != run.cell
                and result[-1].stop == visual
            ):
                visual += 1
            result.append(replace(run, visual=visual))
            visual = result[-1].stop
    return result


def _table_edges(runs: list[Run], source: str) -> list[Run]:
    """Qt frames have a paragraph on each side, even at document edges."""
    result: list[Run] = []
    shift = 0
    for run in runs:
        previous = result[-1].cell if result else None
        if run.cell and (not result or previous and previous.table != run.cell.table):
            point = 0 if not result else source.rfind("\n", 0, run.start) + 1
            result.append(Run(point, point, run.visual + shift, table_edge=True))
            shift += 1
        result.append(replace(run, visual=run.visual + shift) if shift else run)
    if result and result[-1].cell:
        result.append(
            Run(len(source), len(source), result[-1].stop + 1, table_edge=True)
        )
    return result


def _empty_paragraphs(runs: list[Run], source: str) -> list[Run]:
    """Keep the extra empty paragraph produced by each repeated Rich Enter."""
    # Map paragraph gaps before adding Qt's virtual table boundary blocks.
    # A real empty paragraph directly before a table must own its own caret.
    if source.endswith(("\n\n", "\r\n\r\n")) and not (runs and runs[-1].cell):
        visual = runs[-1].stop + 1 if runs else 0
        runs.append(Run(len(source), len(source), visual))
    result: list[Run] = []
    shift = 0
    if source.startswith(("\n\n", "\r\n\r\n")):
        result.append(Run(0, 0, 0))
        shift = 1
    if not shift and "\n\n\n\n" not in source and "\r\n\r\n\r\n\r\n" not in source:
        return runs
    for run in runs:
        if result and not result[-1].cell:
            previous = result[-1]
            gap = source[previous.end : run.start]
            for match in re.finditer(r"(?:\r?\n){2}(?=(?:\r?\n){2})", gap):
                point = previous.end + match.end()
                result.append(Run(point, point, result[-1].stop + 1))
                shift += 1
        result.append(replace(run, visual=run.visual + shift) if shift else run)
    return result


def _trailing_spaces(runs: list[Run], source: str) -> list[Run]:
    """Keep a caret after spaces trimmed by Markdown on any prose line."""
    if " \n" not in source and " \r" not in source and not source.endswith(" "):
        return runs
    result: list[Run] = []
    shift = 0
    for index, run in enumerate(runs):
        current = replace(run, visual=run.visual + shift) if shift else run
        result.append(current)
        if run.cell or run.table_edge:
            continue
        limit = runs[index + 1].start if index + 1 < len(runs) else len(source)
        gap = re.split(r"[\r\n]", source[run.end : limit], maxsplit=1)[0]
        end = run.end + len(gap)
        if not gap.endswith(" ") or (end == limit < len(source)):
            continue
        start = run.end + len(gap.rstrip(" "))
        if start == run.end and not (run.link or run.wrapper or run.bold or run.italic):
            result[-1] = replace(current, end=end)
        else:
            result.append(Run(start, end, current.stop, run.level, block=run.block))
        shift += end - start
    return result


def _rich_runs(revision: Revision) -> list[Run]:
    if not revision.source.strip(" "):
        return [Run(0, len(revision.source), 0)]
    parsed = revision.parsed
    if (
        set(parsed.source_reasons)
        - CONTAINERS
        - {"cursor_mapping", "link_open", "link_close", "code_inline"}
    ):
        raise ValueError("Unsupported Markdown")
    runs: list[Run] = []
    cells = mapped_cells(revision)
    level = 0
    for token in parsed.tokens:
        if token.type == "heading_open" and token.markup.startswith("#"):
            level = int(token.tag[1:])
        elif token.type == "paragraph_open":
            level = 0
        elif token.type == "inline":
            visual = runs[-1].stop + 1 if runs else 0
            if id(token) in cells:
                cell, point = cells[id(token)]
                style = Run(point, point, visual, cell=cell)
                runs.extend(
                    _inline(revision, token, style) if token.content else [style]
                )
            else:
                runs.extend(_inline(revision, token, Run(0, 0, visual, level)))
        elif token.type not in CONTAINERS | TABLE_TOKENS | {
            "paragraph_close",
            "heading_close",
        }:
            raise ValueError("Unsupported block")
    runs = _empty_paragraphs(_containers(revision, runs), revision.source)
    if not runs:
        raise ValueError("No visible prose")
    if cells:
        runs = _table_edges(runs, revision.source)
    return _trailing_spaces(runs, revision.source)


def _source_runs(source: str) -> list[Run]:
    starts = original_line_starts(source)
    runs: list[Run] = []
    for i, start in enumerate(starts):
        stop = starts[i + 1] if i + 1 < len(starts) else len(source)
        end = start + len(source[start:stop].rstrip("\r\n"))
        runs.append(Run(start, end, runs[-1].stop + 1 if runs else 0))
    return runs


@dataclass(frozen=True)
class ProseProjection:
    """A revision-specific view. Never infer offsets by searching rendered labels."""

    revision: Revision
    rich: bool
    text: str
    runs: tuple[Run, ...]

    @classmethod
    def build(cls, revision: Revision, *, rich: bool = True) -> ProseProjection:
        """Fall back to editable source when any block lacks an exact mapping."""
        try:
            runs = _rich_runs(revision) if rich else _source_runs(revision.source)
        except ValueError:
            return cls.build(revision, rich=False)
        parts: list[str] = []
        cursor = 0
        for run in runs:
            parts.extend(
                (
                    "\n" * (run.visual - cursor),
                    run.literal
                    if run.literal is not None
                    else revision.source[run.start : run.end],
                )
            )
            cursor = run.stop
        return cls(revision, rich, "".join(parts), tuple(runs))

    @cached_property
    def offsets(self) -> Utf16Offsets:
        """Index the actual visual text independently from the source."""
        return Utf16Offsets(self.text)

    def run_at(self, pos: int, *, left: bool = False) -> Run:
        """Prefer the selected side. At shared boundaries prefer following text."""
        for run in self.runs if left else reversed(self.runs):
            if run.visual <= pos <= run.stop:
                return run
        raise ValueError("Unmapped visual boundary")

    def to_source(self, span: Selection) -> Selection:
        """Preserve direction and exclude wrappers outside a visible selection."""

        def locate(pos: int, other: int) -> int:
            run = self.run_at(pos, left=pos > other)
            offset = pos - run.visual
            return run.start + (run.cuts[offset] if run.cuts else offset)

        return Selection(
            locate(span.anchor, span.position), locate(span.position, span.anchor)
        )

    def to_visual(self, span: Selection) -> Selection:
        """Reject hidden delimiters instead of silently shifting a selection."""

        def locate(pos: int) -> int:
            for run in self.runs:
                if run.start <= pos <= run.end:
                    offset = pos - run.start
                    return run.visual + (run.cuts.index(offset) if run.cuts else offset)
            raise ValueError("Selection includes hidden syntax")

        return Selection(locate(span.anchor), locate(span.position))

    def local_insertion(self, pos: int, text: str) -> bool:
        """Only letters inside a plain alphabetic line can skip reparsing."""
        if not self.rich or not re.fullmatch("[a-zA-Z]+", text):
            return False
        run = self.run_at(pos)
        source = self.revision.source
        return (
            run.visual < pos <= run.stop
            and self.text[pos - 1].isalpha()
            and (pos == run.stop or self.text[pos].isalpha())
            and not run.link
            and not run.cell
            and not run.wrapper
            and not run.block.depth
            and not run.block.quote
            and not run.bold
            and not run.italic
            and (run.start == 0 or source[run.start - 1] == "\n")
            and (run.end == len(source) or source[run.end] in "\r\n")
            and bool(re.fullmatch("[a-zA-Z ]+", source[run.start : run.end]))
        )

    def inserted(self, revision: Revision, pos: int, text: str) -> ProseProjection:
        """Shift the mapped suffix after a proven plain insertion."""
        delta = len(text)
        runs = []
        for run in self.runs:
            if run.visual > pos:
                link = run.link
                if link:
                    a, b = link.span
                    link = replace(link, span=(a + delta, b + delta))
                run = replace(
                    run,
                    start=run.start + delta,
                    end=run.end + delta,
                    visual=run.visual + delta,
                    link=link,
                )
            elif run.stop >= pos:
                run = replace(run, end=run.end + delta)
            runs.append(run)
        return ProseProjection(
            revision, True, self.text[:pos] + text + self.text[pos:], tuple(runs)
        )
