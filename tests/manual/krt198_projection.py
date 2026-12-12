"""Phase 0 control and Phase 1 document. Run explicitly with offscreen pytest."""

from dataclasses import dataclass
from time import perf_counter

import pytest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QAccessible, QInputMethodEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTextEdit

from src.core.markdown_content import (
    RenderTarget,
    extract_wikilinks,
    parse_content,
    render_content,
)
from src.core.markdown_document import (
    MarkdownDocument,
    Replacement,
    Selection,
    Utf16Offsets,
)
from src.gui.widgets.wiki_text_edit import WikiTextEdit

TARGET = "id:550e8400-e29b-41d4-a716-446655440000"
SAMPLE = (
    "# Expedition\n\n\nThe 🌒 northern expedition began.\n\n"
    "- Supplies\n  - Water\n  - **Medical equipment**\n"
    f"  - [[{TARGET}|Aldric]]\n\n"
    "> Nobody returned unchanged.\n\n"
    "| Location | Status |\n| --- | --- |\n| Water | Unknown |\n\n"
    "The expedition ended at dusk. 🌒\n"
)


def units(text):
    return len(text.encode("utf-16-le")) // 2


def index(text, offset):
    return len(text.encode("utf-16-le")[: 2 * offset].decode("utf-16-le"))


@dataclass(frozen=True)
class Run:
    source: int
    visual: int
    size: int


def runs(parsed, plain):
    """Fixture grammar only. Check both gaps, never search past skipped prose."""
    tracked = "kraken_source_positions" in parsed.environment
    links = iter(parsed.occurrences if tracked else extract_wikilinks(parsed.source))
    src = dst = 0
    for token in parsed.tokens:
        if token.type != "inline":
            continue
        local = 0
        for child in token.children:
            if child.type in {"strong_open", "strong_close", "em_open", "em_close"}:
                continue
            text = child.content
            if not text:
                continue
            if child.type == "kraken_wikilink":
                link = next(links)
                assert link.explicit_label and link.label == text
                start = link.span[1] - 2 - len(text)
                assert link.span[0] >= src
                assert not parsed.source[src : link.span[0]].strip(" \n-*")
                src = link.span[1]
                local = child.meta["end"]
            elif child.type == "text":
                if tracked:
                    pos = token.content.index(text, local)
                    local = pos + len(text)
                    start, _ = parsed.inline_range(token, pos, local)
                else:
                    start = parsed.source.index(text, src)
                assert not parsed.source[src:start].strip(" \n#*>|-:")
                src = start + len(text)
            else:
                raise ValueError(child.type)
            pos = plain.index(text, dst)
            assert not plain[dst:pos].strip()
            assert parsed.source[start : start + len(text)] == text
            yield Run(start, pos, len(text))
            dst = pos + len(text)
    assert not plain[dst:].strip() and not parsed.source[src:].strip(" \n*|")


class Probe:
    """Observe one completed Qt edit at a time, then rebuild from source."""

    def __init__(self, view, source=SAMPLE):
        self.view = view
        self.view.setUndoRedoEnabled(False)
        self.history = [source]
        self.spans = []
        self.step = 0
        self.rich = True
        self.changes = []
        changes = self.changes
        view.document().contentsChange.connect(lambda *change: changes.append(change))
        self.project()

    @property
    def source(self):
        return self.history[self.step]

    def parse(self):
        return parse_content(self.source)

    @property
    def can_redo(self):
        return self.step + 1 < len(self.history)

    def project(self):
        if self.rich:
            parsed = self.parse()
            parsed_at = perf_counter()
            self.view.setHtml(render_content(parsed, RenderTarget.EDITOR))
            rendered_at = perf_counter()
            try:
                self.mapping = list(runs(parsed, self.view.toPlainText()))
            except ValueError:
                self.rich = False
                self.project()
                return
            self.stages = parsed_at, rendered_at
        else:
            self.view.setPlainText(self.source)
            self.mapping = [Run(0, 0, len(self.source))]
        self.plain = self.view.toPlainText()
        self.changes.clear()

    def translate(self, a, b, *, to_source):
        offsets = set()
        for run in self.mapping:
            origin = run.visual if to_source else run.source
            if origin <= min(a, b) and max(a, b) <= origin + run.size:
                offsets.add((run.source - run.visual) * (1 if to_source else -1))
        if len(offsets) != 1:
            raise ValueError("unmapped or ambiguous boundary")
        delta = offsets.pop()
        return a + delta, b + delta

    def select(self, a, b):
        start, end = self.translate(a, b, to_source=False)
        cursor = self.view.textCursor()
        cursor.setPosition(units(self.plain[:start]))
        cursor.setPosition(units(self.plain[:end]), QTextCursor.MoveMode.KeepAnchor)
        self.view.setTextCursor(cursor)

    def selection(self):
        cursor = self.view.textCursor()
        return self.translate(
            index(self.plain, cursor.anchor()),
            index(self.plain, cursor.position()),
            to_source=True,
        )

    def toggle(self):
        span = self.selection()
        self.rich = not self.rich
        self.project()
        self.select(*span)

    def travel(self, delta):
        assert delta in {-1, 1} and 0 <= self.step + delta < len(self.history)
        before, after = self.spans[min(self.step, self.step + delta)]
        self.step += delta
        self.project()
        self.select(*(before if delta < 0 else after))

    def replace(self, start, end, text):
        updated = self.source[:start] + text + self.source[end:]
        caret = start + len(text)
        self.spans[self.step :] = [((start, end), (caret, caret))]
        self.step += 1
        self.history[self.step :] = [updated]
        self.project()

    def settle(self, commit=None):
        """Caller supplies an event boundary. Reject unhandled multi-change edits."""
        try:
            [(pos, removed, added)] = self.changes
            after = self.view.toPlainText()
            i, j = index(self.plain, pos), index(self.plain, pos + removed)
            inserted = after[index(after, pos) : index(after, pos + added)]
            assert self.plain[:i] + inserted + self.plain[j:] == after
            if commit is not None:
                # Qt may invalidate a whole paragraph. Verify the preedit anchor.
                i, inserted = commit
                j = i
                assert self.plain[:i] + inserted + self.plain[i:] == after
            start, end = self.translate(i, j, to_source=True)
        except ValueError:
            self.project()
            raise
        self.replace(start, end, inserted)
        caret = start + len(inserted)
        try:
            self.select(caret, caret)
        except ValueError:
            # CommonMark can elide newly exposed terminal spaces.
            self.rich = False
            self.project()
            self.select(caret, caret)


class DocumentProbe(Probe):
    """Run the same Qt inputs with source-owned history and parser offsets."""

    def __init__(self, view, source=SAMPLE):
        self.document = MarkdownDocument(source)
        super().__init__(view, source)

    @property
    def source(self):
        return self.document.current.source

    @property
    def can_redo(self):
        return self.document.can_redo

    def parse(self):
        return self.document.current.parsed

    def travel(self, delta):
        move = self.document.undo if delta < 0 else self.document.redo
        selection = move(self.document.current).selection
        self.project()
        self.select(selection.anchor, selection.position)

    def replace(self, start, end, text):
        caret = start + len(text)
        self.document.apply(
            self.document.current,
            (Replacement(start, end, text),),
            before=Selection(start, end),
            after=Selection(caret, caret),
        )
        self.project()

    def selection(self):
        cursor = self.view.textCursor()
        offsets = Utf16Offsets(self.plain)
        return self.translate(
            offsets.from_utf16(cursor.anchor()),
            offsets.from_utf16(cursor.position()),
            to_source=True,
        )


@pytest.fixture(params=[Probe, DocumentProbe])
def probe(qtbot, request):
    view = QTextEdit()
    qtbot.addWidget(view)
    return request.param(view)


def test_current_editor_control(qtbot, record_property):
    view = WikiTextEdit()
    qtbot.addWidget(view)
    source = "Before\n\n\n| X | Y |\n| --- | --- |\n| a | b |\n\nAfter"
    view.set_wiki_text(source)
    assert view.get_wiki_text() == source
    view.editor.moveCursor(QTextCursor.MoveOperation.End)
    view.editor.insertPlainText(" edited")
    result = view.get_wiki_text()
    record_property("control", result)
    assert result.endswith("After edited")
    view.editor.undo()
    assert view.get_wiki_text() == source


@pytest.mark.parametrize("word", ["🌒 northern", "Medical", "Aldric", "Unknown"])
def test_backward_selection(probe, word):
    i = SAMPLE.index(word)
    span = i + len(word), i
    probe.select(*span)
    for _ in range(2):
        assert probe.view.textCursor().selectedText() == word
        assert probe.selection() == span
        probe.toggle()
    assert probe.selection() == span and probe.source == SAMPLE


@pytest.mark.parametrize("word", ["equipment", "Aldric", "Unknown", "Nobody", "dusk"])
def test_native_replacement(probe, word, tmp_path, qtbot):
    i = SAMPLE.index(word)
    probe.select(i, i + len(word))
    for key in "New":
        QTest.keyClicks(probe.view, key)
        probe.settle()
    expected = SAMPLE.replace(word, "New")
    assert probe.source == expected
    assert extract_wikilinks(expected)[0].target == TARGET
    path = tmp_path / "note.md"
    path.write_bytes(probe.source.encode())
    view = QTextEdit()
    qtbot.addWidget(view)
    reopened = type(probe)(view, path.read_bytes().decode())
    assert reopened.rich and probe.rich
    assert reopened.source == expected and reopened.plain == probe.plain
    assert reopened.view.document().find("New").selectedText() == "New"


def test_unicode_delete_and_paste(probe):
    i = SAMPLE.rindex("🌒")
    probe.select(i + 1, i + 1)
    QTest.keyClick(probe.view, Qt.Key.Key_Backspace)
    probe.settle()
    assert probe.source == SAMPLE[:i] + SAMPLE[i + 1 :]
    assert not probe.rich and probe.selection() == (i, i)
    mime = QMimeData()
    mime.setText("月🌒")
    probe.view.insertFromMimeData(mime)
    probe.settle()
    assert probe.source == SAMPLE[:i] + "月" + SAMPLE[i:]


def test_unmapped_syntax_keeps_source(probe):
    i = SAMPLE.index("dusk")
    probe.select(i, i + 4)
    probe.view.insertPlainText("`code`")
    probe.settle()
    assert not probe.rich
    assert probe.view.toPlainText() == SAMPLE.replace("dusk", "`code`")
    assert probe.selection() == (i + 6, i + 6)


def test_rich_paste(probe):
    i = SAMPLE.index("dusk")
    probe.select(i, i)
    mime = QMimeData()
    mime.setText("月🌒")
    probe.view.insertFromMimeData(mime)
    probe.settle()
    assert probe.source == SAMPLE.replace("dusk", "月🌒dusk")
    assert probe.rich and probe.selection() == (i + 2, i + 2)


def test_composition(probe, qapp):
    i = SAMPLE.index("dusk")
    probe.select(i, i)
    anchor = index(probe.plain, probe.view.textCursor().position())
    qapp.sendEvent(probe.view, QInputMethodEvent("に", []))
    assert probe.source == SAMPLE and probe.view.toPlainText() == probe.plain
    probe.changes.clear()
    commit = QInputMethodEvent()
    commit.setCommitString("日")
    qapp.sendEvent(probe.view, commit)
    probe.settle(commit=(anchor, commit.commitString()))
    assert probe.rich and probe.selection() == (i + 1, i + 1)
    assert probe.source == SAMPLE.replace("dusk", "日dusk")
    interface = QAccessible.queryAccessibleInterface(probe.view)
    assert interface.textInterface().characterCount() > 0


def test_shared_history(probe):
    i = SAMPLE.rindex("Water")
    probe.select(i, i + 5)
    assert probe.view.textCursor().currentTable() is not None
    QTest.keyClicks(probe.view, "X")
    probe.settle()
    first = SAMPLE[:i] + "X" + SAMPLE[i + 5 :]
    assert probe.source == first
    probe.toggle()
    QTest.keyClicks(probe.view, "Y")
    probe.settle()
    second = first[: i + 1] + "Y" + first[i + 1 :]
    probe.toggle()
    for delta, expected, span in [
        (-1, first, (i + 1, i + 1)),
        (-1, SAMPLE, (i, i + 5)),
        (1, first, (i + 1, i + 1)),
        (1, second, (i + 2, i + 2)),
    ]:
        probe.travel(delta)
        assert probe.source == expected
        assert probe.selection() == span
    probe.travel(-1)
    probe.replace(i, i + 1, "Z")
    assert not probe.can_redo


def test_structure(probe):
    i = SAMPLE.index("Water") + 5
    probe.select(i, i)
    assert probe.view.textCursor().currentList() is not None
    probe.replace(i, i, "\n  - Tea")
    probe.select(i + 5, i + 8)
    assert probe.view.textCursor().currentList().count() == 4
    a, b = probe.selection()
    probe.replace(a, b, "**Tea**")
    probe.select(a + 2, b + 2)
    assert probe.view.textCursor().charFormat().fontWeight() >= 700
    assert probe.source == SAMPLE.replace("Water\n", "Water\n  - **Tea**\n")


def test_cross_run_rejected(probe):
    cursor = probe.view.document().find("Medical equipment")
    cursor.setPosition(cursor.selectionEnd() + 2, QTextCursor.MoveMode.KeepAnchor)
    probe.view.setTextCursor(cursor)
    QTest.keyClicks(probe.view, "x")
    with pytest.raises(ValueError):
        probe.settle()
    assert probe.source == SAMPLE and "Medical equipment" in probe.view.toPlainText()


@pytest.mark.parametrize("copies", [1, 10, 50])
def test_projection_cost(qtbot, copies, record_property):
    view = QTextEdit()
    qtbot.addWidget(view)
    probe = Probe(view, (SAMPLE + "\n") * copies)
    timings = {"total": [], "parse": [], "render_and_qt": [], "map": []}
    for _ in range(11):
        start = perf_counter()
        probe.project()
        end = perf_counter()
        assert probe.rich
        parsed, rendered = probe.stages
        timings["total"].append(end - start)
        timings["parse"].append(parsed - start)
        timings["render_and_qt"].append(rendered - parsed)
        timings["map"].append(end - rendered)
    for name, samples in timings.items():
        record_property(name + "_median_ms", round(sorted(samples)[5] * 1000, 2))
    record_property("characters", len(probe.source))


@pytest.mark.parametrize("copies", [1, 10, 50])
def test_known_plain_typing(qtbot, copies, record_property):
    """Measure a known-safe run separately from its full correctness oracle."""
    view, oracle = QTextEdit(), QTextEdit()
    qtbot.addWidget(view)
    qtbot.addWidget(oracle)
    probe = DocumentProbe(view, (SAMPLE + "\n") * copies)
    caret = probe.source.rindex("dusk") + 2
    probe.select(caret, caret)
    local, full = [], []
    for key in "abcdefghijk":
        start = perf_counter()
        QTest.keyClicks(view, key)
        [(pos, removed, added)] = probe.changes
        probe.changes.clear()
        assert removed == 0 and added == 1
        assert view.textCursor().position() == pos + added
        current = probe.document.apply(
            probe.document.current,
            (Replacement(caret, caret, key),),
            before=Selection(caret, caret),
            after=Selection(caret + 1, caret + 1),
        )
        caret += 1
        local.append(perf_counter() - start)

        start = perf_counter()
        oracle.setHtml(render_content(current.parsed, RenderTarget.EDITOR))
        plain = oracle.toPlainText()
        mapping = list(runs(current.parsed, plain))
        full.append(perf_counter() - start)
        assert view.toHtml() == oracle.toHtml()
        assert [link.target for link in current.parsed.occurrences] == [TARGET] * copies
        run = next(r for r in mapping if r.source <= caret < r.source + r.size)
        assert view.textCursor().position() == units(
            plain[: run.visual + caret - run.source]
        )
    record_property("local_ms", round(sorted(local)[5] * 1000, 3))
    record_property("oracle_ms", round(sorted(full)[5] * 1000, 3))
