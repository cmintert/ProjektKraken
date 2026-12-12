"""Reversible projection of simple Markdown prose. No HTML or Qt offsets."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import cached_property

from markdown_it.token import Token

from src.core.markdown_document import Revision, Selection, Utf16Offsets
from src.core.markdown_source import WikiLinkOccurrence, original_line_starts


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

    @property
    def stop(self) -> int:
        """Return the end in projected Python characters."""
        return self.visual + self.end - self.start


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
    stop = local + len(child.content)
    start, end = revision.parsed.inline_range(token, local, stop)
    if revision.source[start:end] != child.content:
        raise ValueError("Transformed text needs Source")
    return replace(style, start=start, end=end, link=link), stop + (2 if link else 0)


def _inline(revision: Revision, token: Token, style: Run) -> list[Run]:
    result = []
    local = 0
    for child in token.children or ():
        if child.type in {"strong_open", "strong_close", "em_open", "em_close"}:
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
            local += 1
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


def _rich_runs(revision: Revision) -> list[Run]:
    if not revision.source.strip(" "):
        return [Run(0, len(revision.source), 0)]
    parsed = revision.parsed
    if set(parsed.source_reasons) - {"cursor_mapping"}:
        raise ValueError("Unsupported Markdown")
    runs: list[Run] = []
    level = 0
    for token in parsed.tokens:
        if token.type == "heading_open" and token.markup.startswith("#"):
            level = int(token.tag[1:])
        elif token.type == "paragraph_open":
            level = 0
        elif token.type == "inline":
            visual = runs[-1].stop + 1 if runs else 0
            runs.extend(_inline(revision, token, Run(0, 0, visual, level)))
        elif token.type not in {"paragraph_close", "heading_close"}:
            raise ValueError("Unsupported block")
    if not runs:
        raise ValueError("No visible prose")
    if revision.source.endswith(("\n\n", "\r\n\r\n")):
        runs.append(Run(len(revision.source), len(revision.source), runs[-1].stop + 1))
    end = len(revision.source.rstrip(" "))
    if end < len(revision.source):
        runs.append(Run(end, len(revision.source), runs[-1].stop, level))
    return runs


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
                ("\n" * (run.visual - cursor), revision.source[run.start : run.end])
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
            return run.start + pos - run.visual

        return Selection(
            locate(span.anchor, span.position), locate(span.position, span.anchor)
        )

    def to_visual(self, span: Selection) -> Selection:
        """Reject hidden delimiters instead of silently shifting a selection."""

        def locate(pos: int) -> int:
            for run in self.runs:
                if run.start <= pos <= run.end:
                    return run.visual + pos - run.start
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
