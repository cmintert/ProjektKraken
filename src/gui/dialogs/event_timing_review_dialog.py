"""Readable, detached review of an Event timing cascade."""

from collections import Counter
from typing import Any

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.gui.dialogs.help_aware_dialog import HelpAwareDialog
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.editor_presentation import DisclosureButton
from src.gui.widgets.responsive_dialog_buttons import ResponsiveDialogButtonBox
from src.gui.widgets.standard_buttons import PrimaryButton, StandardButton


class EventTimingReviewDialog(HelpAwareDialog):
    """Show every changed item before applying one reversible operation."""

    def __init__(
        self, consequences: list[dict[str, Any]], parent: QWidget | None = None
    ) -> None:
        """Render completed review snapshots without performing any calculation."""
        super().__init__(parent)
        self.setWindowTitle("Review date changes")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(320, 300)
        self.resize(680, 560)
        layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(layout)
        counts = Counter(
            str(item.get("review", {}).get("section", item["kind"]))
            for item in consequences
        )
        summary = ", ".join(
            f"{kind}: {count}"
            if kind not in {"event", "relation", "map", "map feature"}
            else f"{count} {kind.title() if count == 1 else kind.title() + 's'}"
            for kind, count in counts.items()
        )
        layout.addWidget(self._label(summary, heading=True))
        layout.addWidget(
            self._label(
                "Review what moves and what changes in the world. Relationships "
                "and map uses listed here follow the revised event timing. "
                "Apply changes saves one reversible operation. Cancel keeps your draft."
            )
        )
        self.changes = QScrollArea(self)
        self.changes.setWidgetResizable(True)
        self.changes.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.changes.setStyleSheet(StyleHelper.get_scroll_area_style())
        content = QWidget()
        rows = QVBoxLayout(content)
        StyleHelper.apply_compact_spacing(rows)
        rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._cards: list[QFrame] = []
        self._populate(rows, consequences)
        self.changes.setWidget(content)
        layout.addWidget(self.changes, 1)
        self.button_box = declare_inspection(
            ResponsiveDialogButtonBox(self),
            "event-timing-review-actions|event.timing|help-inspect-event-timing-review-actions",
        )
        self.apply_button = PrimaryButton("Apply changes", self)
        self.cancel_button = StandardButton("Cancel", self)
        self.button_box.addButton(
            self.apply_button, ResponsiveDialogButtonBox.ButtonRole.AcceptRole
        )
        self.button_box.addButton(
            self.cancel_button, ResponsiveDialogButtonBox.ButtonRole.RejectRole
        )
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        self.cancel_button.setDefault(True)
        self.cancel_button.setFocus()
        layout.addWidget(self.button_box)
        self._apply_theme()
        connect_theme(self, self._apply_theme)

    def _populate(self, rows: QVBoxLayout, consequences: list[dict[str, Any]]) -> None:
        """Render prepared sections and shared comparisons without domain logic."""
        sections: dict[str, list[dict[str, Any]]] = {}
        for item in consequences:
            section = item.get("review", {}).get("section", "Affected items")
            sections.setdefault(section, []).append(item)
        order = (
            "Edited events",
            "Other events moving",
            "Relationships",
            "Changes taking effect",
            "Maps and features",
            "Borders and paths",
            "Affected items",
        )
        for section in order:
            items = sections.get(section, [])
            if not items:
                continue
            rows.addWidget(self._label(f"{section} ({len(items)})", heading=True))
            if section == "Borders and paths":
                self._border_cards(rows, items)
                continue
            groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
            for item in items:
                review = item.get("review", item)
                key = (
                    str(review.get("timing_group", len(groups))),
                    review["before_text"],
                    review["after_text"],
                )
                groups.setdefault(key, []).append(item)
            for group in groups.values():
                shared = len(group) > 1
                if shared:
                    rows.addWidget(self._label("The items below share these dates:"))
                    self._comparison(rows, group[0]["review"])
                for item in group:
                    rows.addWidget(self._card(item, shared))

    def _border_cards(self, rows: QVBoxLayout, items: list[dict[str, Any]]) -> None:
        """One card for each border or path, listing what happens to its states."""
        rows.addWidget(
            self._label(
                "Borders and paths that follow an event. Any that cannot follow "
                "keep their dates; the event change still applies."
            )
        )
        features: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            features.setdefault(item["border"]["marker_id"], []).append(item)
        outcomes = {
            "moves": "Moves",
            "stays": "Stays",
            "paused": "Stays, link paused",
            "unlinked": "Keeps its date, link removed",
        }
        for group in features.values():
            card, row = self._new_card()
            row.addWidget(self._label(group[0]["review"]["heading"], heading=True))
            order: list[str] = []
            for item in group:
                border = item["border"]
                dates = item["before_text"]
                if border["outcome"] == "moves":
                    dates += f" → {item['after_text']}"
                row.addWidget(self._label(f"{outcomes[border['outcome']]}: {dates}"))
                row.addWidget(self._label(item["review"]["explanation"]))
                order = border["new_order"] or order
            if order:
                row.addWidget(self._label("New order of states:\n" + "\n".join(order)))
            rows.addWidget(card)

    def _new_card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("temporal_card")
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row = QVBoxLayout(card)
        StyleHelper.apply_standard_list_spacing(row)
        self._cards.append(card)
        return card, row

    def _card(self, item: dict[str, Any], shared: bool) -> QFrame:
        """Keep consequences readable with advanced detail available on demand."""
        card, row = self._new_card()
        review = item.get("review")
        heading = (
            review["heading"]
            if review
            else f"{str(item['kind']).title()} · {item['name']}"
        )
        row.addWidget(self._label(heading, heading=True))
        if review:
            row.addWidget(self._label(review["explanation"]))
        if not shared:
            self._comparison(row, review or item)
        if review:
            disclosure = declare_inspection(
                DisclosureButton("Timing details", card, role="quiet"),
                "event-timing-review-details|event.timing|help-inspect-event-timing-review-details",
            )
            row.addWidget(disclosure)
            details = QWidget(card)
            detail_layout = QVBoxLayout(details)
            detail_layout.setContentsMargins(0, 0, 0, 0)
            self._comparison(detail_layout, item)
            detail_layout.addWidget(self._label(review["details"]))
            details.hide()
            disclosure.toggled.connect(details.setVisible)
            row.addWidget(details)
        return card

    def _comparison(self, layout: QVBoxLayout, item: dict[str, Any]) -> None:
        """Display complete prepared timing text, including unchanged-date notices."""
        for title, key in (("Before", "before_text"), ("After", "after_text")):
            layout.addWidget(self._label(title, heading=True))
            layout.addWidget(self._label(str(item[key])))
        if item["before_text"] == item["after_text"]:
            layout.addWidget(
                self._label(
                    "Timing details changed; the displayed dates are unchanged."
                )
            )

    @staticmethod
    def _label(text: str, *, heading: bool = False) -> QLabel:
        """Keep names and date explanations selectable, wrapped plain text."""
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if heading:
            font = label.font()
            font.setBold(True)
            label.setFont(font)
        return label

    @Slot()
    def _apply_theme(self) -> None:
        """Reuse shared dialog, temporal-card and action presentation roles."""
        self.setStyleSheet(StyleHelper.get_dialog_base_style())
        StyleHelper.apply_read_only_palette(self)
        for card in self._cards:
            card.setStyleSheet(StyleHelper.get_temporal_card_style())
