"""Exact Markdown source and reversible edits for one authoring session.

All ranges are half-open Python string offsets in the transaction's input.
Only the resulting selection uses output coordinates. A snapshot is also
the capability to edit that exact revision of that particular document.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from src.core.markdown_content import ParsedMarkdownContent, parse_content

_BMP_END = 0xFFFF


def _check(offset: int, length: int) -> None:
    if type(offset) is not int or not 0 <= offset <= length:
        raise ValueError(f"Invalid offset {offset!r} for length {length}")


@dataclass(frozen=True)
class Selection:
    """Keep the anchor distinct from the moving endpoint, even in reverse."""

    anchor: int
    position: int

    def validate(self, length: int) -> None:
        """Check both endpoints against the corresponding source length."""
        _check(self.anchor, length)
        _check(self.position, length)


@dataclass(frozen=True)
class Replacement:
    """Replace source[start:end] with literal text, without normalization."""

    start: int
    end: int
    text: str


class Utf16Offsets:
    """Index the same string in code points and UTF-16, excluding split pairs."""

    def __init__(self, text: str) -> None:
        """Record only characters requiring a surrogate pair."""
        self._length = len(text)
        self._wide = [i for i, char in enumerate(text) if ord(char) > _BMP_END]
        self._splits = [i + n + 1 for n, i in enumerate(self._wide)]

    def to_utf16(self, index: int) -> int:
        """Convert a Python boundary to a UTF-16 boundary."""
        _check(index, self._length)
        return index + bisect_left(self._wide, index)

    def from_utf16(self, offset: int) -> int:
        """Reject positions inside a surrogate pair instead of rounding."""
        _check(offset, self._length + len(self._wide))
        count = bisect_left(self._splits, offset)
        if count < len(self._splits) and self._splits[count] == offset:
            raise ValueError("Offset splits a UTF-16 surrogate pair")
        return offset - count


@dataclass(frozen=True, eq=False)
class Revision:
    """Immutable source identity. Views must treat cached parser tokens as borrowed."""

    number: int
    source: str
    selection: Selection

    @cached_property
    def parsed(self) -> ParsedMarkdownContent:
        """Parse lazily once for projection and semantic source positions."""
        return parse_content(self.source, source_positions=True)

    @cached_property
    def offsets(self) -> Utf16Offsets:
        """Index exact source, including its original newline spelling."""
        return Utf16Offsets(self.source)


@dataclass(frozen=True)
class _Change:
    forward: tuple[Replacement, ...]
    inverse: tuple[Replacement, ...]
    before: Selection
    after: Selection


def _splice(
    source: str, edits: tuple[Replacement, ...]
) -> tuple[str, tuple[Replacement, ...]]:
    """Build both directions in one pass. Equal insertion points follow input order."""
    cursor = shift = 0
    parts: list[str] = []
    inverse = []
    for edit in edits:
        _check(edit.start, len(source))
        _check(edit.end, len(source))
        if not cursor <= edit.start <= edit.end:
            raise ValueError("Ranges must be ordered, disjoint and forward")
        parts.extend((source[cursor : edit.start], edit.text))
        start = edit.start + shift
        end = start + len(edit.text)
        inverse.append(Replacement(start, end, source[edit.start : edit.end]))
        shift = end - edit.end
        cursor = edit.end
    parts.append(source[cursor:])
    return "".join(parts), tuple(inverse)


class MarkdownDocument:
    """One history across presentations. Store changed fragments, not projections."""

    def __init__(self, source: str, *, history_limit: int = 256) -> None:
        """Open an independent document with a bounded transaction count."""
        if history_limit < 1:
            raise ValueError("History must retain at least one transaction")
        self._current = Revision(0, source, Selection(0, 0))
        self._undo: deque[_Change] = deque(maxlen=history_limit)
        self._redo: deque[_Change] = deque(maxlen=history_limit)
        self._typing: Revision | None = None

    def group_typing(self, base: Revision | None) -> None:
        """Join adjacent keyboard insertions without delaying revision publication."""
        if base is None or base is self.current or not self._undo:
            self._typing = None
            return
        previous = self._typing
        self._typing = self.current
        if previous is not base or len(self._undo) == 1:
            return
        first, last = self._undo[-2], self._undo[-1]
        if len(first.forward) != 1 or len(last.forward) != 1:
            return
        a, b = first.forward[0], last.forward[0]
        # Filling a blank paragraph may have supplied a trailing separator.
        # Subsequent typing belongs before it, within the same undo gesture.
        offset = b.start - a.start
        if (
            a.start != a.end
            or b.start != b.end
            or not 0 <= offset <= len(a.text)
            or a.text[offset:].strip("\r\n")
            or first.after != last.before
        ):
            return
        self._undo.pop()
        self._undo[-1] = _Change(
            (Replacement(a.start, a.end, a.text[:offset] + b.text + a.text[offset:]),),
            (Replacement(a.start, a.start + len(a.text) + len(b.text), ""),),
            first.before,
            last.after,
        )

    @property
    def current(self) -> Revision:
        """Return the revision required for the next mutation."""
        return self._current

    @property
    def can_undo(self) -> bool:
        """Whether the session retains a prior change."""
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        """Whether an undone change remains on this branch."""
        return bool(self._redo)

    def _require_current(self, base: Revision) -> None:
        if base is not self.current:
            raise ValueError("Stale or foreign Markdown revision")

    def apply(
        self,
        base: Revision,
        edits: tuple[Replacement, ...],
        *,
        before: Selection,
        after: Selection,
        validate: Callable[[Revision], None] | None = None,
    ) -> Revision:
        """Commit a complete gesture atomically. Navigation alone stays view-local."""
        self._require_current(base)
        before.validate(len(base.source))
        forward = tuple(edits)
        source, inverse = _splice(base.source, forward)
        after.validate(len(source))
        if source == base.source:
            return base
        candidate = Revision(base.number + 1, source, after)
        if validate is not None:
            validate(candidate)
            self._require_current(base)
        self._undo.append(_Change(forward, inverse, before, after))
        self._redo.clear()
        self._current = candidate
        return self.current

    def undo(self, base: Revision) -> Revision:
        """Restore the pre-edit selection in a fresh revision."""
        self._require_current(base)
        if self._undo:
            change = self._undo[-1]
            source, _ = _splice(base.source, change.inverse)
            self._redo.append(self._undo.pop())
            self._current = Revision(base.number + 1, source, change.before)
        return self.current

    def redo(self, base: Revision) -> Revision:
        """Replay the original gesture without reinterpreting its Markdown."""
        self._require_current(base)
        if self._redo:
            change = self._redo[-1]
            source, _ = _splice(base.source, change.forward)
            self._undo.append(self._redo.pop())
            self._current = Revision(base.number + 1, source, change.after)
        return self.current
