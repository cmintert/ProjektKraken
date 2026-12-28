"""Plain text that stays readable in narrow panels."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


def wrapping_label(text: str) -> QLabel:
    """Show authored or technical text without markup, also with long IDs."""
    label = QLabel(re.sub(r"(\S{20})(?=\S)", r"\1" + chr(0x200B), text))
    label.setAccessibleName(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label
