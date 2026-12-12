"""Exact single-run wrappers for ordinary Markdown links and inline code."""

import re
from dataclasses import dataclass

from markdown_it.helpers import parseLinkDestination
from markdown_it.token import Token

from src.core.markdown_html import is_safe_url


@dataclass(frozen=True)
class Wrapper:
    """Delimiters outside editable text. Only ordinary links carry an href."""

    prefix: str
    suffix: str
    href: str = ""

    @classmethod
    def ordinary(cls, href: str) -> "Wrapper":
        """Create an explicit destination using the shared URL policy."""
        if not is_safe_url(href) or any(c in href for c in "<>"):
            raise ValueError("Unsupported link destination")
        destination = f"<{href}>" if "(" in href or ")" in href else href
        return cls("[", f"]({destination})", href)

    def retarget(self, href: str) -> "Wrapper":
        """Replace only the destination, keeping any title and authored spacing."""
        if self.href == href:
            return self
        replacement = Wrapper.ordinary(href)
        start = 2
        while self.suffix[start] in " \t":
            start += 1
        old = parseLinkDestination(self.suffix, start, len(self.suffix))
        if not old.ok:
            raise ValueError("Unmapped link destination")
        destination = replacement.suffix[2:-1]
        if self.suffix[start] == "<":
            destination = f"<{href}>"
        suffix = self.suffix[:start] + destination + self.suffix[old.pos :]
        return Wrapper(self.prefix, suffix, href)

    @classmethod
    def code(cls, text: str) -> "Wrapper":
        """Choose a delimiter longer than every literal backtick run."""
        if not text or "\n" in text or "\r" in text:
            raise ValueError("Inline code needs one nonempty line")
        width = max((len(t) for t in re.findall(r"`+", text)), default=0) + 1
        pad = (
            text.startswith("`")
            or text.endswith("`")
            or (text.startswith(" ") and text.endswith(" ") and bool(text.strip(" ")))
        )
        prefix = "`" * width + (" " if pad else "")
        return cls(prefix, prefix[::-1])


def existing_link(
    raw: str, children: list[Token], index: int, pos: int
) -> tuple[str, Wrapper]:
    """Accept only a single literal label and a parser-confirmed destination."""
    opening = children[index]
    href = str(opening.attrGet("href") or "")
    if opening.markup or not is_safe_url(href) or index + 2 >= len(children):
        raise ValueError("Nonliteral or unsupported link")
    label, closing = children[index + 1 : index + 3]
    end = closing.meta.get("kraken_link_end")
    if label.type != "text" or closing.type != "link_close" or end is None:
        raise ValueError("Use Source for composite labels")
    suffix = raw[pos + 1 + len(label.content) : end]
    if not raw.startswith("[", pos) or not suffix.startswith("](") or "\n" in suffix:
        raise ValueError("Unsupported destination spelling")
    return label.content, Wrapper("[", suffix, href)


def existing_code(raw: str, child: Token, pos: int) -> tuple[str, Wrapper]:
    """Account for CommonMark's optional single padding space on both sides."""
    mark = child.markup
    for prefix in (mark, mark + " "):
        if raw.startswith(prefix + child.content + prefix[::-1], pos):
            return child.content, Wrapper(prefix, prefix[::-1])
    raise ValueError("Transformed code span")
