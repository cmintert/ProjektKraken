"""Source-preserving Markdown extensions shared by readers and writers."""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from html import escape

from markdown_it.rules_inline import StateInline
from markdown_it.token import Token

from src.core.markdown_source import original_line_starts

ICONS = dict(
    note="✎",
    abstract="☷",
    info="ⓘ",
    todo="☐",
    tip="✧",
    success="✓",
    question="?",
    warning="⚠",
    failure="✕",
    danger="ϟ",
    bug="⚙",
    example="≡",
    quote="❝",
)
ALIASES = dict(
    summary="abstract",
    tldr="abstract",
    hint="tip",
    important="tip",
    check="success",
    done="success",
    help="question",
    faq="question",
    caution="warning",
    attention="warning",
    fail="failure",
    missing="failure",
    error="danger",
    cite="quote",
)
HEADER = re.compile(r"\[!([\w-]+)\]([+-]?)(?:[ \t]+|(?=\n|$))")
TASK = re.compile(r"\[([ xX])\](?:[ \t]+|(?=\n|$))")


@dataclass(frozen=True)
class Annotation:
    """Physical line interval and exact editable prefix in the original text."""

    first: int
    limit: int
    start: int
    stop: int
    kind: str
    fold: str = ""
    title: str = ""
    checked: bool | None = None

    @property
    def icon(self) -> str:
        """Return the built-in icon, including aliases."""
        return ICONS.get(ALIASES.get(self.kind, self.kind), ICONS["note"])


def annotate(tokens: list[Token], source: str) -> tuple[Annotation, ...]:
    """Index only real list items and blockquotes identified by the parser."""
    if "[!" not in source and not any(
        marker in source for marker in ("[ ]", "[X]", "[x]")
    ):
        return ()
    starts = original_line_starts(source)
    result = []
    stack: list[Annotation | None] = []
    for i, token in enumerate(tokens):
        if token.type == "blockquote_close":
            item = stack.pop()
            if item:
                token.meta["end_callout"] = item
            continue
        if token.type == "blockquote_open":
            stack.append(None)
        if token.type not in {"blockquote_open", "list_item_open"} or not token.map:
            continue
        if tokens[i + 1].type != "paragraph_open":
            continue
        inline = tokens[i + 2]
        first, limit = token.map
        if not inline.map or inline.map[0] != first:
            continue
        item = _annotation(
            inline, source, starts[first], first, limit, token.type == "blockquote_open"
        )
        if item:
            inline.meta["annotation"] = item
            result.append(item)
            if item.checked is None:
                stack[-1] = item
                token.meta["callout"] = item
    return tuple(result)


def _annotation(
    token: Token, source: str, base: int, first: int, limit: int, quote: bool
) -> Annotation | None:
    match = (HEADER if quote else TASK).match(token.content)
    if not match or not token.children or token.children[0].type != "text":
        return None
    limit_pos = source.find("\n", base)
    line = source[base : limit_pos if limit_pos >= 0 else len(source)].rstrip("\r")
    offset = line.find(match[0])
    if offset < 0 or not token.children[0].content.startswith(match[0]):
        return None
    start = base + offset
    stop = start + match.end()
    if quote:
        return Annotation(
            first,
            limit,
            start,
            stop,
            match[1].lower(),
            match[2],
            token.content[match.end() :].partition("\n")[0],
        )
    return Annotation(first, limit, start, stop, "task", checked=match[1] != " ")


def highlight(state: StateInline, silent: bool) -> bool:
    """Only pair unescaped delimiters within a single line of ordinary text."""
    pos = state.pos
    if not state.src.startswith("==", pos) or (pos and state.src[pos - 1] in "=\\"):
        return False
    end = state.src.find("==", pos + 2, state.posMax)
    body = state.src[pos + 2 : end]
    if (
        end < 0
        or not body
        or body.strip() != body
        or re.search(r"[\n\r\[\]*_~\x60<\\=]", body)
    ):
        return False
    if state.src.startswith("=", end + 2):
        return False
    if not silent:
        state.push("mark_open", "mark", 1).markup = "=="
        state.push("text", "", 0).content = body
        state.push("mark_close", "mark", -1).markup = "=="
    state.pos = end + 2
    return True


def output_tokens(tokens: tuple[Token, ...], interactive: bool) -> list[Token]:
    """Build destination markup without changing borrowed editor tokens."""
    if not any("annotation" in t.meta for t in tokens):
        return list(tokens)
    result = deepcopy(list(tokens))
    for index, token in enumerate(result):
        if item := token.meta.get("callout"):
            if interactive and item.fold:
                token.tag = "details"
                if item.fold == "+":
                    token.attrSet("open", "open")
        elif item := token.meta.get("end_callout"):
            if interactive and item.fold:
                token.tag = "details"
        elif item := token.meta.get("annotation"):
            if interactive and item.fold:
                result[index - 1].hidden = True
                result[index + 1].hidden = True
            _body(token, item, interactive)
    return result


def _body(token: Token, item: Annotation, interactive: bool) -> None:
    children = token.children or []
    children[0].content = children[0].content[item.stop - item.start :]
    if item.checked is not None:
        children[0].content = ("☑ " if item.checked else "☐ ") + children[0].content
        return
    tag = "summary" if interactive and item.fold else "strong"
    split = next(
        (i for i, t in enumerate(children) if t.type in {"softbreak", "hardbreak"}),
        len(children),
    )
    prefix = Token("generated_heading", "", 0)
    prefix.content = f"<{tag}>{item.icon} " + (
        "" if item.title else escape(item.kind.title())
    )
    suffix = Token("generated_heading", "", 0)
    suffix.content = f"</{tag}>"
    tail = split + 1 if interactive and item.fold else split
    token.children = [prefix, *children[:split], suffix, *children[tail:]]
