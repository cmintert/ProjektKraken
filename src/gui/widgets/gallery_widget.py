"""Gallery Widget Module.

Provides a visual gallery interface for managing image attachments associated with
events and entities.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, cast

from PySide6.QtCore import (
    Q_ARG,
    QObject,
    QPoint,
    QSize,
    Qt,
    QThreadPool,
    Signal,
    SignalInstance,
    Slot,
)
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from src.commands.base_command import CommandResult
from src.commands.image_commands import (
    AddImagesCommand,
    RemoveImageCommand,
    UpdateImageCaptionCommand,
)
from src.core.image_attachment import ImageAttachment
from src.core.paths import get_user_data_path
from src.gui.constants import IMAGE_FILE_FILTER
from src.gui.dialogs.image_viewer_dialog import ImageViewerDialog
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.qt_invocation import invoke_queued
from src.gui.widgets.standard_buttons import DestructiveButton, StandardButton
from src.gui.workers.thumbnail_loader import ThumbnailLoader

logger = logging.getLogger(__name__)


class GalleryHost(Protocol):
    """Main-window surface used by the attachment gallery."""

    worker: Any
    command_requested: SignalInstance


class GalleryWidget(QWidget):
    """Widget for managing and displaying image attachments.

    Supports drag-and-drop, thumbnails, and captions.
    """

    content_settled = Signal(str, str, bool)

    def __init__(self, main_window: QWidget | None) -> None:
        """Initialize the gallery widget.

        Args:
            main_window: Reference to MainWindow for command emission.

        """
        super().__init__()
        self.main_window = cast(GalleryHost, main_window)
        self.owner_type: Optional[str] = None
        self.owner_id: Optional[str] = None

        self.attachments: List[ImageAttachment] = []
        self.project_root: Optional[Path] = None

        # Thread pool for async thumbnail loading
        self._thread_pool = QThreadPool.globalInstance()
        # Track item ID to list item mapping for async updates
        self._pending_thumbnails: Dict[str, QListWidgetItem] = {}

        self.init_ui()
        self.connect_signals()

    def set_project_root(self, path: Path) -> None:
        """Sets the project root for resolving relative paths.

        Args:
            path: Absolute path to the world/project directory.
        """
        self.project_root = path
        logger.debug(f"GalleryWidget: Project root set to {path}")

    def _resolve_path(self, rel_path: str) -> Path:
        """Resolves a relative path against the project root or user data (fallback).

        Args:
            rel_path: Relative path (e.g., assets/images/...)

        Returns:
            Path: Resolved absolute path.
        """
        if self.project_root:
            return self.project_root / rel_path

        # Fallback for legacy/dev mode if root not explicitly set
        return Path(get_user_data_path(rel_path))

    def init_ui(self) -> None:
        """Initialize the user interface components."""
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        from src.gui.utils.style_helper import StyleHelper

        StyleHelper.apply_compact_spacing(layout)

        # Toolbar / Action buttons
        toolbar = QHBoxLayout()
        self.btn_add = declare_inspection(
            StandardButton("Add Image"),
            "src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-btn-add|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-btn-add",
        )
        self.btn_add.setToolTip("Add images to this item")
        self.btn_add.clicked.connect(self.on_add_clicked)
        self.btn_add.setEnabled(False)  # Disabled until owner set

        self.btn_edit = declare_inspection(
            StandardButton("Edit Caption"),
            "src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-btn-edit|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-btn-edit",
        )
        self.btn_edit.setToolTip("Edit caption for selected image")
        self.btn_edit.clicked.connect(self._on_edit_caption_clicked)
        self.btn_edit.setEnabled(False)

        self.btn_remove = declare_inspection(
            DestructiveButton("Remove"),
            "src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-btn-remove|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-btn-remove",
        )
        self.btn_remove.setToolTip("Remove selected image")
        self.btn_remove.clicked.connect(self._on_remove_clicked)
        self.btn_remove.setEnabled(False)

        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_remove)
        toolbar.addStretch()

        layout.addLayout(toolbar)

        # File List (Icon Mode)
        self.list_widget = declare_inspection(
            QListWidget(),
            "src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-list-widget|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-init-ui-self-list-widget",
        )
        self.list_widget.setViewMode(QListView.ViewMode.IconMode)
        self.list_widget.setIconSize(QSize(128, 128))
        self.list_widget.setResizeMode(QListView.ResizeMode.Adjust)
        self.list_widget.setSpacing(10)
        self.list_widget.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.list_widget.itemDoubleClicked.connect(self.on_item_double_clicked)
        self.list_widget.itemSelectionChanged.connect(self._update_button_states)

        # Context Menu
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self.show_context_menu)

        layout.addWidget(self.list_widget)

    def connect_signals(self) -> None:
        """Connect widget signals to main window slots."""
        if hasattr(self.main_window, "worker"):
            self.main_window.worker.attachments_loaded.connect(
                self.on_attachments_loaded
            )
            self.main_window.worker.command_finished.connect(self.on_command_finished)

    def _update_button_states(self) -> None:
        """Updates enabled states for Edit and Remove buttons based on selection."""
        items = self.list_widget.selectedItems()
        count = len(items)
        self.btn_edit.setEnabled(count == 1)
        self.btn_remove.setEnabled(count > 0)

    def refresh_media(self) -> None:
        """Request fresh attachments without navigating away from the editor."""
        invoke_queued(
            cast(QObject, getattr(self.main_window, "worker")),
            "load_attachments",
            Q_ARG(str, self.owner_type),
            Q_ARG(str, self.owner_id),
        )

    def set_owner(self, owner_type: str, owner_id: str) -> None:
        """Sets the current owner and refreshes the view."""
        logger.debug(
            f"GalleryWidget: set_owner called with type={owner_type}, id={owner_id}"
        )
        self.owner_type = owner_type
        self.owner_id = owner_id
        self.btn_add.setEnabled(True)
        self.clear()

        # Request data
        # We need to invoke method on worker via QMetaObject usually,
        # or expose a slot on main_window that calls worker.
        # But connecting signal directly is easier but we are in UI thread,
        # invoking slot on worker (in bg thread) is safe via queues.
        invoke_queued(
            cast(QObject, getattr(self.main_window, "worker")),
            "load_attachments",
            Q_ARG(str, self.owner_type),
            Q_ARG(str, self.owner_id),
        )

    def clear(self) -> None:
        """Clear all displayed attachments from the gallery."""
        self.list_widget.clear()
        self.attachments = []
        self._pending_thumbnails.clear()
        self._update_button_states()

    @Slot(str, str, list)
    def on_attachments_loaded(
        self, owner_type: str, owner_id: str, attachments: List[ImageAttachment]
    ) -> None:
        """Callback when data is loaded from worker."""
        if owner_type != self.owner_type or owner_id != self.owner_id:
            logger.debug(
                f"GalleryWidget: Ignoring stale data for {owner_type}/{owner_id} "
                f"(current targets: {self.owner_type}/{self.owner_id})"
            )
            return  # Stale data

        logger.info(f"GalleryWidget: Data loaded. Count={len(attachments)}")
        selected = {
            i.data(Qt.ItemDataRole.UserRole) for i in self.list_widget.selectedItems()
        }
        scroll = self.list_widget.verticalScrollBar().value()
        self.attachments = attachments
        self.list_widget.clear()
        self._pending_thumbnails.clear()

        # Create placeholder icon for loading
        placeholder_icon = QIcon()  # Empty icon initially

        for att in attachments:
            item = QListWidgetItem()
            item.setText(att.caption or "Loading...")
            item.setData(Qt.ItemDataRole.UserRole, att.id)

            # Set placeholder icon
            item.setIcon(placeholder_icon)

            self.list_widget.addItem(item)
            item.setSelected(att.id in selected)

            # Store reference for async update
            self._pending_thumbnails[att.id] = item

            # Load thumbnail asynchronously
            # Try thumb path, else full path
            rel_path = att.thumb_rel_path or att.image_rel_path
            full_path = self._resolve_path(rel_path)

            # Create and schedule thumbnail loader
            loader = ThumbnailLoader(att.id, full_path)
            loader.signals.loaded.connect(self._on_thumbnail_loaded)
            loader.signals.error.connect(self._on_thumbnail_error)
            self._thread_pool.start(loader)

        self.list_widget.sortItems()
        if scroll:
            self.list_widget.doItemsLayout()
            self.list_widget.verticalScrollBar().setValue(scroll)
        self._update_button_states()
        if not attachments:
            self.content_settled.emit(owner_type, owner_id, False)

    def _finish_thumbnail(self, attachment_id: str) -> None:
        del self._pending_thumbnails[attachment_id]
        if not self._pending_thumbnails and self.owner_type and self.owner_id:
            self.list_widget.doItemsLayout()
            self.content_settled.emit(self.owner_type, self.owner_id, True)

    @Slot(str, QIcon)
    def _on_thumbnail_loaded(self, attachment_id: str, icon: QIcon) -> None:
        """Handle successful thumbnail loading.

        Args:
            attachment_id: ID of the attachment.
            icon: Loaded icon.
        """
        item = self._pending_thumbnails.get(attachment_id)
        if item:
            item.setIcon(icon)
            # Update caption if it was showing "Loading..."
            att = next((a for a in self.attachments if a.id == attachment_id), None)
            if att and item.text() == "Loading...":
                item.setText(att.caption or "")
            # Remove from pending
            self._finish_thumbnail(attachment_id)

    @Slot(str, str)
    def _on_thumbnail_error(self, attachment_id: str, error: str) -> None:
        """Handle thumbnail loading error.

        Args:
            attachment_id: ID of the attachment.
            error: Error message.
        """
        logger.warning(f"GalleryWidget: {error}")
        item = self._pending_thumbnails.get(attachment_id)
        if item:
            # Update caption to show error
            att = next((a for a in self.attachments if a.id == attachment_id), None)
            caption = att.caption if att else ""
            item.setText(f"(Missing)\n{caption}")
            # Remove from pending
            self._finish_thumbnail(attachment_id)

    @Slot(object)
    def on_command_finished(self, result: object) -> None:
        """Handles command completion signals to auto-refresh the gallery."""
        if not isinstance(result, CommandResult):
            return
        if not result.success:
            return

        owners = result.data.get("media_owners")
        if isinstance(owners, list) and self.owner_id in owners:
            self.refresh_media()
            return

        should_refresh = False

        # 1. Check Owner Match (Add, Reorder)
        if (
            "owner_id" in result.data
            and "owner_type" in result.data
            and result.data["owner_id"] == self.owner_id
            and result.data["owner_type"] == self.owner_type
        ):
            should_refresh = True

        # 2. Check Attachment Match (Remove, UpdateCaption)
        if not should_refresh and "attachment_id" in result.data:
            att_id = result.data["attachment_id"]
            # Check if this attachment is currently displayed
            if any(a.id == att_id for a in self.attachments):
                should_refresh = True

        if should_refresh:
            logger.info(
                f"GalleryWidget: Refreshing due to command {result.command_name}"
            )
            # Re-fetch data
            self.set_owner(
                cast(str, self.owner_type),
                cast(str, self.owner_id),
            )

    @Slot()
    def on_add_clicked(self) -> None:
        """Handle add image button click - open file dialog and create command."""
        if not self.owner_id:
            return

        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Images", "", IMAGE_FILE_FILTER
        )
        if files:
            logger.info(f"GalleryWidget: Adding images: {files}")
            cmd = AddImagesCommand(
                cast(str, self.owner_type),
                self.owner_id,
                files,
            )
            self.main_window.command_requested.emit(cmd)
            # Auto-refresh handled by listing to command_finished signal.
            # MainWindow doesn't auto-trigger 'load_attachments' on command finish.

    @Slot(QListWidgetItem)
    def on_item_double_clicked(self, item: QListWidgetItem) -> None:
        """Handle double-click on gallery item - open image viewer.

        Args:
            item: The clicked QListWidgetItem.

        """
        att_id = item.data(Qt.ItemDataRole.UserRole)
        # Find index in self.attachments
        try:
            target_index = next(
                i for i, att in enumerate(self.attachments) if att.id == att_id
            )
            logger.debug(
                f"GalleryWidget: Opening viewer for {att_id} at index {target_index}"
            )
            viewer = ImageViewerDialog(
                self, self.attachments, target_index, project_root=self.project_root
            )
            viewer.exec()
        except StopIteration:
            logger.error(f"GalleryWidget: Attachment {att_id} not found in data list")

    def show_context_menu(self, pos: "QPoint") -> None:
        """Show context menu for gallery items.

        Args:
            pos: The position where the menu was requested.

        """
        item = self.list_widget.itemAt(pos)
        if not item:
            return

        menu = declare_inspection(
            QMenu(self),
            "src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-menu|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-menu",
        )
        view_action = declare_inspection(
            menu.addAction("View"),
            "src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-view-action|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-view-action",
        )
        edit_caption_action = declare_inspection(
            menu.addAction("Edit Caption"),
            "src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-edit-caption-action|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-edit-caption-action",
        )
        menu.addSeparator()
        remove_action = declare_inspection(
            menu.addAction("Remove"),
            "src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-remove-action|media.gallery|help-inspect-src-gui-widgets-gallery-widget-gallerywidget-show-context-menu-remove-action",
        )

        action = menu.exec(self.list_widget.mapToGlobal(pos))

        if action == view_action:
            self.on_item_double_clicked(item)
        elif action == edit_caption_action:
            self.edit_caption(item)
        elif action == remove_action:
            self.remove_item(item)
        menu.deleteLater()

    @Slot()
    def _on_edit_caption_clicked(self) -> None:
        """Handles toolbar button click for editing caption."""
        if item := self.list_widget.currentItem():
            self.edit_caption(item)

    @Slot()
    def _on_remove_clicked(self) -> None:
        """Handles toolbar button click for removal."""
        if item := self.list_widget.currentItem():
            self.remove_item(item)

    def edit_caption(self, item: QListWidgetItem) -> None:
        """Edit the caption for a gallery item.

        Args:
            item: The QListWidgetItem representing the attachment.

        """
        att_id = item.data(Qt.ItemDataRole.UserRole)
        # Find current caption
        att = next((a for a in self.attachments if a.id == att_id), None)
        current = (att.caption or "") if att else ""

        text, ok = QInputDialog.getText(self, "Edit Caption", "Caption:", text=current)
        if ok:
            logger.debug("GalleryWidget: Updating caption for attachment %s", att_id)
            cmd = UpdateImageCaptionCommand(att_id, text)
            self.main_window.command_requested.emit(cmd)

    def remove_item(self, item: QListWidgetItem) -> None:
        """Remove an attachment from the gallery.

        Args:
            item: The QListWidgetItem representing the attachment.

        """
        att_id = item.data(Qt.ItemDataRole.UserRole)
        confirm = QMessageBox.question(
            self,
            "Remove Image",
            "Are you sure you want to remove this image?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            logger.info(f"GalleryWidget: Requesting removal of {att_id}")
            cmd = RemoveImageCommand(att_id)
            self.main_window.command_requested.emit(cmd)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Handle drag enter event for files."""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        """Handle drop event for files."""
        if not self.owner_id:
            return

        urls = event.mimeData().urls()
        if not urls:
            return

        if files := [url.toLocalFile() for url in urls if url.isLocalFile()]:
            logger.info(f"GalleryWidget: Dropped files: {files}")
            # Filter for images roughly
            if valid_files := [
                f
                for f in files
                if f.lower().endswith(
                    (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
                )
            ]:
                cmd = AddImagesCommand(
                    cast(str, self.owner_type),
                    self.owner_id,
                    valid_files,
                )
                self.main_window.command_requested.emit(cmd)
                event.acceptProposedAction()

    def minimumSizeHint(self) -> QSize:
        """Override to prevent dock collapse.

        Returns:
            QSize: Minimum size for usable gallery.

        """
        from PySide6.QtCore import QSize

        return QSize(250, 150)

    def sizeHint(self) -> QSize:
        """Preferred size for the gallery.

        Returns:
            QSize: Comfortable working size.

        """
        from PySide6.QtCore import QSize

        return QSize(350, 300)
