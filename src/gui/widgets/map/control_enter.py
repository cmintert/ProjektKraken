"""Keep Enter with the focused control while a map edit session is open."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QWidget


def handle_control_enter(event: QKeyEvent, receiver: QWidget, canvas: QWidget) -> bool:
    """Handle an Enter press that a control inside the receiver passed on.

    Buttons and pickers leave Enter to their parents, where an edit session would
    read it as Confirm. Only the canvas may confirm a session.

    Args:
        event: The key press that reached the receiver.
        receiver: The widget handling the press.
        canvas: The map view, whose own Enter confirms the session.

    Returns:
        True when the press belonged to a control or was a held-key repeat.
    """
    if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        return False
    if event.isAutoRepeat():
        # A held key must not run on into the step that the first press opened.
        event.accept()
        return True
    focused = QApplication.focusWidget()
    if focused is None or focused is canvas or not receiver.isAncestorOf(focused):
        return False
    event.accept()
    if isinstance(focused, QAbstractButton):
        focused.click()
    elif isinstance(focused, QComboBox):
        focused.showPopup()
    return True
