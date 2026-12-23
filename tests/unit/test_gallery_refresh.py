from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWidgets import QWidget

from src.commands.base_command import CommandResult
from src.gui.widgets.gallery_widget import GalleryWidget


# Mock Worker to signal
class MockWorker(QObject):
    attachments_loaded = Signal(str, str, list)
    command_finished = Signal(object)

    def __init__(self):
        super().__init__()
        self.loads = []

    @Slot(str, str)
    def load_attachments(self, kind, owner_id):
        self.loads.append((kind, owner_id))


# Mock MainWindow
class MockMainWindow(QWidget):
    command_requested = Signal(object)

    def __init__(self):
        super().__init__()
        self.worker = MockWorker()


@pytest.fixture
def gallery_widget(qtbot):
    mw = MockMainWindow()
    widget = GalleryWidget(mw)
    qtbot.addWidget(widget)
    widget.set_owner("event", "e1")

    return widget, mw


@pytest.mark.real_qt_invoke
@pytest.mark.parametrize("kind", ["event", "entity"])
def test_editor_clear_skips_loads_and_recovers(kind, qtbot, qapp):
    from src.core.entities import Entity
    from src.core.events import Event
    from src.core.image_attachment import ImageAttachment
    from src.gui.widgets.entity_editor import EntityEditorWidget
    from src.gui.widgets.event_editor import EventEditorWidget

    host = MockMainWindow()
    qtbot.addWidget(host)
    if kind == "event":
        editor = EventEditorWidget(parent=host)
        load = editor.load_event
        records = [Event(id=i, name=i, lore_date=1) for i in ("first", "next")]
    else:
        editor = EntityEditorWidget(parent=host)
        load = editor.load_entity
        records = [Entity(id=i, name=i, type="Person") for i in ("first", "next")]

    load(records[0])
    gallery = editor.gallery
    gallery.list_widget.addItem("Old image")
    gallery.list_widget.setCurrentRow(0)
    for _ in range(3):
        load(None)
        gallery.refresh_media()
    stale = ImageAttachment(
        id="old", owner_type=kind, owner_id="first", image_rel_path="old.png"
    )
    host.worker.attachments_loaded.emit(kind, "first", [stale])
    assert not gallery.attachments
    assert gallery.owner_type is gallery.owner_id is None
    assert gallery.list_widget.count() == 0
    assert not any(
        b.isEnabled() for b in (gallery.btn_add, gallery.btn_edit, gallery.btn_remove)
    )
    load(records[1])
    qapp.processEvents()
    assert host.worker.loads == [(kind, "first"), (kind, "next")]
    assert gallery.btn_add.isEnabled()


def test_refresh_on_finish(gallery_widget, qtbot):
    widget, mw = gallery_widget

    # Mock set_owner to track calls
    widget.set_owner = MagicMock(wraps=widget.set_owner)

    # 1. Relevant Command (AddImages)
    res = CommandResult(True, "Added", command_name="AddImagesCommand")
    res.data = {"owner_type": "event", "owner_id": "e1"}

    mw.worker.command_finished.emit(res)

    # Needs process events?
    # Direct signal collection
    widget.set_owner.assert_called_with("event", "e1")
    widget.set_owner.reset_mock()

    # 2. Irrelevant Owner
    res = CommandResult(True, "Added", command_name="AddImagesCommand")
    res.data = {"owner_type": "event", "owner_id": "e2"}  # Different ID

    mw.worker.command_finished.emit(res)
    widget.set_owner.assert_not_called()

    # 3. Relevant Attachment (Remove)
    # Give widget an attachment "a1"
    from src.core.image_attachment import ImageAttachment

    att = ImageAttachment(
        id="a1",
        owner_type="event",
        owner_id="e1",
        image_rel_path="assets/a1.png",
        order_index=0,
        source="test",
    )
    widget.attachments = [att]

    res = CommandResult(True, "Removed", command_name="RemoveImageCommand")
    # Missing data first
    # mw.worker.command_finished.emit(res)
    # widget.set_owner.assert_not_called()

    # With data
    res.data = {"attachment_id": "a1"}
    mw.worker.command_finished.emit(res)
    widget.set_owner.assert_called_with("event", "e1")
