"""Source-owned edits for the bounded Rich prose projection."""

import re
from collections.abc import Callable

from src.core.ai_generation import GenerationReviewResult, apply_reviewed_generation
from src.core.markdown_additions import Annotation
from src.core.markdown_document import (
    MarkdownDocument,
    Replacement,
    Revision,
    Selection,
)
from src.core.markdown_prose import ProseProjection, Run
from src.core.markdown_source import original_line_starts
from src.core.prose_inline import Wrapper
from src.core.prose_structure import (
    StructureEdit,
    change_block,
    leave_block,
    nest_item,
    split_block,
)
from src.core.prose_table_commands import TableCommands
from src.core.prose_tables import escape_cell
from src.core.prose_transfer import inline_bounds, transfer_range

_MAX_PROSE_INDENT = 3  # Four spaces can start a code block.


def _shift(span: Selection, delta: int) -> Selection:
    return Selection(span.anchor + delta, span.position + delta)


def _emphasis_markers(run: Run, source: str) -> set[int]:
    """Find delimiters outside the label, destination or inline code."""
    a, b = run.link.span if run.link else (run.start, run.end)
    if run.wrapper:
        a -= len(run.wrapper.prefix)
        b += len(run.wrapper.suffix)
    if run.marked:
        a -= 2
        b += 2
    left = len(source[:a].rstrip("*_~"))
    right = len(source) - len(source[b:].lstrip("*_~"))
    if run.marked:
        a += 2
        b -= 2
    return set(range(left, a)) | set(range(b, right))


class ProseSession:
    """Translate visual gestures into validated edits. Selection units are Python."""

    def __init__(self, source: str) -> None:
        """Start in Rich when every block has a supported representation."""
        self.document = MarkdownDocument(source)
        self.tables = TableCommands(self)
        self.view = ProseProjection.build(self.document.current)
        self._prefer_rich = self.view.rich
        self.selection = Selection(0, 0)
        self._input_origin: Selection | None = None

    def switch(self, rich: bool, *, nearest: bool = False) -> None:
        """Keep exact endpoints unless the writer requests a visible destination."""
        if rich == self.view.rich:
            self._prefer_rich = rich
            return
        span = self.view.to_source(self.selection)
        view = ProseProjection.build(self.document.current, rich=rich)
        if rich and nearest and not view.rich:
            raise ValueError(
                "This description contains formatting that requires Markdown source."
            )
        self.selection = view.to_visual(span, nearest=nearest)
        self.view = view
        self._prefer_rich = rich

    def travel(self, *, redo: bool = False) -> None:
        """Restore source and selection together, using Source for hidden endpoints."""
        move = self.document.redo if redo else self.document.undo
        revision = move(self.view.revision)
        if revision is self.view.revision:
            return
        self.view = ProseProjection.build(revision, rich=self._prefer_rich)
        self._restore(revision.selection)

    def _restore(self, span: Selection) -> None:
        try:
            self.selection = self.view.to_visual(span)
        except ValueError:
            if self.view.rich and span.anchor == span.position:
                # Paste can finish after a closing delimiter, including in cells.
                for run in reversed(self.view.runs):
                    if (
                        inline_bounds(run, self.view.revision.source)[1]
                        == span.position
                    ):
                        self.selection = Selection(run.stop, run.stop)
                        return
            self.view = ProseProjection.build(self.view.revision, rich=False)
            self.selection = self.view.to_visual(span)

    def _commit(
        self,
        edit: Replacement,
        after: Selection,
        check: Callable[[ProseProjection], None] | None = None,
    ) -> None:
        if (
            not edit.text
            and edit.start < edit.end
            and self.view.run_at(self.selection.position).cell
            and self.tables.clear_cell(edit.start, edit.end)
        ):
            return
        projected = self.view

        def validate(revision: Revision) -> None:
            nonlocal projected
            projected = ProseProjection.build(revision, rich=self.view.rich)
            # While a URL is incomplete, linkify can force Source. Only restore
            # an automatic fallback when the typed closer completes a mapped
            # link, never when the writer chose Source.
            if (
                self._prefer_rich
                and not self.view.rich
                and edit.text == ")"
                and after.position == len(revision.source)
            ):
                completed = ProseProjection.build(revision)
                last = completed.runs[-1]
                if last.wrapper and last.wrapper.href:
                    projected = completed
            if check:
                check(projected)

        self.document.apply(
            self.view.revision,
            (edit,),
            before=self._input_origin or self.view.to_source(self.selection),
            after=after,
            validate=validate,
        )
        self.view = projected
        self._restore(after)

    def in_table(self, line: int) -> bool:
        """Check parser boundaries even when the editor displays literal pipes."""
        return any(
            t.type == "table_open" and t.map and t.map[0] <= line < t.map[1]
            for t in self.view.revision.parsed.tokens
        )

    def formatted(self, operation: Callable[["ProseSession"], None]) -> None:
        """Validate Source gestures in an isolated projection, preserving exact undo."""
        if self.view.rich:
            operation(self)
            return
        span = self.view.to_source(self.selection)
        revision = self.view.revision
        source = revision.source
        start, end = 0, len(source)
        target = ProseSession(source)
        if not target.view.rich:
            start, end = self._format_block(span)
            target = ProseSession(source[start:end])
        if not target.view.rich:
            raise ValueError("This structure needs direct Markdown editing")
        local = _shift(span, -start)
        target.selection = target.view.to_visual(local, nearest=True)
        if (
            local.anchor != local.position
            and target.selection.anchor == target.selection.position
        ):
            raise ValueError("Select visible text inside the Markdown markers")
        before = target.document.current
        operation(target)
        updated = target.document.current
        if before is updated:
            return
        self._commit(
            Replacement(start, end, updated.source), _shift(updated.selection, start)
        )

    def _format_block(self, span: Selection) -> tuple[int, int]:
        """Keep unrelated source-only constructs outside a formatting operation."""
        rev = self.view.revision
        starts = original_line_starts(rev.source) + [len(rev.source)]
        a, b = sorted((span.anchor, span.position))
        for token in rev.parsed.tokens:
            if token.level or not token.map:
                continue
            first, last = token.map
            start = starts[first]
            end = starts[last]
            end = start + len(rev.source[start:end].rstrip("\r\n"))
            if start <= a <= b <= end:
                return start, end
        if a == b and a in starts:
            return a, b
        raise ValueError("Choose one editable Markdown block")

    def can_insert_task(self) -> bool:
        """Protect structural lines from a task prefix in either projection."""
        span = self.view.to_source(self.selection)
        revision = self.view.revision
        line = revision.source.count("\n", 0, span.position)
        if any(
            a.first == line and a.checked is None for a in revision.parsed.annotations
        ):
            return False
        protected = {
            "table_open",
            "heading_open",
            "fence",
            "code_block",
            "html_block",
            "hr",
        }
        return not any(
            t.type in protected and t.map and t.map[0] <= line < t.map[1]
            for t in revision.parsed.tokens
        )

    def task(self, line_number: int | None = None) -> None:
        """Toggle one exact marker or add a task to the current line."""
        span = self.view.to_source(self.selection)
        source = self.view.revision.source
        line = source.count("\n", 0, span.position)
        for a in self.view.revision.parsed.annotations:
            if a.checked is not None and a.first == (
                line if line_number is None else line_number
            ):
                self._commit(
                    Replacement(a.start + 1, a.start + 2, " " if a.checked else "x"),
                    span,
                )
                return
        if line_number is not None:
            raise ValueError("This task has changed")
        start = source.rfind("\n", 0, span.position) + 1
        if not self.can_insert_task():
            raise ValueError("Choose a paragraph or list item for a task")
        prefix = re.match(
            r" *(?:> *)*(?:(?P<marker>[-*+]|[0-9]{1,9}[.)])[ \t]+)?", source[start:]
        )
        assert prefix
        at = start + prefix.end()
        label = "[ ] " if prefix["marker"] else "- [ ] "
        point = max(span.position, at) + len(label)
        self._commit(Replacement(at, at, label), Selection(point, point))

    def highlight(self) -> None:
        """Wrap or unwrap an exact span of plain text."""
        span = self.view.to_source(self.selection)
        a, b = sorted((span.anchor, span.position))
        source = self.view.revision.source
        body = source[a:b]
        if self.view.rich:
            run = self.view.run_at(min(self.selection.position, self.selection.anchor))
            if (
                run.link
                or run.wrapper
                or b > run.end
                or (run.marked and (a, b) != (run.start, run.end))
            ):
                raise ValueError("Select plain text or one complete highlight")
        if (
            not body
            or body.strip() != body
            or re.search(r"[\n\r\[\]*_~\x60<\\=]", body)
        ):
            raise ValueError("Select plain text within one line to highlight")
        if a >= len("==") and source[a - 2 : a] == source[b : b + 2] == "==":
            self._commit(Replacement(a - 2, b + 2, body), _shift(span, -2))
        else:
            self._commit(Replacement(a, b, "==" + body + "=="), _shift(span, 2))

    def callout_target(self) -> Annotation | None:
        """Resolve the header on the first selected line in either direction."""
        span = self.view.to_source(self.selection)
        revision = self.view.revision
        line = revision.source.count("\n", 0, min(span.anchor, span.position))
        return next(
            (
                a
                for a in revision.parsed.annotations
                if a.first == line and a.checked is None
            ),
            None,
        )

    def callout(self, kind: str, fold: str, title: str) -> None:
        """Change the current header or wrap complete selected lines."""
        span = self.view.to_source(self.selection)
        a, b = sorted((span.anchor, span.position))
        source = self.view.revision.source
        header = f"[!{kind}]{fold}" + (" " + title if title else "")
        item = self.callout_target()
        if item:
            if (kind, fold, title) == (item.kind, item.fold, item.title):
                return
            end = source.find("\n", item.start)
            end = len(source) if end < 0 else end
            end -= int(source[end - 1 : end] == "\r")
            point = item.start + len(header)
            self._commit(Replacement(item.start, end, header), Selection(point, point))
            return
        start = source.rfind("\n", 0, a) + 1
        stop = source.find("\n", max(a, b - 1))
        stop = len(source) if stop < 0 else stop
        stop -= int(stop > start and source[stop - 1 : stop] == "\r")
        newline = "\r\n" if "\r\n" in source else "\n"
        before = source[:start].splitlines()
        gap = newline if before and before[-1].lstrip().startswith(">") else ""
        prefix = gap + "> " + header + newline + "> "
        body = source[start:stop].replace("\n", "\n> ")
        tail = source[stop:].splitlines()
        if len(tail) > 1 and tail[1].strip():
            body += newline
        point = start + len(prefix)
        self._commit(Replacement(start, stop, prefix + body), Selection(point, point))

    def apply_generation(self, result: GenerationReviewResult) -> None:
        """Apply one reviewed operation without resetting document history."""
        source = self.view.revision.source
        updated = apply_reviewed_generation(source, result)
        if updated == source or not result.text:
            return
        start = len(source) if updated.startswith(source) else 0
        self._commit(
            Replacement(start, len(source), updated[start:]),
            Selection(len(updated), len(updated)),
        )

    def paste_markdown(self, text: str) -> None:
        """Insert a Markdown fragment without treating its delimiters as keystrokes."""
        a, b = sorted((self.selection.anchor, self.selection.position))
        run = self.view.run_at(a)
        if not self.view.rich or (a == b and not run.cell):
            self.type_text(text)
            return
        if a != b and (a, b) == (0, len(self.view.text)):
            self._commit(
                Replacement(0, len(self.view.revision.source), text),
                Selection(len(text), len(text)),
            )
            return
        if run.cell and re.search(r"[\n\r\t\u2028\u2029]", text):
            self.type_text(text)
            return
        if (run.link or run.wrapper) and (a > run.visual or b < run.stop):
            self.type_text(text)
            return
        start, end = transfer_range(self.view, self.selection)
        if run.cell:
            text = re.sub(r"(?<!\\)\|", r"\\|", text)

        def verify(view: ProseProjection) -> None:
            if run.cell and not any(r.cell == run.cell for r in view.runs):
                raise ValueError("Paste into this table in Source")

        caret = start + len(text)
        self._commit(Replacement(start, end, text), Selection(caret, caret), verify)

    def replace_range(self, span: Selection, text: str) -> bool:
        """Replace an inferred range, retaining the actual caret for undo."""
        before = self.selection
        self._input_origin = self.view.to_source(before)
        try:
            self.selection = span
            return self.replace_input(text)
        except ValueError:
            self.selection = before
            raise
        finally:
            self._input_origin = None

    def replace_input(self, text: str) -> bool:
        """Share guarded selection replacement between keyboard, IME and Qt."""
        a, b = sorted((self.selection.anchor, self.selection.position))
        if (
            not self.view.rich
            or b <= self.view.run_at(a).stop
            or (a, b) == (0, len(self.view.text))
            or self.view.text[a:b] == "\n"
        ):
            return self.type_text(text)
        start, end = transfer_range(self.view, self.selection)
        expected = self.view.text[:a] + text + self.view.text[b:]

        def verify(view: ProseProjection) -> None:
            if not view.rich or view.text != expected:
                raise ValueError("Edit across these formatting boundaries in Source")

        caret = start + len(text)
        self._commit(Replacement(start, end, text), Selection(caret, caret), verify)
        return False

    def _range(self) -> tuple[Run, int, int]:
        a, b = sorted((self.selection.anchor, self.selection.position))
        run = self.view.run_at(a)
        if self.view.rich and b > run.stop:
            raise ValueError("Switch to Source for edits across formatting boundaries")
        span = self.view.to_source(self.selection)
        return run, min(span.anchor, span.position), max(span.anchor, span.position)

    def type_text(self, text: str) -> bool:
        """Return whether a proven local insertion avoided a full projection."""
        if (
            self.view.text
            and sorted((self.selection.anchor, self.selection.position))
            == [0, len(self.view.text)]
            and (len(self.view.runs) > 1 or (not text and self._input_origin is None))
        ):
            caret = len(text)
            self._commit(
                Replacement(0, len(self.view.revision.source), text),
                Selection(caret, caret),
            )
            return False
        active = self.view.run_at(min(self.selection.anchor, self.selection.position))
        if self._blank_input(active, text):
            return False
        if active.cell:
            text = re.sub(r"\r\n|[\r\n\t\u2028\u2029]", " ", text)
        elif (
            active.table_edge
            and text
            and self.selection.anchor == self.selection.position
        ):
            self._outside_table(active, text)
            return False
        if self._split_container(text):
            return False
        if self._boundary_input(text):
            return False
        if self._join_paragraphs(text):
            return False
        run, start, end = self._range()
        if self.view.local_edit(run, start, end, text):
            a, b = sorted((self.selection.anchor, self.selection.position))
            after = Selection(start + len(text), start + len(text))
            new = self.document.apply(
                self.view.revision,
                (Replacement(start, end, text),),
                before=self._input_origin or self.view.to_source(self.selection),
                after=after,
            )
            self.view = self.view.edited(new, run, a, b, text)
            self.selection = Selection(a + len(text), a + len(text))
            return True
        if run.link:
            self._label(run, start, end, text)
            return False
        if run.wrapper:
            self._edit_wrapper(run, start, end, text)
            return False
        if (
            not text
            and (run.bold or run.italic or run.strike or run.marked)
            and (start, end) == (run.start, run.end)
        ):
            start, end = self._unwrap(run, start, end)
        if self.view.rich and text == "\n":
            text = "\r\n" if "\r\n" in self.view.revision.source else "\n"
            text *= 2
        if run.cell:
            text = escape_cell(text)
        text = self._marker_input(run, start, text)
        caret = start + len(text)
        self._commit(Replacement(start, end, text), Selection(caret, caret))
        return False

    def _split_container(self, text: str) -> bool:
        if not self.view.rich or text != "\n":
            return False
        block = self.view.run_at(self.selection.position).block
        if not (block.depth or block.quote):
            return False
        if self.selection.anchor != self.selection.position:
            raise ValueError("Choose a caret to split a block")
        self._structure(split_block(self.view, self.selection))
        return True

    def _blank_input(self, run: Run, text: str) -> bool:
        """Extend gaps one line at a time and separate newly typed paragraphs."""
        if (
            not self.view.rich
            or not text
            or self.selection.anchor != self.selection.position
        ):
            return False
        if not run.blank and text != "\n":
            return False
        source = self.view.revision.source
        nl = "\r\n" if "\r\n" in source else "\n"
        if run.blank:
            at = run.start
            if text == "\n":
                text = nl
                suffix = ""
            else:
                suffix = (
                    nl
                    if source.startswith(nl, at)
                    and (at or not source.startswith(nl * 2))
                    and source[at:].strip()
                    else ""
                )
            point = at + len(text)
            self._commit(Replacement(at, at, text + suffix), Selection(point, point))
            return True
        if run.cell or run.block.depth or run.block.quote or run.table_edge:
            return False
        point = self.view.to_source(self.selection).position
        if point == 0 or source.endswith(nl, 0, point):
            caret = point + len(nl)
            self._commit(Replacement(point, point, nl), Selection(caret, caret))
            return True
        if source.startswith(nl * 2, point):
            caret = point + 2 * len(nl)
            self._commit(Replacement(point, point, nl), Selection(caret, caret))
            return True
        return False

    def _marker_input(self, run: Run, start: int, text: str) -> str:
        """Keep a space between an imported bare marker and the first word."""
        if not self.view.rich or run.start != run.end or not start or not text:
            return text
        rev = self.view.revision
        if rev.source[start - 1] in "]+-" and any(
            a.stop == start for a in rev.parsed.annotations
        ):
            return " " + text
        return text

    def _outside_table(self, run: Run, text: str) -> None:
        """Create a real paragraph when typing in Qt's empty frame boundary."""
        source = self.view.revision.source
        sep = "\r\n\r\n" if "\r\n" in source else "\n\n"
        before = sep if run.start == len(source) and not source.endswith(sep) else ""
        after = sep if run.end < len(source) else ""
        point = run.start + len(before) + len(text)
        self._commit(
            Replacement(run.start, run.end, before + text + after),
            Selection(point, point),
        )

    def _unwrap(self, run: Run, a: int, b: int) -> tuple[int, int]:
        """Remove orphan delimiters only when they enclose exactly this run."""
        source = self.view.revision.source
        count = (
            2 * int(run.bold)
            + int(run.italic)
            + 2 * int(run.strike)
            + 2 * int(run.marked)
        )
        if count:
            left = source[max(0, a - count) : a]
            if (
                len(left) != count
                or source[b : b + count] != left[::-1]
                or left.strip("*_~=")
            ):
                raise ValueError("Delete across emphasis boundaries in Source")
            return a - count, b + count
        return a, b

    def _boundary_input(self, text: str) -> bool:
        """Continue a replaced word inside a mark, then exit its closing syntax."""
        pos = self.selection.position
        if not self.view.rich or self.selection.anchor != pos or not text:
            return False
        run = self.view.run_at(pos, left=True)
        if (
            not (
                run.link
                or run.wrapper
                or run.bold
                or run.italic
                or run.strike
                or run.marked
            )
            or run.stop != pos
        ):
            return False
        revision = self.view.revision
        if text.isalnum() and revision.selection == Selection(run.end, run.end):
            point = run.end
        elif self.view.run_at(pos) is run:
            point = run.link.span[1] if run.link else run.end
            if run.wrapper:
                point += len(run.wrapper.suffix)
            while revision.source[point : point + 1] in ("*", "_", "~", "="):
                point += 1
            if run.cell:
                text = escape_cell(text)
            if text == "\n":
                text = "\r\n\r\n" if "\r\n" in revision.source else "\n\n"
        else:
            return False
        caret = point + len(text)
        self._commit(Replacement(point, point, text), Selection(caret, caret))
        return True

    def _join_paragraphs(self, text: str) -> bool:
        a, b = sorted((self.selection.anchor, self.selection.position))
        if not self.view.rich or text or self.view.text[a:b] != "\n":
            return False
        left, right = self.view.run_at(a), self.view.run_at(b)
        if left.blank or right.blank:
            self._remove_blank(left, right)
            return True
        if left.cell or right.cell:
            raise ValueError("Use table commands to change the grid")
        source = self.view.revision.source
        start = inline_bounds(left, source)[1]
        end = inline_bounds(right, source)[0]
        if end <= start or source[start:end].strip("\r\n"):
            return False

        def verify(view: ProseProjection) -> None:
            if not view.rich or view.text != self.view.text[:a] + self.view.text[b:]:
                raise ValueError("Join these paragraphs in Source")

        self._commit(Replacement(start, end, ""), Selection(start, start), verify)
        return True

    def delete_blank(self, *, backward: bool) -> None:
        """Remove one spacer without selecting an adjacent Qt table frame."""
        pos = self.selection.position
        run = self.view.run_at(pos)
        if not run.blank:
            raise ValueError("Choose a blank line")
        if pos == (0 if backward else len(self.view.text)):
            return
        if backward:
            self._remove_blank(self.view.run_at(pos - 1, left=True), run)
        else:
            self._remove_blank(run, self.view.run_at(pos + 1))

    def _remove_blank(self, left: Run, right: Run) -> None:
        source = self.view.revision.source
        point = left.start if left.blank else right.start
        line = re.match(r"[ \t]*\r?\n", source[point:])
        if line:
            start, end = point, point + line.end()
        else:
            end = point
            start = end - (2 if source[:end].endswith("\r\n") else 1)
            if source[:start].endswith("\n") and not source[:start].endswith(
                ("\n\n", "\n\r\n")
            ):
                start -= 2 if source[:start].endswith("\r\n") else 1
        caret = left.end if not left.blank else min(start, len(source) - (end - start))
        if left.blank and not right.blank:
            caret = right.start - (end - start)
        self._commit(Replacement(start, end, ""), Selection(caret, caret))

    def _label(self, run: Run, start: int, end: int, text: str) -> None:
        link = run.link
        assert link is not None
        source = self.view.revision.source
        label = source[run.start : start] + text + source[end : run.end]
        if not label:
            a, b = self._unwrap(run, *link.span)
            self._commit(Replacement(a, b, ""), Selection(a, a))
            return
        if re.search(r"[\[\]\r\n]", label):
            raise ValueError("Invalid WikiLink label")
        prefix = (
            ""
            if link.explicit_label
            else source[run.start : run.end] + ("\\|" if run.cell else "|")
        )
        caret = start + len(prefix) + len(text)

        def verify(view: ProseProjection) -> None:
            if not any(
                r.link
                and r.link.span[0] == link.span[0]
                and r.link.target == link.target
                and r.link.label == label
                for r in view.runs
            ):
                raise ValueError("WikiLink identity changed")

        self._commit(
            Replacement(run.start, run.end, prefix + label),
            Selection(caret, caret),
            verify,
        )

    def insert_link(self, target: str, label: str, *, space: bool = False) -> None:
        """Replace a completion token or selection in one reversible edit."""
        run, a, b = self._range()
        if run.link or run.wrapper or re.search(r"[|\[\]\r\n]", target + label):
            raise ValueError("Choose plain text for the entry link")
        separator = "\\|" if run.cell else "|"
        alias = separator + label if target != label else ""
        text = f"[[{target}{alias}]]" + (" " if space else "")
        caret = a + len(text)
        self._commit(Replacement(a, b, text), Selection(caret, caret))

    def link(self, target: str) -> None:
        """Attach an existing identity to selected plain text."""
        run, a, b = self._range()
        if (
            not self.view.rich
            or run.link
            or run.wrapper
            or a == b
            or re.search(r"[|\[\]\r\n]", target)
        ):
            raise ValueError("Select plain prose and a valid target")
        label = self.view.revision.source[a:b]
        prefix = "[[" + target + ("\\|" if run.cell else "|")

        def verify(view: ProseProjection) -> None:
            if view.text != self.view.text or not any(
                r.link and r.link.span[0] == a and r.link.target == target
                for r in view.runs
            ):
                raise ValueError("Unrepresentable WikiLink")

        self._commit(
            Replacement(a, b, prefix + label + "]]"),
            _shift(self.view.to_source(self.selection), len(prefix)),
            verify,
        )

    def start_emphasis(self, mark: str, text: str) -> None:
        """Place the typing caret inside the delimiters of the first character."""
        run, a, b = self._range()
        if a != b or not self.view.rich or run.wrapper or run.link:
            raise ValueError("Choose a plain text position")
        body = escape_cell(text) if run.cell else text
        caret = a + len(mark + body)

        def verify(view: ProseProjection) -> None:
            pos = self.selection.position
            if (
                not view.rich
                or view.text != self.view.text[:pos] + text + self.view.text[pos:]
            ):
                raise ValueError("Choose a word boundary for emphasis")

        self._commit(
            Replacement(a, b, mark + body + mark), Selection(caret, caret), verify
        )

    def emphasis(self, *, bold: bool) -> None:
        """Toggle an exact emphasis span, wrapping complete links outside their syntax."""
        self._mark("bold" if bold else "italic", "**" if bold else "*")

    def strike(self) -> None:
        """Toggle strikethrough in prose or a table cell."""
        self._mark("strike", "~~")

    def _mark(self, attr: str, mark: str) -> None:
        run, a, b = self._range()
        if not self.view.rich or a == b:
            raise ValueError("Select prose to format")
        if run.marked:
            if (a, b) != (run.start, run.end):
                raise ValueError("Select the complete highlight")
            a -= 2
            b += 2
        if run.link:
            if (a, b) != (run.start, run.end):
                raise ValueError("Select the whole link")
            a, b = run.link.span
        if run.wrapper:
            if (a, b) != (run.start, run.end):
                raise ValueError("Select the complete code span or link")
            a -= len(run.wrapper.prefix)
            b += len(run.wrapper.suffix)
        source = self.view.revision.source
        active = getattr(run, attr)
        delta = len(mark)
        body = source[a:b]
        if active:
            if attr != "strike" and source[:a].endswith("_"):
                mark = "_" * delta
            if not source[:a].endswith(mark) or not source[b:].startswith(mark):
                raise ValueError("Select the complete emphasis span")
            edit = Replacement(a - delta, b + delta, body)
            delta = -delta
        else:
            edit = Replacement(a, b, mark + body + mark)

        def verify(view: ProseProjection) -> None:
            if not view.rich or view.text != self.view.text:
                raise ValueError("Formatting would change the visible text")
            updated = view.run_at(min(self.selection.anchor, self.selection.position))
            if getattr(updated, attr) == active:
                raise ValueError("Invalid emphasis boundary")

        self._commit(edit, _shift(self.view.to_source(self.selection), delta), verify)

    def clear_formatting(self) -> None:
        """Strip mapped emphasis and headings, keeping link and code syntax."""
        view = self.view
        start, stop = sorted((self.selection.anchor, self.selection.position))
        if start == stop:
            start = view.text.rfind("\n", 0, start) + 1
            stop = view.text.find("\n", stop)
            if stop == -1:
                stop = len(view.text)
        source = view.revision.source
        remove: set[int] = set()
        for run in view.runs:
            if (run.stop <= start or run.visual >= stop) and not (
                start == stop == run.visual == run.stop
            ):
                continue
            if run.level:
                line = source.rfind("\n", 0, run.start) + 1
                match = re.match(r"#{1,3}[ \t]+", source[line:])
                if match:
                    remove.update(range(line, line + match.end()))
            if not (run.bold or run.italic or run.strike or run.marked):
                continue
            if run.visual < start or run.stop > stop:
                raise ValueError("Select the complete emphasis span")
            remove.update(_emphasis_markers(run, source))
        if not remove:
            return
        lo, hi = min(remove), max(remove) + 1
        body = "".join(source[i] for i in range(lo, hi) if i not in remove)
        span = view.to_source(self.selection)

        def shifted(pos: int) -> int:
            return pos - sum(i < pos for i in remove)

        def verify(candidate: ProseProjection) -> None:
            if not candidate.rich or candidate.text != view.text:
                raise ValueError("Select the complete formatted passage")

        self._commit(
            Replacement(lo, hi, body),
            Selection(shifted(span.anchor), shifted(span.position)),
            verify,
        )

    def heading(self, level: int) -> None:
        """Set ATX heading level 1–3 or restore body text for one line."""
        if (
            not self.view.rich
            or level not in range(4)
            or self.view.run_at(self.selection.position).cell
        ):
            raise ValueError("Unsupported heading")
        span = self.view.to_source(self.selection)
        source = self.view.revision.source
        a, b = sorted((span.anchor, span.position))
        start = source.rfind("\n", 0, a) + 1
        if "\n" in source[a:b]:
            raise ValueError("Choose one paragraph")
        match = re.match(r"#{1,3}[ \t]+", source[start:])
        end = start + (match.end() if match else 0)
        prefix = "#" * level + " " if level else ""

        def verify(view: ProseProjection) -> None:
            if (
                not view.rich
                or view.text != self.view.text
                or view.run_at(self.selection.position).level != level
            ):
                raise ValueError("Heading would change paragraph boundaries")

        self._commit(
            Replacement(start, end, prefix),
            _shift(span, len(prefix) + start - end),
            verify,
        )

    def _structure(self, plan: StructureEdit) -> None:
        if self.view.run_at(self.selection.position).cell:
            raise ValueError("Table cells cannot contain blocks")
        self._commit(plan.edit, plan.after, plan.validate)

    def leave_block(self) -> None:
        """Backspace at the start of a quote or empty item leaves one level."""
        self._structure(leave_block(self.view, self.selection))

    def toggle_block(self, marker: str) -> None:
        """Toggle the current line between a list, quotation and body text."""
        block = self.view.run_at(self.selection.position).block
        active = {
            ">": bool(block.quote),
            "-": bool(block.depth and block.number is None),
            "1.": block.number is not None,
        }
        self.set_block("" if active[marker] else marker)

    def set_block(self, marker: str) -> None:
        """Set a list or quote marker, or use an empty marker for body text."""
        self._structure(change_block(self.view, self.selection, marker))

    def indent_line(self, *, outdent: bool = False) -> None:
        """Nest a list item or indent plain prose within CommonMark's limit."""
        run = self.view.run_at(self.selection.position)
        if run.block.depth:
            self.indent(outdent=outdent)
            return
        if run.cell or run.block.quote:
            raise ValueError("Choose a paragraph or list item")
        source = self.view.revision.source
        span = self.view.to_source(self.selection)
        a, b = sorted((span.anchor, span.position))
        start = source.rfind("\n", 0, a) + 1
        if "\n" in source[a:b]:
            raise ValueError("Choose one paragraph or indent multiple lines in Source")
        line = source[start:]
        spaces = len(line) - len(line.lstrip(" "))
        if (outdent and not spaces) or (not outdent and spaces >= _MAX_PROSE_INDENT):
            raise ValueError("No further prose indentation is available")
        width = max(0, spaces - 2) if outdent else min(_MAX_PROSE_INDENT, spaces + 2)

        def verify(view: ProseProjection) -> None:
            if not view.rich or view.text != self.view.text:
                raise ValueError("Indent this structure in Source")

        self._commit(
            Replacement(start, start + spaces, " " * width),
            _shift(span, width - spaces),
            verify,
        )

    def indent(self, *, outdent: bool = False) -> None:
        """Indent or promote the current list item and its descendants."""
        self._structure(nest_item(self.view, self.selection, outdent=outdent))

    def ordinary_link(self, href: str | None) -> None:
        """Set, update or remove an ordinary link without invoking WikiLink resolution."""
        self._wrap(Wrapper.ordinary(href) if href is not None else None, code=False)

    def inline_code(self) -> None:
        """Toggle literal code around a single selection."""
        run, a, b = self._range()
        text = self.view.revision.source[a:b]
        self._wrap(None if run.wrapper else Wrapper.code(text), code=True)

    def _wrap(self, wrapper: Wrapper | None, *, code: bool) -> None:
        run, a, b = self._range()
        if not self.view.rich or run.link or a == b:
            raise ValueError("Select a single prose range")
        previous = run.wrapper
        if previous and ((a, b) != (run.start, run.end) or bool(previous.href) == code):
            raise ValueError("Select the entire matching span")
        if not previous and not wrapper:
            raise ValueError("No matching span")
        if previous and wrapper and wrapper.href:
            wrapper = previous.retarget(wrapper.href)
        body = self.view.revision.source[a:b]
        prefix = wrapper.prefix if wrapper else ""
        suffix = wrapper.suffix if wrapper else ""
        if previous:
            a -= len(previous.prefix)
            b += len(previous.suffix)
        delta = len(prefix) - (len(previous.prefix) if previous else 0)
        after = _shift(self.view.to_source(self.selection), delta)

        def verify(view: ProseProjection) -> None:
            if not view.rich or view.text != self.view.text:
                raise ValueError("Operation would change the visible text")
            updated = view.run_at(min(self.selection.position, self.selection.anchor))
            if updated.wrapper != wrapper:
                raise ValueError("Unrepresentable inline formatting")

        self._commit(Replacement(a, b, prefix + body + suffix), after, verify)

    def _edit_wrapper(self, run: Run, a: int, b: int, text: str) -> None:
        wrapper = run.wrapper
        assert wrapper
        source = self.view.revision.source
        if run.cell:
            text = text.replace("|", "\\|")
        body = source[run.start : a] + text + source[b : run.end]
        start = run.start - len(wrapper.prefix)
        end = run.end + len(wrapper.suffix)
        if not body:
            start, end = self._unwrap(run, start, end)
            self._commit(Replacement(start, end, ""), Selection(start, start))
            return
        if not wrapper.href:
            required = Wrapper.code(body)
            if len(required.prefix.rstrip()) > len(
                wrapper.prefix.rstrip()
            ) or required.prefix.endswith(" ") != wrapper.prefix.endswith(" "):
                wrapper = required
        caret = start + len(wrapper.prefix) + a - run.start + len(text)
        replacement = wrapper.prefix + body + wrapper.suffix

        def verify(view: ProseProjection) -> None:
            if not any(
                r.wrapper == wrapper
                and r.start == start + len(wrapper.prefix)
                and view.text[r.visual : r.stop]
                == (body.replace("\\|", "|") if run.cell else body)
                for r in view.runs
            ):
                raise ValueError("Edit would break the link or code span")

        self._commit(
            Replacement(start, end, replacement), Selection(caret, caret), verify
        )
