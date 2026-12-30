"""Shortcut Manager Module.

Provides keyboard shortcut management and metadata.
"""

from dataclasses import dataclass
from typing import Any

from PySide6.QtGui import QKeySequence


@dataclass
class KeyboardShortcut:
    """Represents a keyboard shortcut with metadata."""

    name: str
    sequence: str
    description: str

    @property
    def key_sequence(self) -> QKeySequence:
        """Returns the QKeySequence object."""
        return QKeySequence(self.sequence)

    @property
    def tooltip(self) -> str:
        """Returns a standardized tooltip string."""
        return f"{self.description} ({self.sequence})"


class ShortcutManager:
    """Centralized manager for application keyboard shortcuts."""

    # Edit Actions
    UNDO = KeyboardShortcut("Undo", "Ctrl+Z", "Undo last action")
    REDO = KeyboardShortcut("Redo", "Ctrl+Y", "Redo last action")

    CREATE_EVENT = KeyboardShortcut("Create Event", "Ctrl+E", "Create a new event")

    CREATE_ENTITY = KeyboardShortcut("Create Entity", "Ctrl+I", "Create a new entity")

    CREATE_MAP = KeyboardShortcut("Create Map", "Ctrl+M", "Create a new map")

    # Search & Navigation
    NEXT_PANEL_REGION = KeyboardShortcut(
        "Next panel region", "F6", "Move to the next visible panel region"
    )
    PREVIOUS_PANEL_REGION = KeyboardShortcut(
        "Previous panel region", "Shift+F6", "Move to the previous visible panel region"
    )
    FIND = KeyboardShortcut("Find", "Ctrl+F", "Find text in document")
    NAVIGATE_LINK = KeyboardShortcut(
        "Navigate Link", "Ctrl+Click", "Open linked entity or event"
    )

    # Drag & Drop
    DROP_CHOOSE_TYPE = KeyboardShortcut(
        "Choose Relation Type", "Shift+Drop", "Choose relation type on drop"
    )

    # Formatting Shortcuts (WikiTextEdit)
    FORMAT_BOLD = KeyboardShortcut("Bold", "Ctrl+B", "Toggle bold")
    FORMAT_ITALIC = KeyboardShortcut("Italic", "Ctrl+I", "Toggle italic")
    FORMAT_H1 = KeyboardShortcut("Heading 1", "Ctrl+1", "Set text to Heading 1")
    FORMAT_H2 = KeyboardShortcut("Heading 2", "Ctrl+2", "Set text to Heading 2")
    FORMAT_H3 = KeyboardShortcut("Heading 3", "Ctrl+3", "Set text to Heading 3")
    FORMAT_BODY = KeyboardShortcut("Body Text", "Ctrl+0", "Reset to body text")

    # Outline Shortcuts (Longform)
    OUTLINE_PROMOTE = KeyboardShortcut(
        "Promote Item", "Ctrl+[", "Promote item in outline"
    )
    OUTLINE_DEMOTE = KeyboardShortcut("Demote Item", "Ctrl+]", "Demote item in outline")

    # General
    HELP = KeyboardShortcut("Help", "F1", "Help for current task")
    EXPLAIN_CONTROL = KeyboardShortcut(
        "Explain Control", "Shift+F1", "Explain the control under the pointer"
    )
    EXPLAIN_FOCUSED_CONTROL = KeyboardShortcut(
        "Explain Focused Control", "Ctrl+Shift+F1", "Explain the focused control"
    )
    DESELECT = KeyboardShortcut("Deselect/Cancel", "Esc", "Deselect items or cancel")

    EXIT_CAPTURE = KeyboardShortcut(
        "Exit Capture Mode", "Ctrl+Shift+F11", "Restore the normal window"
    )

    # Map
    MAP_PAN = KeyboardShortcut("Pan Map", "Space", "Hold Space + drag to pan the map")

    @classmethod
    def get_tooltip(cls, shortcut: KeyboardShortcut) -> str:
        """Helper to get tooltip for a shortcut."""
        return shortcut.tooltip

    @staticmethod
    def check_event(event: Any, shortcut: KeyboardShortcut) -> bool:
        """Checks if a QKeyEvent matches a shortcut.

        Args:
            event: The QKeyEvent to check.
            shortcut: The KeyboardShortcut to match against.

        Returns:
            bool: True if it matches.
        """
        if hasattr(event, "keyCombination"):
            # Qt 6.0+
            event_seq = QKeySequence(event.keyCombination())
        else:
            # Fallback for older versions or if keyCombination is missing
            # Combine modifiers and key to an integer
            try:
                # Try to get integer value if it's an enum
                mod_val = event.modifiers().value
            except AttributeError:
                mod_val = int(event.modifiers())

            event_seq = QKeySequence(mod_val | event.key())

        return (
            event_seq.matches(shortcut.key_sequence)
            == QKeySequence.SequenceMatch.ExactMatch
        )
