"""List and quotation structure from the profile parser's physical line maps."""

from __future__ import annotations

from dataclasses import dataclass, replace

from src.core.markdown_document import Revision

CONTAINERS = {
    f"{kind}_{edge}"
    for kind in ("ordered_list", "bullet_list", "list_item", "blockquote")
    for edge in ("open", "close")
}


@dataclass(frozen=True)
class Block:
    """Container metadata. Absolute character offsets stay on the projection."""

    quote: int = 0
    depth: int = 0
    group: int = -1
    first: int = -1
    limit: int = -1
    marker: str = ""
    number: int | None = None
    continuation: bool = False


def block_lines(revision: Revision) -> dict[int, Block]:
    """Overlay inner containers on outer ones, retaining continuation paragraphs."""
    lines: dict[int, Block] = {}
    lists: list[tuple[int, int | None]] = []
    for index, token in enumerate(revision.parsed.tokens):
        if token.type in {"ordered_list_close", "bullet_list_close"}:
            lists.pop()
        elif token.type in {"ordered_list_open", "bullet_list_open"}:
            start_number = (
                int(str(token.attrGet("start") or 0)) if "start" in token.attrs else 1
            )
            lists.append(
                (index, start_number if token.type == "ordered_list_open" else None)
            )
        elif token.type == "blockquote_open" and token.map:
            for line in range(*token.map):
                old = lines.get(line, Block())
                lines[line] = replace(old, quote=old.quote + 1)
        elif token.type == "list_item_open" and token.map:
            first, limit = token.map
            group, number = lists[-1]
            if number is not None:
                lists[-1] = (group, number + 1)
            for line in range(first, limit):
                old = lines.get(line, Block())
                if old.first == first:
                    raise ValueError("Multiple item markers on the same line")
                lines[line] = Block(
                    old.quote,
                    len(lists),
                    group,
                    first,
                    limit,
                    token.info + token.markup,
                    number,
                    line != first,
                )
    return lines
