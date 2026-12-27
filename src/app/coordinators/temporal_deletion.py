"""Main-thread confirmation of worker-reported event anchor dependencies."""

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from src.commands.event_commands import DeleteEventCommand
from src.core.calendar import CalendarConverter
from src.core.event_binding import format_moment

# Longer lists stay complete behind "Show Details" so the dialog fits the screen.
_VISIBLE_LINES = 16


def confirm_temporal_deletion(
    data: dict[str, Any], parent: QWidget | None
) -> DeleteEventCommand | None:
    """Build a confirmed retry only after showing the actual dependency snapshot."""
    dependencies = data["temporal_dependencies"]
    dialog = QMessageBox(parent)
    dialog.setWindowTitle("Delete an event used by chronology?")
    dialog.setIcon(QMessageBox.Icon.Warning)
    dialog.setText(
        f"{data['event_name']} anchors {len(dependencies)} temporal dependencies."
    )
    dialog.setInformativeText(
        "Attached relations will be removed. Other references will remain unresolved until the event is restored or their dates are changed. You can undo this deletion."
    )
    dialog.setDetailedText("\n".join(dependencies))
    dialog.setStandardButtons(
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel
    )
    dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
    if dialog.exec() != QMessageBox.StandardButton.Yes:
        return None
    return DeleteEventCommand(str(data["event_id"]), dependencies)


def linked_border_lines(
    links: list[dict[str, Any]], converter: CalendarConverter | None
) -> list[str]:
    """List followed borders and paths under the map that shows them."""
    lines: list[str] = []
    current = None
    for link in links:
        if link["map_id"] != current:
            current = link["map_id"]
            lines.append(f"Map: {link['map_name']}")
        kind = "Path" if link["feature_type"] == "path" else "Border"
        moment = format_moment(link["date"], converter)
        lines.append(f"    {kind} of {link['name']}, from {moment}")
    return lines


def confirm_linked_borders_deletion(
    data: dict[str, Any],
    parent: QWidget | None,
    converter: CalendarConverter | None,
) -> DeleteEventCommand | None:
    """Show which borders lose their link; deletion is never refused."""
    lines = linked_border_lines(data["linked_borders_review"], converter)
    dialog = QMessageBox(parent)
    dialog.setWindowTitle("Delete an event that borders follow?")
    dialog.setIcon(QMessageBox.Icon.Warning)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(f"Delete {data['event_name']}?")
    shown = lines[:_VISIBLE_LINES]
    if len(lines) > len(shown):
        shown.append("… Show Details lists all of them.")
        dialog.setDetailedText("\n".join(lines))
    dialog.setInformativeText(
        "These keep their dates and lose the link to the event. "
        "You can undo this deletion.\n\n" + "\n".join(shown)
    )
    delete = dialog.addButton("Delete Event", QMessageBox.ButtonRole.DestructiveRole)
    cancel = dialog.addButton(QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(cancel)
    dialog.setEscapeButton(cancel)
    dialog.exec()
    if dialog.clickedButton() is not delete:
        return None
    return DeleteEventCommand(str(data["event_id"]))
