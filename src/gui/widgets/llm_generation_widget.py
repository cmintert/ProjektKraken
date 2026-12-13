"""LLM Generation Widget Module.

Provides a compact UI for generating text using configured LLM providers. Supports
streaming output and appending to existing text.
"""

import hashlib
import logging
import time
from contextlib import ExitStack
from dataclasses import replace
from typing import Any, Dict, Optional, Protocol, cast, runtime_checkable

from PySide6.QtCore import QObject, QSettings, QSignalBlocker, Qt, Signal, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QIntValidator,
    QResizeEvent,
    QShowEvent,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.core.ai_generation import (
    AIGenerationPreferences,
    GenerationApplyMode,
    GenerationRequest,
    ModelReply,
    PreparedGeneration,
    TaskIntent,
    TaskTemplate,
)
from src.core.description_date_policy import find_description_dates
from src.core.generation_prompt import PromptSections, resolve_sections
from src.core.generation_quality import output_allowance
from src.core.logging_config import get_world_audit_log_path
from src.core.operation_trace import safe_stack
from src.core.theme_manager import ThemeManager
from src.gui.constants import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.dialogs.prepared_generation_dialog import PreparedGenerationDialog
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.settings_reader import (
    read_bool_setting,
    read_str_setting,
)
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.entity_context_mode_selector import EntityContextModeSelector
from src.gui.widgets.numeric_inputs import ScrollSafeSpinBox
from src.gui.widgets.prompt_editor import PromptEditorWidget
from src.gui.widgets.standard_buttons import StandardButton as QPushButton
from src.gui.widgets.wrapping_choices import WrappingCheckBox as QCheckBox
from src.gui.widgets.wrapping_combo_box import WrappingComboBox as QComboBox
from src.services.ai_audit_service import (
    log_generation_event,
    log_review_event,
    new_interaction_id,
)
from src.services.authoring_context_builder import (
    format_entity_authoring_context,
    format_event_authoring_context,
    lookup_entity_authoring_context,
    lookup_event_authoring_context,
)
from src.services.generation_evidence import desktop_request
from src.services.generation_worker import GenerationWorker
from src.services.llm_provider import Provider, create_provider
from src.services.local_settings import read_ai_preferences
from src.services.prompt_builder import (
    DEFAULT_SYSTEM_PROMPT,
    PromptBuilder,
    build_retrieval_query,
)
from src.services.rag_service import RAGService, retrieval_exclusion_kwargs
from src.services.reasoning_filter import filter_reasoning_tags
from src.services.spatial_context_builder import lookup_spatial_context

logger = logging.getLogger(__name__)
GENERATION_COMPACT_WIDTH = 960

GenerationPrompt = str | dict[str, str]


def _normalize_generation_prompt(prompt: object) -> GenerationPrompt:
    """Validate and copy a prompt crossing into the generation worker.

    Args:
        prompt: Legacy string prompt or structured prompt object.

    Returns:
        A string prompt or a detached ``system``/``user`` prompt dictionary.

    Raises:
        TypeError: If the prompt does not match the supported contract.

    """
    if isinstance(prompt, str):
        return prompt
    if not isinstance(prompt, dict):
        raise TypeError("Generation prompt must be a string or dictionary")

    system_prompt = prompt.get("system", "")
    user_prompt = prompt.get("user")
    if not isinstance(system_prompt, str) or not isinstance(user_prompt, str):
        raise TypeError(
            "Structured generation prompts require string 'system' and 'user' values"
        )
    return {"system": system_prompt, "user": user_prompt}


@runtime_checkable
class GenerationContextProvider(Protocol):
    """Protocol for widgets that provide context for LLM generation."""

    def get_generation_context(self) -> Dict[str, Any]:
        """Return context dictionary for generation.

        Returns:
            Dict[str, Any]: Context data for LLM prompt construction.
                Typically includes keys like 'name', 'type', 'existing_description'.
        """
        ...


# perform_rag_search removed; logic moved to src.services.rag_service.RAGService


class LLMGenerationWidget(QWidget):
    """Widget for LLM text generation with streaming output.

    Provides a compact UI below description fields to generate text using configured LLM
    providers.
    """

    text_generated = Signal(object)  # GenerationReviewResult
    preferences_changed = Signal(dict)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        context_provider: Optional[GenerationContextProvider] = None,
    ) -> None:
        """Initialize LLM generation widget.

        Args:
            parent: Parent widget.
            context_provider: Optional provider for generation context.

        """
        super().__init__(parent)
        self._initializing_generation = True
        self._init_generation_identity()
        self._audit_interaction_id: str | None = None
        self._audit_started_at: float | None = None
        self._audit_provider_id = "unknown"
        self._audit_template: dict[str, Any] | None = None
        self._audit_generation_logged = False
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_worker)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._worker: Optional[GenerationWorker] = None
        self._init_context_preview()
        self._current_provider: Provider | None = None
        self._context_provider = context_provider
        self._current_db_path: Optional[str] = None
        self._task_templates: tuple[TaskTemplate, ...] = ()
        self._applied_template: TaskTemplate | None = None
        self._loading_prompt = False

        # Main layout
        main_layout = QVBoxLayout(self)
        StyleHelper.apply_compact_spacing(main_layout)

        # Main Separator line (Top)
        self.top_sep = QFrame()
        self.top_sep.setFrameShape(QFrame.Shape.HLine)
        self.top_sep.setFrameShadow(QFrame.Shadow.Sunken)
        main_layout.addWidget(self.top_sep)

        # Controls grid layout (Revised to QGridLayout for alignment)
        # Col 0: Labels, Col 1: Inputs, Col 2: Labels/Checkboxes, Col 3: Inputs
        controls = QWidget()
        grid_layout = QGridLayout(controls)
        self.controls_grid = grid_layout
        # grid_layout.setVerticalSpacing(8) # Optional: StyleHelper handles spacing?

        # Row 0: Task Template
        grid_layout.addWidget(QLabel("Task Template:"), 0, 0)
        self.template_combo = declare_inspection(
            QComboBox(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-template-combo|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-template-combo",
        )
        self.template_combo.setToolTip(
            "Choose a reusable task. It is copied only when you select Use "
            "Template and does not change the configured Persona."
        )
        self._populate_template_combo()
        self.template_combo.currentIndexChanged.connect(self._on_template_combo_changed)
        grid_layout.addWidget(self.template_combo, 0, 1, 1, 2)
        from src.gui.widgets.wrapping_buttons import WrappingPushButton

        self.use_template_btn = declare_inspection(
            WrappingPushButton("Use Template"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-use-template-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-use-template-btn",
        )
        self.use_template_btn.setEnabled(False)
        self.use_template_btn.setToolTip(
            "Copy the selected task into the editable prompt"
        )
        self.use_template_btn.clicked.connect(self._on_use_template_clicked)
        grid_layout.addWidget(self.use_template_btn, 0, 3)

        # Row 1: Provider | Max Tokens
        grid_layout.addWidget(QLabel("Provider:"), 1, 0)

        self.provider_combo = declare_inspection(
            QComboBox(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-provider-combo|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-provider-combo",
        )
        self.provider_combo.addItems(
            ["LM Studio", "OpenAI", "Google Vertex AI", "Anthropic"]
        )
        provider_model = cast(QStandardItemModel, self.provider_combo.model())
        for index in range(1, self.provider_combo.count()):
            item = provider_model.item(index)
            if item is not None:
                item.setEnabled(False)
                item.setToolTip("Cloud generation is not enabled in this release")
        self.provider_combo.setToolTip(
            "LM Studio is supported. Cloud providers are planned but disabled."
        )
        self.provider_combo.currentIndexChanged.connect(self._save_settings)
        # Removing manual size policy, Grid should handle it better
        from PySide6.QtWidgets import QSizePolicy

        self.provider_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        grid_layout.addWidget(self.provider_combo, 1, 1)

        grid_layout.addWidget(QLabel("Max Tokens:"), 1, 2)

        self.max_tokens_spin = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-max-tokens-spin|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-max-tokens-spin",
        )
        self.max_tokens_spin.setRange(50, 100000)
        self.max_tokens_spin.setValue(512)
        self.max_tokens_spin.setToolTip("Maximum tokens to generate")
        self.max_tokens_spin.valueChanged.connect(self._save_settings)
        grid_layout.addWidget(self.max_tokens_spin, 1, 3)

        # Row 2: Temp | RAG
        grid_layout.addWidget(QLabel("Temp:"), 2, 0)

        self.temperature_spin = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-temperature-spin|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-temperature-spin",
        )
        self.temperature_spin.setRange(0, 200)
        self.temperature_spin.setValue(70)
        self.temperature_spin.setSuffix("%")
        self.temperature_spin.setToolTip("Temperature (0-200%, where 100% = 1.0)")
        self.temperature_spin.valueChanged.connect(self._save_settings)
        grid_layout.addWidget(self.temperature_spin, 2, 1)

        # RAG Checkbox in Col 2 (Label position)
        self.rag_cb = declare_inspection(
            QCheckBox("Use RAG Context"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-rag-cb|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-rag-cb",
        )
        self.rag_cb.setChecked(True)
        self.rag_cb.setToolTip("Include relevant context from database (RAG)")
        grid_layout.addWidget(self.rag_cb, 2, 2)

        # RAG Limit in Col 3
        # bg_rag_limit container removed as it was unused

        self.rag_limit_input = declare_inspection(
            QLineEdit(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-rag-limit-input|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-rag-limit-input",
        )
        self.rag_limit_input.setPlaceholderText("3")
        self.rag_limit_input.setToolTip("Number of context items to retrieve (1-20)")
        self.rag_limit_input.setFixedWidth(50)
        self.rag_limit_input.setValidator(QIntValidator(1, 20))
        self.rag_limit_input.setText("3")

        # Handle toggling
        self.rag_cb.toggled.connect(self.rag_limit_input.setVisible)
        self.rag_cb.toggled.connect(self._save_settings)
        self.rag_limit_input.editingFinished.connect(self._commit_rag_limit)

        grid_layout.addWidget(self.rag_limit_input, 2, 3)

        # Row 3: Spatial Context (opt-in). When enabled and the entity is
        # placed on the currently active map with sufficient data, the
        # worker injects a [Spatial Context] block into the prompt.
        self.spatial_cb = declare_inspection(
            QCheckBox("Include spatial context"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-spatial-cb|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-spatial-cb",
        )
        self.spatial_cb.setChecked(False)
        self.spatial_cb.setToolTip(
            "Include map placement, layer notes, raster classes, and nearby "
            "named entities when available on the active map."
        )
        self.spatial_cb.toggled.connect(self._save_settings)
        grid_layout.addWidget(self.spatial_cb, 3, 2, 1, 2)

        self.world_context_cb = declare_inspection(
            QCheckBox("Use World Context"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-world-context-cb|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-world-context-cb",
        )
        self.world_context_cb.setChecked(True)
        self.world_context_cb.setToolTip(
            "Include deterministic persisted facts known about this item."
        )
        self.world_context_cb.toggled.connect(self._save_settings)
        grid_layout.addWidget(self.world_context_cb, 3, 0, 1, 2)

        self._build_entity_context_control(grid_layout)
        main_layout.addWidget(controls)
        self._control_positions = self._capture_control_positions()
        self._controls_compact: bool | None = None

        # Header for prompt section
        self.lbl_instruction = QLabel("Prompt Instructions")
        main_layout.addWidget(self.lbl_instruction)

        # Custom prompt input
        self.custom_prompt_edit = PromptEditorWidget()
        self.custom_prompt_edit.setPlaceholderText(
            "Enter your custom prompt here...\n\n"
            "Example: 'Write a mysterious backstory for {name}' or "
            "'Describe this {type} in vivid detail'"
        )
        self.custom_prompt_edit.set_variables(
            ["{name}", "{type}", "{description}", "{lore_date}"]
        )
        self.custom_prompt_edit.textChanged.connect(self._on_prompt_text_changed)
        self._setup_quality_controls(main_layout)

        # Separator line before buttons
        self.sep2 = QFrame()
        self.sep2.setFrameShape(QFrame.Shape.HLine)
        self.sep2.setFrameShadow(QFrame.Shadow.Sunken)
        main_layout.addWidget(self.sep2)

        # Action Buttons Layout (Below text field)
        from src.gui.widgets.overflow_toolbar import OverflowToolBar
        from src.gui.widgets.wrapping_buttons import WrappingPrimaryButton

        self.generation_actions = OverflowToolBar()

        # Cancel button (Left of Generate/Preview cluster? Or right aligned?
        # User said Generate Cancel Preview right aligned)
        # Usually Cancel is on the left of affirmative actions.
        self.cancel_btn = declare_inspection(
            QPushButton("Cancel"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-cancel-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-cancel-btn",
        )
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setToolTip("Cancel generation")
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)

        # Preview button
        self.preview_btn = declare_inspection(
            QPushButton("Preview"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-preview-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-preview-btn",
        )
        self.preview_btn.setToolTip("Preview the prompt before generating")
        self.preview_btn.clicked.connect(self._on_preview_clicked)

        # Generate button
        self.generate_btn = declare_inspection(
            WrappingPrimaryButton("Generate"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-generate-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-generate-btn",
        )
        self.generate_btn.setToolTip("Generate text and append to description")
        self.generate_btn.clicked.connect(self._on_generate_clicked)
        self.generation_actions.add_button(self.generate_btn, pinned=True)
        self.generation_actions.add_button(self.preview_btn)
        self.generation_actions.add_button(self.cancel_btn)
        main_layout.addWidget(self.generation_actions)

        # Status label
        self.status_label = QLabel("")
        main_layout.addWidget(self.status_label)

        # Post-generation transparency line for spatial context. Hidden until
        # a generation run produces a decision. A clickable "Show" link opens
        # a modal dialog containing the exact injected [Spatial Context] text.
        spatial_row = QHBoxLayout()
        spatial_row.setContentsMargins(0, 0, 0, 0)
        self.spatial_used_label = QLabel("")
        spatial_row.addWidget(self.spatial_used_label)
        self.spatial_show_btn = declare_inspection(
            QPushButton("Show"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-spatial-show-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-init-self-spatial-show-btn",
        )
        self.spatial_show_btn.setFlat(True)
        self.spatial_show_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.spatial_show_btn.clicked.connect(self._on_show_spatial_context_clicked)
        spatial_row.addWidget(self.spatial_show_btn)
        spatial_row.addStretch()
        main_layout.addLayout(spatial_row)
        self._last_spatial_context: Optional[str] = None
        self._set_spatial_used_visible(False)

        self._build_world_context_status_row(main_layout)

        # Preview area removed as per user request
        # self.preview_text = QPlainTextEdit()
        # ...

        # Load settings
        self._finish_initial_settings()
        self._sync_context_controls()
        theme_manager = ThemeManager()
        connect_theme(self, self._on_theme_changed)
        self._on_theme_changed(theme_manager.get_theme())
        from src.gui.widgets.responsive_form import scroll_section_contents

        self.controls_scroll = scroll_section_contents(self)
        self.controls_scroll.setAccessibleName("Writing generation controls")

    def _init_generation_identity(self) -> None:
        """Initialize the identity guard before controls can emit signals."""
        self._generation_target_id: str | None = None
        self._generation_source_hash: str | None = None

    def _finish_initial_settings(self) -> None:
        """Read defaults without writing a partially constructed form."""
        self._displayed_ai_values: dict[str, Any] = {}
        self._displayed_persona = ""
        self._world_preferences_bound = False
        try:
            self._load_settings()
        finally:
            self._initializing_generation = False

    def _build_world_context_status_row(self, layout: QVBoxLayout) -> None:
        """Create the Event World Context transparency controls."""
        world_row = QHBoxLayout()
        world_row.setContentsMargins(0, 0, 0, 0)
        self.world_context_used_label = QLabel("")
        world_row.addWidget(self.world_context_used_label)
        self.world_context_show_btn = declare_inspection(
            QPushButton("Show"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-build-world-context-status-row-self-world-context-show-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-build-world-context-status-row-self-world-context-show-btn",
        )
        self.world_context_show_btn.setFlat(True)
        self.world_context_show_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.world_context_show_btn.clicked.connect(self._on_show_world_context_clicked)
        world_row.addWidget(self.world_context_show_btn)
        world_row.addStretch()
        layout.addLayout(world_row)
        self._last_world_context: Optional[str] = None
        self._set_world_context_used_visible(False)

    @Slot(dict)
    def _on_theme_changed(self, theme: dict) -> None:
        """Refresh local LLM panel styles after a live theme switch."""
        border = theme["border"]
        text_dim = theme["text_dim"]
        accent = theme["accent_secondary"]
        self.top_sep.setStyleSheet(f"color: {border}; margin-bottom: 4px;")
        self.lbl_instruction.setStyleSheet(
            f"font-weight: bold; font-size: 10px; color: {text_dim}; margin-top: 4px;"
        )
        self.sep2.setStyleSheet(f"color: {border}; margin-top: 8px;")
        self.status_label.setStyleSheet(f"color: {text_dim}; font-size: 11px;")
        self.spatial_used_label.setStyleSheet(f"color: {text_dim}; font-size: 11px;")
        self.world_context_used_label.setStyleSheet(
            f"color: {text_dim}; font-size: 11px;"
        )
        self.spatial_show_btn.setStyleSheet(
            f"QPushButton {{ color: {accent}; border: none; font-size: 11px; "
            "padding: 0px 4px; } "
            "QPushButton:hover { text-decoration: underline; }"
        )
        self.world_context_show_btn.setStyleSheet(
            f"QPushButton {{ color: {accent}; border: none; font-size: 11px; "
            "padding: 0px 4px; } "
            "QPushButton:hover { text-decoration: underline; }"
        )

    def _build_entity_context_control(self, layout: QGridLayout) -> None:
        self.entity_context_mode = EntityContextModeSelector(self)
        layout.addWidget(self.entity_context_mode, 4, 0, 1, 4)
        self.world_context_cb.toggled.connect(
            lambda _checked: self._sync_context_controls()
        )

    def _capture_control_positions(
        self,
    ) -> list[tuple[QWidget, tuple[int, int, int, int]]]:
        """Retain the original full-width grid placement for responsive reflow."""
        result: list[tuple[QWidget, tuple[int, int, int, int]]] = []
        for index in range(self.controls_grid.count()):
            item = self.controls_grid.itemAt(index)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    # PySide returns the native (row, column, row span, column span)
                    # tuple; its getItemPosition stub exposes only object.
                    position = cast(
                        tuple[int, int, int, int],
                        self.controls_grid.getItemPosition(index),
                    )
                    result.append((widget, position))
        return result

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        """Stack the same live generation inputs in a constrained allocation."""
        super().resizeEvent(event)
        if not hasattr(self, "_control_positions"):
            return
        compact = self.width() < GENERATION_COMPACT_WIDTH
        if compact == self._controls_compact:
            return
        self._controls_compact = compact
        for index, (widget, position) in enumerate(self._control_positions):
            self.controls_grid.removeWidget(widget)
            if compact:
                self.controls_grid.addWidget(widget, index, 0)
            else:
                self.controls_grid.addWidget(widget, *position)

    def _populate_template_combo(self) -> None:
        """Populate the selector from the coordinator-provided snapshot."""
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        self.template_combo.addItem("Custom task", None)
        for template in sorted(
            self._task_templates,
            key=lambda item: (item.intent.value, item.name.casefold()),
        ):
            self.template_combo.addItem(template.name, template.template_id)
            self.template_combo.setItemData(
                self.template_combo.count() - 1,
                template.description,
                Qt.ItemDataRole.ToolTipRole,
            )
        self.template_combo.blockSignals(False)

    def set_task_templates(self, templates: tuple[TaskTemplate, ...]) -> None:
        """Apply an immutable task-template snapshot from the app manager."""
        selected_id = self.template_combo.currentData()
        self._task_templates = tuple(templates)
        self._populate_template_combo()

        context = self._get_generation_context() or {}
        object_type = str(context.get("object_type") or "")
        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        saved_id, _ = self._object_task_preferences(
            read_ai_preferences(settings), object_type
        )
        self._select_template_id(str(selected_id or saved_id or ""))

        draft = self.custom_prompt_edit.toPlainText()
        selected = self._find_task_template(self.template_combo.currentData())
        if selected is not None and draft == selected.content:
            self._applied_template = selected
        elif draft.strip():
            self._select_template_id("")
            self._applied_template = None
        else:
            self._apply_recommended_template(context)

    def refresh_settings(self) -> None:
        """Reload settings and refresh the template list.

        Called when AI settings change in the settings dialog
        so the widget picks up new providers, models,
        and template changes without restarting.
        """
        logger.info("LLMGenerationWidget: refreshing settings")
        self._load_settings()

    def _setup_quality_controls(self, layout: QVBoxLayout) -> None:
        """Expose task permissions without embedding generation policy in the view."""
        layout.addWidget(self.custom_prompt_edit)
        self.operation_combo = declare_inspection(
            QComboBox(), "generation-operation|writing.ai|help-generation-operation"
        )
        for label, value in (
            ("Custom", "custom"),
            ("Create", "create"),
            ("Revise", "revise"),
            ("Condense", "condense"),
            ("Expand grounded", "expand_grounded"),
            ("Expand creatively - proposes new lore", "expand_creative"),
        ):
            self.operation_combo.addItem(label, value)
        self.operation_combo.setAccessibleName("Task behaviour")
        layout.addWidget(QLabel("Task behaviour:"))
        layout.addWidget(self.operation_combo)
        self.auto_budget_cb = declare_inspection(
            QCheckBox("Automatic output allowance (estimated)"),
            "generation-auto-budget|writing.ai|help-generation-auto-budget",
        )
        layout.addWidget(self.auto_budget_cb)
        self.undated_cb = declare_inspection(
            QCheckBox("Include undated reference prose"),
            "generation-undated-reference|writing.ai|help-generation-undated-reference",
        )
        layout.addWidget(self.undated_cb)

        self.operation_combo.currentIndexChanged.connect(self._save_settings)
        self.auto_budget_cb.toggled.connect(self.max_tokens_spin.setDisabled)
        self.auto_budget_cb.toggled.connect(self._save_settings)
        self.undated_cb.toggled.connect(self._save_settings)

    @Slot()
    def _on_template_combo_changed(self) -> None:
        """Update selector affordances without overwriting the draft."""
        template = self._find_task_template(self.template_combo.currentData())
        self.use_template_btn.setEnabled(template is not None)
        if template is not None:
            self.template_combo.setToolTip(template.description)

    @Slot()
    def _on_use_template_clicked(self) -> None:
        """Copy the selected template into the editable task draft."""
        template = self._find_task_template(self.template_combo.currentData())
        if template is None:
            return
        self.operation_combo.setCurrentIndex(
            max(0, self.operation_combo.findData(template.operation))
        )
        if template.operation in {"revise", "condense"}:
            self.rag_cb.setChecked(False)
            self.world_context_cb.setChecked(False)
            self.spatial_cb.setChecked(False)
        self._loading_prompt = True
        try:
            self.custom_prompt_edit.setPlainText(template.content)
            self._applied_template = template
        finally:
            self._loading_prompt = False
        self._save_settings()

    @Slot()
    def _on_prompt_text_changed(self) -> None:
        """Mark edited template text as a custom draft and persist it."""
        if self._loading_prompt:
            return
        text = self.custom_prompt_edit.toPlainText()
        if self._applied_template is None or text != self._applied_template.content:
            self._select_template_id("")
            self._applied_template = None
        self._save_settings()

    def _find_task_template(self, template_id: object) -> TaskTemplate | None:
        """Return a template from the current snapshot by stable ID."""
        if not template_id:
            return None
        return next(
            (
                template
                for template in self._task_templates
                if template.template_id == str(template_id)
            ),
            None,
        )

    def _select_template_id(self, template_id: str) -> None:
        """Select a task without applying its content."""
        index = self.template_combo.findData(template_id) if template_id else 0
        self.template_combo.setCurrentIndex(index if index >= 0 else 0)
        self._on_template_combo_changed()

    def _apply_recommended_template(self, context: dict[str, Any]) -> None:
        """Seed an untouched draft from create/update intent."""
        template = self._recommended_template(context)
        if template is not None:
            self._select_template_id(template.template_id)
            self._on_use_template_clicked()

    def _recommended_template(self, context: dict[str, Any]) -> TaskTemplate | None:
        """Find the preferred task for the active description."""
        intent = (
            TaskIntent.UPDATE
            if str(context.get("existing_description") or "").strip()
            else TaskIntent.CREATE
        )
        preferred_id = (
            "revise_clarity_flow"
            if intent == TaskIntent.UPDATE
            else "create_complete_description"
        )
        return next(
            (item for item in self._task_templates if item.template_id == preferred_id),
            next(
                (item for item in self._task_templates if item.intent == intent),
                None,
            ),
        )

    def showEvent(self, event: QShowEvent) -> None:
        """Suggest a task when opening an empty panel without filling its draft."""
        super().showEvent(event)
        if self.custom_prompt_edit.toPlainText() or self.template_combo.currentData():
            return
        template = self._recommended_template(self._get_generation_context() or {})
        if template is not None:
            self._select_template_id(template.template_id)

    def apply_world_preferences(
        self,
        preferences: AIGenerationPreferences,
        templates: tuple[TaskTemplate, ...],
        *,
        reset: bool = False,
    ) -> None:
        """Restore the saved task and controls without starting an edit."""
        self._world_preferences_bound = True
        catalog_changed = self._task_templates != templates
        persona_changed = self._displayed_persona != preferences.persona
        previous = self._displayed_ai_values
        selection = str(self.template_combo.currentData() or "")
        if catalog_changed:
            self._task_templates = templates
            self._populate_template_combo()
        self._apply_generation_preferences(
            preferences, previous_selection=None if reset else selection, reset=reset
        )
        if hasattr(self, "_preview_epoch") and (
            reset
            or previous != self._displayed_ai_values
            or persona_changed
            or catalog_changed
        ):
            self.invalidate_context_preview()

    @staticmethod
    def _object_task_preferences(
        preferences: AIGenerationPreferences, object_type: str
    ) -> tuple[str, str]:
        """Return the saved template selection and draft for this editor type."""
        if object_type == "entity":
            return (
                preferences.selected_entity_template_id,
                preferences.entity_prompt_draft,
            )
        if object_type == "event":
            return (
                preferences.selected_event_template_id,
                preferences.event_prompt_draft,
            )
        return "", ""

    def _load_settings(self) -> None:
        """Load local provider and active-world generation settings."""
        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        with QSignalBlocker(self.provider_combo):
            provider = read_str_setting(settings, "ai_gen_last_provider", "LM Studio")
            if provider != "LM Studio":
                provider = "LM Studio"
                settings.setValue("ai_gen_last_provider", provider)
            index = self.provider_combo.findText(provider)
            if index >= 0:
                self.provider_combo.setCurrentIndex(index)
        object_type = str((self._get_generation_context() or {}).get("object_type", ""))
        context_key = (
            "ai_gen_entity_world_context_enabled"
            if object_type == "entity"
            else "ai_gen_event_world_context_enabled"
        )
        with QSignalBlocker(self.world_context_cb):
            self.world_context_cb.setChecked(
                read_bool_setting(settings, context_key, True)
            )
        if not self._world_preferences_bound:
            self._apply_generation_preferences(read_ai_preferences(settings))

    def _apply_generation_preferences(
        self,
        preferences: AIGenerationPreferences,
        *,
        previous_selection: str | None = None,
        reset: bool = False,
    ) -> None:
        """Render portable settings and record what the controls actually display."""
        object_type = str((self._get_generation_context() or {}).get("object_type", ""))
        with ExitStack() as stack:
            for control in (
                self.undated_cb,
                self.auto_budget_cb,
                self.operation_combo,
                self.max_tokens_spin,
                self.temperature_spin,
                self.rag_cb,
                self.spatial_cb,
                self.rag_limit_input,
                self.template_combo,
                self.custom_prompt_edit,
            ):
                stack.enter_context(QSignalBlocker(control))
            self.undated_cb.setChecked(preferences.include_undated)
            self.auto_budget_cb.setChecked(preferences.budget_mode == "auto")
            self.operation_combo.setCurrentIndex(
                max(0, self.operation_combo.findData(preferences.operation))
            )
            self.max_tokens_spin.setValue(preferences.max_tokens)
            self.max_tokens_spin.setDisabled(self.auto_budget_cb.isChecked())
            self.temperature_spin.setValue(preferences.temperature_percent)
            self.rag_cb.setChecked(preferences.rag_enabled)
            self.spatial_cb.setChecked(preferences.spatial_enabled)
            rag_limit = str(preferences.rag_limit)
            if reset or not self.rag_limit_input.isModified():
                if self.rag_limit_input.text() != rag_limit:
                    self.rag_limit_input.setText(rag_limit)
                self.rag_limit_input.setModified(False)
            self.rag_limit_input.setVisible(preferences.rag_enabled)
            if object_type in {"entity", "event"}:
                self._restore_task(preferences, object_type, previous_selection)
        self._displayed_persona = preferences.persona
        self._displayed_ai_values = self._generation_control_values(object_type)
        self._displayed_ai_values["rag_limit"] = preferences.rag_limit

    def _restore_task(
        self,
        preferences: AIGenerationPreferences,
        object_type: str,
        previous_selection: str | None,
    ) -> None:
        template_id, draft = self._object_task_preferences(preferences, object_type)
        previous = self._displayed_ai_values
        unchanged = (
            previous.get(f"selected_{object_type}_template_id") == template_id
            and previous.get(f"{object_type}_prompt_draft") == draft
        )
        selected = self._find_task_template(template_id)
        applied = selected is not None and draft == selected.content
        self._applied_template = selected if applied else None
        if self.custom_prompt_edit.toPlainText() != draft:
            self.custom_prompt_edit.setPlainText(draft)
        if unchanged and (
            previous_selection == "" or self._find_task_template(previous_selection)
        ):
            template_id = previous_selection or ""
        elif draft and not applied:
            template_id = ""
        self._select_template_id(template_id)

    @Slot()
    def _commit_rag_limit(self) -> None:
        """Publish the value only after the user finishes editing the field."""
        self.rag_limit_input.setModified(False)
        self._save_settings()

    def _generation_control_values(self, object_type: str) -> dict[str, Any]:
        """Collect the portable fields editable in this generation panel."""
        limit = self._displayed_ai_values.get(
            "rag_limit", AIGenerationPreferences().rag_limit
        )
        if not self.rag_limit_input.isModified():
            try:
                limit = int(self.rag_limit_input.text())
            except ValueError:
                pass
        values: dict[str, Any] = {
            "max_tokens": self.max_tokens_spin.value(),
            "budget_mode": "auto" if self.auto_budget_cb.isChecked() else "manual",
            "operation": self.operation_combo.currentData(),
            "include_undated": self.undated_cb.isChecked(),
            "temperature_percent": self.temperature_spin.value(),
            "rag_enabled": self.rag_cb.isChecked(),
            "spatial_enabled": self.spatial_cb.isChecked(),
            "rag_limit": limit,
        }
        if object_type in {"entity", "event"}:
            draft = self.custom_prompt_edit.toPlainText()
            selected = self._applied_template
            values[f"selected_{object_type}_template_id"] = (
                selected.template_id
                if selected is not None and draft == selected.content
                else ""
            )
            values[f"{object_type}_prompt_draft"] = draft
        return values

    @Slot()
    def _save_settings(self) -> None:
        """Update locally edited values and notify the world persistence owner."""
        if self._initializing_generation:
            return
        try:
            settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
            settings.setValue("ai_gen_last_provider", self.provider_combo.currentText())
            context = self._get_generation_context() or {}
            object_type = str(context.get("object_type") or "")
            if object_type in {"entity", "event"}:
                settings.setValue(
                    f"ai_gen_{object_type}_world_context_enabled",
                    self.world_context_cb.isChecked(),
                )
            values = self._generation_control_values(object_type)
            changed = {
                field: value
                for field, value in values.items()
                if self._displayed_ai_values.get(field) != value
            }
            self._displayed_ai_values = values
            if hasattr(self, "_preview_epoch"):
                self.invalidate_context_preview()
            if changed:
                self.preferences_changed.emit(changed)
        except Exception as e:
            logger.error(
                "Failed to save generation settings error_type=%s stack=%s",
                type(e).__name__,
                safe_stack(e),
            )

    def _sync_context_controls(self) -> None:
        """Show the context control appropriate for the current object type."""
        context = self._get_generation_context() or {}
        is_event = context.get("object_type") == "event"
        self.world_context_cb.setVisible(
            context.get("object_type") in {"entity", "event"}
        )
        self.spatial_cb.setVisible(not is_event)
        self.entity_context_mode.setVisible(context.get("object_type") == "entity")
        self.entity_context_mode.setEnabled(self.world_context_cb.isChecked())

    def _get_provider_id(self) -> str:
        """Get provider ID from combo box selection."""
        provider_map = {
            "LM Studio": "lmstudio",
            "OpenAI": "openai",
            "Google Vertex AI": "google",
            "Anthropic": "anthropic",
        }
        return provider_map.get(self.provider_combo.currentText(), "lmstudio")

    @Slot()
    def _on_generate_clicked(self) -> None:
        """Handle generate button click."""
        logger.debug("Generate clicked.")
        # Get context from parent (Entity/Event)
        context = self._get_generation_context()
        if not context:
            logger.warning("Generation aborted: No context found.")
            self.status_label.setText("Error: Could not get context for generation")
            return
        self._sync_context_controls()

        logger.debug(f"Generation context retrieved: {context.keys()}")
        self._generation_target_id = str(context.get("object_id") or "") or None
        self._generation_source_hash = self._hash_source_description(context)

        # Validate custom prompt
        user_prompt = self.custom_prompt_edit.toPlainText().strip()
        if not user_prompt:
            self.status_label.setText("Error: Custom prompt is empty")
            return

        # Build prompt using PromptBuilder service
        builder = PromptBuilder(system_prompt=self._get_system_prompt())
        context_str = builder.build_context_string(context)
        retrieval_query = build_retrieval_query(user_prompt, context)
        user_prompt = builder.substitute_variables(user_prompt, context)
        object_type = str(context.get("object_type") or "")
        authoring_enabled = object_type in {"entity", "event"} and (
            self.world_context_cb.isChecked()
        )
        spatial_enabled = object_type != "event" and self.spatial_cb.isChecked()
        prompt_sections = builder.construct_sections(
            context_str,
            user_prompt,
            include_rag_placeholder=self.rag_cb.isChecked(),
            include_spatial_placeholder=spatial_enabled,
            include_authoring_placeholder=authoring_enabled,
            object_type=object_type,
        )
        prompt = builder.render_prompt(prompt_sections)
        self.status_label.setText("Generating with context...")

        # Get temperature as float (0.0-2.0)
        temperature = self.temperature_spin.value() / 100.0

        window = self.window()
        db_path = getattr(window, "db_path", None)
        self._current_db_path = db_path

        if (self.rag_cb.isChecked() or authoring_enabled) and not db_path:
            logger.warning("Context enabled but could not find db_path on window.")

        # Save settings
        self._save_settings()

        try:
            # Create provider
            provider_id = self._get_provider_id()
            logger.info(f"Creating LLM provider: {provider_id}")
            self._current_provider = create_provider(provider_id)

            # Start generation
            prompt_length = sum(len(str(value)) for value in prompt.values())
            logger.info(
                "Starting generation: provider=%s prompt_chars=%d",
                provider_id,
                prompt_length,
            )
            self._start_generation(
                prompt,
                temperature,
                db_path,
                object_id=context.get("object_id") or None,
                object_type=context.get("object_type") or None,
                retrieval_query=retrieval_query,
                prompt_sections=prompt_sections,
            )

        except Exception as e:
            logger.error(
                "Failed to create provider error_type=%s stack=%s",
                type(e).__name__,
                safe_stack(e),
            )
            self.status_label.setText(f"Error: {str(e)}")

    def _get_system_prompt(self) -> str:
        """Get the persona (system prompt) from settings.

        Loads the global persona associated with the current world settings.
        Unlike previous versions, this is NOT overridden by the Task Template.

        Returns:
            str: The configured persona, or default if not set.

        """
        try:
            settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)

            # Load from settings (was "Basic Assistant Prompt", now "Persona")
            custom_prompt = read_ai_preferences(settings).persona

            if custom_prompt:
                logger.debug("Using configured Persona from QSettings")
                return custom_prompt

            # Fallback to hardcoded default
            logger.debug("Using DEFAULT_SYSTEM_PROMPT")
            return DEFAULT_SYSTEM_PROMPT

        except Exception as e:
            logger.warning(
                "Failed to load system prompt error_type=%s", type(e).__name__
            )
            return DEFAULT_SYSTEM_PROMPT

    def _get_generation_context(self) -> Optional[dict]:
        """Get context from provider or parent editor for prompt construction.

        Returns:
            dict: Context with name, type, description, etc.

        """
        # 1. Try explicit provider
        if self._context_provider:
            return self._context_provider.get_generation_context()

        # 2. Fallback: Traverse up hierarchy (Legacy support)
        context = {}
        current = self.parent()
        max_depth = 10  # Prevent infinite loops
        depth = 0
        found_editor = False

        while current and depth < max_depth:
            # Check if this widget looks like an editor
            if hasattr(current, "name_edit"):
                found_editor = True
                context["name"] = current.name_edit.text()

                if hasattr(current, "type_edit"):
                    if isinstance(current.type_edit, QComboBox):
                        context["type"] = current.type_edit.currentText()
                    else:
                        context["type"] = current.type_edit.text()

                if hasattr(current, "desc_edit"):
                    context["existing_description"] = current.desc_edit.toPlainText()

                # Check for Lore Date (EventEditor specific)
                if hasattr(current, "temporal_widget"):
                    formatted = current.temporal_widget.get_formatted_start_text()
                    if formatted:
                        context["lore_date"] = formatted
                elif hasattr(current, "date_edit"):
                    # Legacy fallback
                    if hasattr(current.date_edit, "lbl_preview"):
                        text = current.date_edit.lbl_preview.text()
                        if text:
                            context["lore_date"] = text

                # Found the editor, stop traversing
                break

            # Move up
            current = current.parent()
            depth += 1

        return context if found_editor else None

    @staticmethod
    def _hash_source_description(context: dict[str, Any]) -> str:
        """Hash draft fields that determine the generation request."""
        source = str(context.get("existing_description") or "")
        if context.get("object_type") in {"event", "entity"}:
            source += f"\n{context.get('authoring_date')!r}"
            if context.get("authoring_timing"):
                source += f"\n{context['authoring_timing']}"
            source += f"\n{context.get('entity_context_mode')!r}"
        return hashlib.sha256(source.encode("utf-8")).hexdigest()

    def _get_audit_template_snapshot(self) -> dict[str, Any]:
        """Return the selected task identity and a stable content hash."""
        template = self._find_task_template(self.template_combo.currentData())
        if template is None:
            content = self.custom_prompt_edit.toPlainText()
            return {
                "template_id": None,
                "name": "Custom task",
                "intent": TaskIntent.GENERAL.value,
                "source": "custom",
                "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            }

        return {
            "template_id": template.template_id,
            "name": template.name,
            "intent": template.intent.value,
            "source": template.source.value,
            "content_hash": hashlib.sha256(
                template.content.encode("utf-8")
            ).hexdigest(),
        }

    def _construct_prompt(self, context_str: str, user_prompt: str) -> Dict[str, str]:
        """Construct the final prompt with persona and delimited context.

        .. deprecated::
            Use :class:`~src.services.prompt_builder.PromptBuilder` instead.
            Kept for backward compatibility with external callers.

        Args:
            context_str: Formatted context string with entity/event details.
            user_prompt: User's custom prompt/task.

        Returns:
            Dict[str, str]: Structured prompt dictionary.

        """
        builder = PromptBuilder(system_prompt=self._get_system_prompt())
        return builder.construct_prompt(
            context_str,
            user_prompt,
            include_rag_placeholder=self.rag_cb.isChecked(),
            include_spatial_placeholder=self.spatial_cb.isChecked(),
        )

    def _start_generation(
        self,
        prompt: dict[str, str],
        temperature: float,
        db_path: Optional[str] = None,
        object_id: Optional[str] = None,
        object_type: Optional[str] = None,
        retrieval_query: str = "",
        prepared_request: GenerationRequest | None = None,
        prompt_sections: PromptSections = (),
    ) -> None:
        """Start generation in worker thread."""
        self._audit_interaction_id = new_interaction_id()
        self._audit_started_at = time.monotonic()
        self._audit_provider_id = self._get_provider_id()
        self._audit_template = self._get_audit_template_snapshot()
        self._audit_generation_logged = False

        # Update UI
        self.generate_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.status_label.setText("Generating...")
        self._last_spatial_context = None
        self._set_spatial_used_visible(False)
        self._last_world_context = None
        self._set_world_context_used_visible(False)

        request = prepared_request or self._capture_generation_request(
            prompt,
            temperature,
            db_path,
            object_id,
            object_type,
            retrieval_query,
            prompt_sections,
        )
        self._worker = GenerationWorker(
            self._current_provider,
            prompt,
            self.max_tokens_spin.value(),
            temperature,
            request=request,
        )

        # Connect signals
        self._worker.generation_complete.connect(
            self._on_generation_complete, Qt.ConnectionType.QueuedConnection
        )
        self._worker.generation_error.connect(
            self._on_generation_error, Qt.ConnectionType.QueuedConnection
        )
        self._worker.finished.connect(
            self._on_worker_finished, Qt.ConnectionType.QueuedConnection
        )

        # Start worker
        self._worker.start()

    def _capture_generation_request(
        self,
        prompt: dict[str, str],
        temperature: float,
        db_path: str | None,
        object_id: str | None,
        object_type: str | None,
        retrieval_query: str,
        prompt_sections: PromptSections = (),
    ) -> GenerationRequest:
        """Capture identity, mode and one date for both preview and generation."""
        current_context = self._get_generation_context() or {}
        # Exact identity is preferred; names support legacy contexts without IDs.
        exclude_names = (
            [str(current_context["name"])] if current_context.get("name") else []
        )
        current_object_type = str(current_context.get("object_type") or "")
        authoring_enabled = current_object_type in {"entity", "event"} and (
            self.world_context_cb.isChecked()
        )
        spatial_enabled = current_object_type != "event" and self.spatial_cb.isChecked()
        active_map_id = (
            self._resolve_active_map_id()
            if spatial_enabled or (authoring_enabled and current_object_type == "event")
            else None
        )
        playhead_date = (
            self._resolve_playhead_date()
            if spatial_enabled or authoring_enabled
            else None
        )

        # Create worker
        return desktop_request(
            GenerationRequest(
                prompt=dict(prompt),
                prompt_sections=prompt_sections,
                max_tokens=(
                    output_allowance(
                        str(current_context.get("existing_description", "")),
                        str(self.operation_combo.currentData()),
                    )
                    if self.auto_budget_cb.isChecked()
                    else self.max_tokens_spin.value()
                ),
                temperature=temperature,
                db_path=db_path,
                rag_limit=self._get_rag_limit(),
                retrieval_query=retrieval_query,
                exclude_names=tuple(exclude_names),
                target_id=object_id,
                source_hash=self._hash_source_description(current_context),
                include_undated=self.undated_cb.isChecked(),
                operation=str(self.operation_combo.currentData()),
                budget_mode="auto" if self.auto_budget_cb.isChecked() else "manual",
                object_type=object_type,
                active_map_id=active_map_id,
                playhead_date=playhead_date,
                spatial_enabled=spatial_enabled,
                rag_enabled=self.rag_cb.isChecked(),
                authoring_context_enabled=authoring_enabled,
                entity_context_mode=(
                    self.entity_context_mode.mode
                    if current_object_type == "entity"
                    else "all_history"
                ),
                authoring_timing=current_context.get("authoring_timing", ""),
                authoring_date=(
                    playhead_date
                    if current_object_type == "entity"
                    else float(current_context["authoring_date"])
                    if current_context.get("authoring_date") is not None
                    else None
                ),
            ),
            self._get_provider_id(),
        )

    def _preview_spatial_context(self, db_path: str, context: dict) -> Optional[str]:
        """Run the same spatial lookup the worker performs, for preview use."""
        object_id = context.get("object_id") or ""
        object_type = context.get("object_type") or ""
        active_map_id = self._resolve_active_map_id()
        if not (object_id and object_type and active_map_id):
            return None
        return lookup_spatial_context(
            db_path,
            object_id,
            object_type,
            active_map_id,
            self._resolve_playhead_date(),
        )

    def _resolve_playhead_date(self) -> Optional[float]:
        """Return the active timeline playhead when embedded in MainWindow."""
        try:
            accepted = getattr(
                getattr(self.window(), "time_coordinator", None),
                "current_playhead_time",
                None,
            )
            if accepted is not None:
                return float(accepted)
            timeline = getattr(self.window(), "timeline", None)
            if timeline is None:
                return None
            return float(timeline.get_playhead_time())
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug("Failed to resolve playhead date: %s", exc)
            return None

    def _resolve_active_map_id(self) -> Optional[str]:
        """Walk the widget tree to find the MainWindow's active map id.

        Uses :meth:`MapWidget.get_selected_map_id` via the main window's
        ``map_widget`` attribute. Returns ``None`` if the widget is not
        embedded under a main window that exposes a map widget — in that
        case the spatial-context feature cleanly stands down.
        """
        window = self.window()
        try:
            map_widget = getattr(window, "map_widget", None)
            if map_widget is None:
                return None
            getter = getattr(map_widget, "get_selected_map_id", None)
            if getter is None:
                return None
            map_id = getter()
            return str(map_id) if map_id else None
        except Exception as e:  # pragma: no cover - defensive
            logger.debug("Failed to resolve active map id: %s", e)
            return None

    def _resolve_db_path(self) -> Optional[str]:
        """Find the active world's immutable database path."""
        current: QObject | None = self
        while current:
            db_path = getattr(current, "db_path", None)
            if db_path:
                return str(db_path)
            parent = current.parent()
            if parent is not None:
                current = parent
                continue
            if isinstance(current, QWidget):
                window = current.window()
                if window != current:
                    current = window
                    continue
            break
        return None

    def _preview_authoring_context(
        self,
        db_path: str,
        context: dict[str, Any],
    ) -> str:
        """Resolve the exact authoritative block used by generation."""
        object_id = str(context.get("object_id") or "")
        if context.get("object_type") == "entity":
            entity_snapshot = lookup_entity_authoring_context(db_path, object_id)
            return (
                format_entity_authoring_context(entity_snapshot)
                if entity_snapshot is not None
                else ""
            )
        event_snapshot = lookup_event_authoring_context(
            db_path,
            object_id,
            draft_timing=context.get("authoring_timing", ""),
            context_date=(
                float(context["authoring_date"])
                if context.get("authoring_date") is not None
                else None
            ),
            active_map_id=self._resolve_active_map_id(),
        )
        return (
            format_event_authoring_context(event_snapshot)
            if event_snapshot is not None
            else ""
        )

    def _calendar_month_names(self) -> tuple[str, ...]:
        """Return active-calendar month names and abbreviations for validation."""
        window = self.window()
        converter = getattr(window, "calendar_converter", None)
        config = getattr(converter, "_config", None)
        months = list(getattr(config, "months", ()))
        for variant in getattr(config, "year_variants", ()):
            months.extend(getattr(variant, "months", ()))
        names: list[str] = []
        for month in months:
            for value in (
                getattr(month, "name", ""),
                getattr(month, "abbreviation", ""),
            ):
                text = str(value).strip()
                if text and text not in names:
                    names.append(text)
        return tuple(names)

    def _calendar_era_names(self) -> tuple[str, ...]:
        """Return the active calendar's configured era label."""
        converter = getattr(self.window(), "calendar_converter", None)
        config = getattr(converter, "_config", None)
        epoch = str(getattr(config, "epoch_name", "")).strip()
        return (epoch,) if epoch else ()

    def _known_generation_dates(self) -> tuple[float, ...]:
        """Return dates explicitly supplied to the active generation task."""
        worker = self._worker
        if worker is None:
            return ()
        values = (
            worker.authoring_date,
            worker.playhead_date,
            *worker.description_date_values,
        )
        return tuple(float(value) for value in values if value is not None)

    def _set_spatial_used_visible(
        self, visible: bool, *, has_context: bool = False
    ) -> None:
        """Toggle visibility of the spatial-context transparency row.

        Args:
            visible: Whether to show the label at all.
            has_context: When True, the "Show" link is revealed so the user
                can inspect the injected text. When False, the label carries
                a muted "no spatial context" hint only.
        """
        self.spatial_used_label.setVisible(visible)
        self.spatial_show_btn.setVisible(visible and has_context)

    def _set_world_context_used_visible(
        self, visible: bool, *, has_context: bool = False
    ) -> None:
        """Toggle the Event World Context transparency row."""
        self.world_context_used_label.setVisible(visible)
        self.world_context_show_btn.setVisible(visible and has_context)

    def _get_rag_limit(self) -> int:
        """Safely retrieve RAG limit from input."""
        try:
            return int(self.rag_limit_input.text())
        except (ValueError, AttributeError):
            return 3  # Default fallback

    # def _on_chunk_received(self, chunk: str):
    #     """Handle streaming chunk."""
    #     self.preview_text.appendPlainText(chunk)

    @Slot(object)
    def _on_generation_complete(self, reply: ModelReply) -> None:
        """Handle generation completion by showing review dialog."""
        text = reply.content
        logger.info(f"Generation complete. Received {len(text)} characters.")
        self.status_label.setText(f"Generated {len(text)} characters")
        self.generate_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

        worker_prompt: GenerationPrompt | None = None
        worker_model = "unknown"
        worker_rag_context: Optional[str] = None
        worker_spatial_context: Optional[str] = None
        worker_spatial_requested = False
        worker_authoring_context: Optional[str] = None
        worker_authoring_requested = False
        parameters: dict[str, Any] = {}
        target: dict[str, Any] = {
            "target_id": self._generation_target_id,
            "source_hash": self._generation_source_hash,
        }
        if self._worker:
            worker_prompt = self._worker.prompt
            worker_rag_context = self._worker.rag_context_used
            worker_spatial_context = self._worker.spatial_context_used
            worker_spatial_requested = self._worker.spatial_enabled
            worker_authoring_context = self._worker.authoring_context_used
            worker_authoring_requested = self._worker.authoring_context_enabled
            parameters = {
                "max_tokens": self._worker.max_tokens,
                "temperature": self._worker.temperature,
                "rag_limit": self._worker.rag_limit,
                "rag_enabled": self._worker.rag_enabled,
                "spatial_enabled": self._worker.spatial_enabled,
                "authoring_context_enabled": (self._worker.authoring_context_enabled),
            }
            target.update(
                {
                    "object_type": self._worker.object_type,
                    "active_map_id": self._worker.active_map_id,
                }
            )
            try:
                worker_model = self._worker.provider.get_model_name()
            except Exception:
                pass

        audit_path = get_world_audit_log_path(self._current_db_path)
        interaction_id = self._audit_interaction_id or new_interaction_id()
        if worker_prompt is not None:
            duration_ms = None
            if self._audit_started_at is not None:
                duration_ms = int((time.monotonic() - self._audit_started_at) * 1000)
            log_generation_event(
                interaction_id=interaction_id,
                prompt=worker_prompt,
                source="LLMGenerationWidget",
                provider=self._audit_provider_id,
                model=reply.model or worker_model,
                status="success",
                response=reply.to_dict(),
                parameters=parameters,
                template=self._audit_template,
                target=target,
                context={
                    "rag": worker_rag_context,
                    "spatial": worker_spatial_context,
                    "authoring": worker_authoring_context,
                },
                duration_ms=duration_ms,
                audit_path=audit_path,
            )
            self._audit_generation_logged = True

        current_context = self._get_generation_context() or {}
        current_target_id = str(current_context.get("object_id") or "") or None
        current_source_hash = self._hash_source_description(current_context)
        if (
            current_target_id != self._generation_target_id
            or current_source_hash != self._generation_source_hash
        ):
            log_review_event(
                interaction_id=interaction_id,
                action="context_changed",
                raw_text=text,
                presented_text=text,
                reviewed_text=text,
                source="LLMGenerationWidget",
                audit_path=audit_path,
            )
            self.status_label.setText("Result discarded: editor context changed")
            QMessageBox.warning(
                self,
                "Generation Context Changed",
                "The selected item or its description changed while the model was "
                "working. The result was not applied. Generate again from the "
                "current editor state.",
            )
            return
        self._sync_context_controls()

        # Update the post-generation spatial-context transparency row.
        self._update_spatial_used_label(
            worker_spatial_requested, worker_spatial_context
        )
        self._update_world_context_used_label(
            worker_authoring_requested, worker_authoring_context
        )

        # Show review dialog
        from src.gui.dialogs.generation_review_dialog import (
            GenerationReviewDialog,
        )

        # Check if filtering is enabled in settings (defaults to True)
        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        filter_enabled = read_ai_preferences(settings).filter_reasoning

        # Filter out reasoning/thinking tags if enabled
        if filter_enabled:
            filtered_text = filter_reasoning_tags(text)
            if len(filtered_text) < len(text):
                logger.info(
                    f"Filtered {len(text) - len(filtered_text)} chars of reasoning tags"
                )
        else:
            filtered_text = text

        month_names = self._calendar_month_names()
        era_names = self._calendar_era_names()
        known_date_values = self._known_generation_dates()
        dialog = GenerationReviewDialog(
            generated_text=filtered_text,
            source_text=str(current_context.get("existing_description", "")),
            parent=self,
            reply=reply,
            month_names=month_names,
            era_names=era_names,
            known_date_values=known_date_values,
        )
        dialog.exec()  # Result code not needed, using dialog.get_result()

        result = dialog.get_review_result()
        result = replace(
            result,
            target_id=self._generation_target_id,
            source_hash=self._generation_source_hash,
        )
        final_text = result.text
        date_policy_blocked = result.action != GenerationApplyMode.DISCARD and bool(
            find_description_dates(
                final_text,
                month_names=month_names,
                era_names=era_names,
                known_date_values=known_date_values,
            )
        )
        if date_policy_blocked:
            logger.error("Blocked generated description containing an explicit date")
            result = replace(result, action=GenerationApplyMode.DISCARD)
            self.status_label.setText("Result blocked: remove explicit dates")
        audit_action = (
            "blocked_date_policy"
            if date_policy_blocked
            else dialog.action.value
            if dialog.action
            else "closed"
        )
        log_review_event(
            interaction_id=interaction_id,
            action=audit_action,
            raw_text=text,
            presented_text=filtered_text,
            reviewed_text=final_text,
            source="LLMGenerationWidget",
            rating=result.rating or None,
            comment=result.comment or None,
            audit_path=audit_path,
        )

        if result.action != GenerationApplyMode.DISCARD:
            self.text_generated.emit(result)

    def _audit_unsuccessful_generation(
        self, status: str, error: str | None = None
    ) -> None:
        """Record an error or cancellation once for the active generation."""
        worker = self._worker
        if (
            worker is None
            or self._audit_generation_logged
            or self._audit_interaction_id is None
        ):
            return

        model = "unknown"
        try:
            model = worker.provider.get_model_name()
        except Exception:
            pass

        duration_ms = None
        if self._audit_started_at is not None:
            duration_ms = int((time.monotonic() - self._audit_started_at) * 1000)
        log_generation_event(
            interaction_id=self._audit_interaction_id,
            prompt=worker.prompt,
            source="LLMGenerationWidget",
            provider=self._audit_provider_id,
            model=model,
            status=status,
            error=error,
            parameters={
                "max_tokens": worker.max_tokens,
                "temperature": worker.temperature,
                "rag_limit": worker.rag_limit,
                "rag_enabled": worker.rag_enabled,
                "spatial_enabled": worker.spatial_enabled,
                "authoring_context_enabled": worker.authoring_context_enabled,
            },
            template=self._audit_template,
            target={
                "target_id": self._generation_target_id,
                "source_hash": self._generation_source_hash,
                "object_type": worker.object_type,
                "active_map_id": worker.active_map_id,
            },
            context={
                "rag": worker.rag_context_used,
                "spatial": worker.spatial_context_used,
                "authoring": worker.authoring_context_used,
            },
            duration_ms=duration_ms,
            audit_path=get_world_audit_log_path(self._current_db_path),
        )
        self._audit_generation_logged = True

    @Slot(str)
    def _on_generation_error(self, error: str) -> None:
        """Handle generation error."""
        self._audit_unsuccessful_generation("error", error)
        logger.debug("Generation error presented in widget")
        self.status_label.setText(f"Error: {error}")
        self.generate_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    @Slot()
    def _on_worker_finished(self) -> None:
        """Delete a worker only after its thread has actually stopped."""
        worker = self.sender()
        if isinstance(worker, GenerationWorker):
            if worker._cancelled:
                self._audit_unsuccessful_generation("cancelled")
                self.status_label.setText("Generation cancelled")
                self.generate_btn.setEnabled(True)
            worker.deleteLater()
            if worker is self._worker:
                self._worker = None

    def _update_spatial_used_label(
        self, spatial_requested: bool, context_text: Optional[str]
    ) -> None:
        """Render the post-generation spatial-context transparency line.

        Three states:

        * Feature disabled (checkbox off): hide the row.
        * Enabled but no context injected: show a muted "no spatial context"
          hint that nudges the user toward richer map data.
        * Enabled and context injected: show a summary + clickable "Show"
          link that opens the full injected text in a modal dialog.
        """
        if not spatial_requested:
            self._last_spatial_context = None
            self._set_spatial_used_visible(False)
            return

        if context_text:
            self._last_spatial_context = context_text
            summary = self._summarise_spatial_context(context_text)
            self.spatial_used_label.setText(f"Spatial context used · {summary}")
            self._set_spatial_used_visible(True, has_context=True)
        else:
            self._last_spatial_context = None
            self.spatial_used_label.setText(
                "No spatial context available for this entity on the active map."
            )
            self._set_spatial_used_visible(True, has_context=False)

    def _update_world_context_used_label(
        self, requested: bool, context_text: Optional[str]
    ) -> None:
        """Show whether deterministic World Context was injected."""
        if not requested:
            self._last_world_context = None
            self._set_world_context_used_visible(False)
            return
        if context_text:
            self._last_world_context = context_text
            self.world_context_used_label.setText("World Context used")
            self._set_world_context_used_visible(True, has_context=True)
        else:
            self._last_world_context = None
            self.world_context_used_label.setText(
                "No authoritative World Context was available."
            )
            self._set_world_context_used_visible(True, has_context=False)

    @staticmethod
    def _summarise_spatial_context(context_text: str) -> str:
        """Produce a one-line summary of an injected spatial-context block."""
        for line in context_text.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("["):
                return stripped
        return "details available"

    @Slot()
    def _on_show_spatial_context_clicked(self) -> None:
        """Open a modal dialog showing the raw injected spatial-context text."""
        if not self._last_spatial_context:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Spatial Context Used")
        dlg.resize(520, 360)
        dlg.setStyleSheet(StyleHelper.get_dialog_base_style())
        layout = QVBoxLayout(dlg)
        info = QLabel(
            "Exact text inserted into the prompt in place of {{SPATIAL_CONTEXT}}."
        )
        info.setStyleSheet(StyleHelper.get_preview_label_style())
        layout.addWidget(info)
        text_edit = declare_inspection(
            QPlainTextEdit(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-spatial-context-clicked-text-edit|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-spatial-context-clicked-text-edit",
        )
        text_edit.setPlainText(self._last_spatial_context)
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet(
            f"{StyleHelper.get_input_field_style()}font-family: Consolas, monospace;"
        )
        layout.addWidget(text_edit)
        btn_row = QHBoxLayout()
        close_btn = declare_inspection(
            QPushButton("Close"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-spatial-context-clicked-close-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-spatial-context-clicked-close-btn",
        )
        close_btn.clicked.connect(dlg.accept)
        close_btn.setStyleSheet(StyleHelper.get_primary_button_style())
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)
        dlg.exec()

    @Slot()
    def _on_show_world_context_clicked(self) -> None:
        """Open a modal showing the exact injected World Context text."""
        if not self._last_world_context:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("World Context Used")
        dlg.resize(560, 400)
        dlg.setStyleSheet(StyleHelper.get_dialog_base_style())
        layout = QVBoxLayout(dlg)
        info = QLabel("Exact authoritative context inserted into the prompt.")
        info.setStyleSheet(StyleHelper.get_preview_label_style())
        layout.addWidget(info)
        text_edit = declare_inspection(
            QPlainTextEdit(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-world-context-clicked-text-edit|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-world-context-clicked-text-edit",
        )
        text_edit.setPlainText(self._last_world_context)
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet(
            f"{StyleHelper.get_input_field_style()}font-family: Consolas, monospace;"
        )
        layout.addWidget(text_edit)
        close_btn = declare_inspection(
            QPushButton("Close"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-world-context-clicked-close-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-show-world-context-clicked-close-btn",
        )
        close_btn.clicked.connect(dlg.accept)
        close_btn.setStyleSheet(StyleHelper.get_primary_button_style())
        button_row = QHBoxLayout()
        button_row.addStretch()
        button_row.addWidget(close_btn)
        layout.addLayout(button_row)
        dlg.exec()

    @Slot()
    def _on_cancel_clicked(self) -> None:
        """Handle cancel button click."""
        if self._worker:
            self._worker.cancel()

        self.status_label.setText("Cancelling generation...")
        self.generate_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)

    def _shutdown_worker(self) -> None:
        """Request cancellation and retain the thread until it has stopped."""
        preview_worker = self._preview_worker
        if preview_worker is not None and preview_worker.isRunning():
            preview_worker.cancel()
            preview_worker.wait()
        worker = self._worker
        if worker is None or not worker.isRunning():
            return
        worker.cancel()
        if not worker.wait(5000):
            logger.warning("Generation worker did not stop within shutdown timeout")

    def closeEvent(self, event: QCloseEvent) -> None:
        """Stop active generation before the widget can be destroyed."""
        self._shutdown_worker()
        super().closeEvent(event)

    @Slot()
    def _init_context_preview(self) -> None:
        """Initialize background preview ownership independently from controls."""
        self._preview_worker: GenerationWorker | None = None
        self._preview_dialog: PreparedGenerationDialog | None = None
        self._preview_epoch = 0
        self._preview_refresh_pending = False
        self._prepared_request: GenerationRequest | None = None

    def invalidate_context_preview(self) -> None:
        """Invalidate frozen preparation after relevant saved-state changes."""
        self._preview_epoch += 1
        self._prepared_request = None
        if self._preview_dialog is not None:
            self._preview_dialog.invalidate()

    def _open_entity_prompt_preview(self) -> None:
        from src.gui.dialogs.prepared_generation_dialog import PreparedGenerationDialog

        dialog = PreparedGenerationDialog(self)
        self._preview_dialog = dialog
        dialog.refresh_requested.connect(self._refresh_entity_prompt_preview)
        dialog.generate_requested.connect(self._generate_prepared_preview)
        self._refresh_entity_prompt_preview()
        dialog.exec()
        self._preview_dialog = None
        self._preview_epoch += 1
        if self._preview_worker is not None:
            self._preview_worker.cancel()
        dialog.deleteLater()

    def _refresh_entity_prompt_preview(self) -> None:
        if self._preview_worker is not None and self._preview_worker.isRunning():
            self._preview_refresh_pending = True
            return
        context = self._get_generation_context() or {}
        task = self.custom_prompt_edit.toPlainText().strip()
        dialog = self._preview_dialog
        if dialog is None:
            return
        if not task:
            dialog.status.setText("Enter a prompt before preparing a preview.")
            return
        self.invalidate_context_preview()
        dialog.status.setText("Preparing context…")
        builder = PromptBuilder(system_prompt=self._get_system_prompt())
        retrieval_query = build_retrieval_query(task, context)
        object_type = str(context.get("object_type", "entity"))
        prompt_sections = builder.construct_sections(
            builder.build_context_string(context),
            builder.substitute_variables(task, context),
            include_rag_placeholder=self.rag_cb.isChecked(),
            include_spatial_placeholder=object_type != "event"
            and self.spatial_cb.isChecked(),
            include_authoring_placeholder=self.world_context_cb.isChecked(),
            object_type=object_type,
        )
        prompt = builder.render_prompt(prompt_sections)
        request = self._capture_generation_request(
            prompt,
            self.temperature_spin.value() / 100.0,
            self._resolve_db_path(),
            str(context.get("object_id") or "") or None,
            object_type,
            retrieval_query,
            prompt_sections,
        )
        epoch = self._preview_epoch
        worker = GenerationWorker(
            None,
            prompt,
            request.max_tokens,
            request.temperature,
            request=request,
            preview_only=True,
        )
        self._preview_worker = worker
        worker.context_prepared.connect(
            lambda snapshot: self._present_prepared_preview(request, epoch, snapshot),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.generation_error.connect(
            lambda error: self._preview_error(epoch, error),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.finished.connect(
            self._on_preview_worker_finished, Qt.ConnectionType.QueuedConnection
        )
        worker.start()

    def _preview_error(self, epoch: int, error: str) -> None:
        if self._preview_dialog is not None and epoch == self._preview_epoch:
            self._preview_dialog.status.setText(error)

    @Slot()
    def _on_preview_worker_finished(self) -> None:
        worker = self.sender()
        if isinstance(worker, GenerationWorker):
            if worker is self._preview_worker:
                self._preview_worker = None
            worker.deleteLater()
            if self._preview_refresh_pending and self._preview_dialog is not None:
                self._preview_refresh_pending = False
                self._refresh_entity_prompt_preview()

    def _present_prepared_preview(
        self, request: GenerationRequest, epoch: int, snapshot: dict[str, Any]
    ) -> None:
        if epoch != self._preview_epoch or self._preview_dialog is None:
            return
        try:
            prepared = PreparedGeneration.from_dict(snapshot)
        except (KeyError, TypeError, ValueError):
            self._preview_error(epoch, "Prepared context is invalid. Choose Refresh.")
            return
        request = replace(
            request,
            prepared=prepared,
            max_tokens=prepared.diagnostics.get("output_allowance", request.max_tokens),
        )
        self._prepared_request = request
        self._preview_dialog.present_context(prepared)
        self._preview_dialog.present(
            prepared.prompt,
            self._prepared_preview_caption(request)
            + " "
            + " ".join(prepared.context_warnings),
        )

    def _prepared_preview_caption(self, request: GenerationRequest) -> str:
        label = self.entity_context_mode.combo.currentText()
        converter = getattr(self.window(), "calendar_converter", None)
        date = request.authoring_date
        caption = f"Captured {label}"
        if date is not None:
            display = (
                converter.format_datetime(date) if converter else format(date, ".12g")
            )
            caption += f"; viewing {display}"
        return (
            caption
            + f"; output allowance {request.max_tokens} tokens. Generate sends these exact messages."
        )

    def _generate_prepared_preview(self) -> None:
        request = self._prepared_request
        if request is None or self._preview_dialog is None:
            return
        context = self._get_generation_context() or {}
        if (
            request.source_hash != self._hash_source_description(context)
            or request.target_id != context.get("object_id")
            or request.db_path != self._resolve_db_path()
        ):
            self.invalidate_context_preview()
            return
        try:
            self._current_provider = create_provider(self._get_provider_id())
            self._generation_target_id = request.target_id
            self._generation_source_hash = request.source_hash
            self._start_generation(
                request.prompt,
                request.temperature,
                request.db_path,
                request.target_id,
                request.object_type,
                request.retrieval_query,
                prepared_request=request,
            )
            self._preview_dialog.accept()
        except Exception as error:
            self._preview_dialog.status.setText(str(error))

    def _on_preview_clicked(self) -> None:
        """Show prompt preview dialog."""
        context = self._get_generation_context()
        if context and context.get("object_type") in {"entity", "event"}:
            self._open_entity_prompt_preview()
            return
        if not context:
            QMessageBox.warning(
                self,
                "Preview Error",
                "Could not get context information for preview.\n\n"
                "Possible causes:\n"
                "• No item is currently loaded in the editor\n"
                "• Editor is in an invalid state\n\n"
                "To fix:\n"
                "1. Ensure an event or entity is loaded\n"
                "2. Try closing and reopening the editor\n"
                "3. If the issue persists, save your work and restart",
            )
            return
        self._sync_context_controls()

        # Reuse same logic as generate to ensure accuracy
        # Validate custom prompt
        user_prompt = self.custom_prompt_edit.toPlainText().strip()
        if not user_prompt:
            QMessageBox.warning(
                self,
                "Preview Error",
                "Please enter a prompt before previewing.\n\n"
                "The preview shows what will be sent to the AI, but requires\n"
                "a prompt to be entered in the text box above.\n\n"
                "To fix:\n"
                "1. Enter your generation prompt in the text field\n"
                "2. Click Preview Context again to see what will be sent",
            )
            return

        # Build prompt using PromptBuilder (same as generate path)
        builder = PromptBuilder(system_prompt=self._get_system_prompt())
        context_str = builder.build_context_string(context)
        retrieval_query = build_retrieval_query(user_prompt, context)
        user_prompt = builder.substitute_variables(user_prompt, context)
        object_type = str(context.get("object_type") or "")
        authoring_enabled = object_type in {"entity", "event"} and (
            self.world_context_cb.isChecked()
        )
        spatial_enabled = object_type != "event" and self.spatial_cb.isChecked()
        prompt_sections = builder.construct_sections(
            context_str,
            user_prompt,
            include_rag_placeholder=self.rag_cb.isChecked(),
            include_spatial_placeholder=spatial_enabled,
            include_authoring_placeholder=authoring_enabled,
            object_type=object_type,
        )

        # Show dialog
        dlg = QDialog(self)
        dlg.setWindowTitle("Prompt Preview")
        dlg.resize(600, 400)

        # Apply theme
        dlg.setStyleSheet(StyleHelper.get_dialog_base_style())

        layout = QVBoxLayout(dlg)

        # Resolve the active world's immutable path for enabled context sources.
        db_path = (
            self._resolve_db_path()
            if self.rag_cb.isChecked() or authoring_enabled or spatial_enabled
            else None
        )

        evidence = {}
        if authoring_enabled:
            evidence["authoring"] = (
                self._preview_authoring_context(db_path, context) if db_path else ""
            )

        # Perform RAG search for preview
        rag_context = ""
        if db_path and self.rag_cb.isChecked():
            # Show loading status (simple blocking for now as requested)
            try:
                rag_limit = self._get_rag_limit()
                if rag_limit > 0 and retrieval_query:
                    rag_service = RAGService(db_path)
                    logger.info(
                        "Preview RAG: Searching context query_chars=%d limit=%d",
                        len(retrieval_query),
                        rag_limit,
                    )
                    exclude_names = (
                        [str(context["name"])] if context.get("name") else []
                    )
                    rag_context = rag_service.get_context(
                        retrieval_query,
                        top_k=rag_limit,
                        **retrieval_exclusion_kwargs(
                            object_type,
                            str(context.get("object_id") or ""),
                            exclude_names,
                        ),
                    )
                    if rag_context:
                        logger.info(
                            f"Preview RAG: Found context ({len(rag_context)} chars)."
                        )
                    else:
                        logger.info("Preview RAG: No context found.")
            except Exception as e:
                logger.error(
                    "RAG preview failed error_type=%s stack=%s",
                    type(e).__name__,
                    safe_stack(e),
                )

            evidence["retrieved"] = (
                f"[Retrieved Context]\n{rag_context}" if rag_context else ""
            )

        # Resolve spatial context for preview, mirroring the worker's path
        if spatial_enabled and db_path:
            spatial_text = self._preview_spatial_context(db_path, context)
            evidence["spatial"] = (
                spatial_text
                if spatial_text
                else "[Spatial Context]\n(No spatial context available)"
            )
        prompt = builder.render_prompt(resolve_sections(prompt_sections, evidence))

        # Format for display in preview (show keys clearly)
        display_text = (
            f"--- SYSTEM ---\n{prompt.get('system', '')}\n\n"
            f"--- USER ---\n{prompt.get('user', '')}"
        )

        context_note = (
            "Enabled context sources have been resolved and included below."
            if self.rag_cb.isChecked() or authoring_enabled or spatial_enabled
            else "No optional context sources are enabled."
        )
        info = QLabel(
            "This is the prompt structure that will be sent to the LLM.\n"
            + context_note
        )
        # Re-apply text dim color manually or use a helper if available,
        # but StyleHelper.get_preview_label_style() looks appropriate or similar.
        info.setStyleSheet(StyleHelper.get_preview_label_style())
        layout.addWidget(info)

        text_edit = declare_inspection(
            QPlainTextEdit(),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-preview-clicked-text-edit|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-preview-clicked-text-edit",
        )
        text_edit.setPlainText(display_text)
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet(
            f"{StyleHelper.get_input_field_style()}font-family: Consolas, monospace;"
        )
        layout.addWidget(text_edit)

        btn_layout = QHBoxLayout()
        close_btn = declare_inspection(
            QPushButton("Close"),
            "src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-preview-clicked-close-btn|writing.ai|help-inspect-src-gui-widgets-llm-generation-widget-llmgenerationwidget-on-preview-clicked-close-btn",
        )
        close_btn.clicked.connect(dlg.accept)
        close_btn.setStyleSheet(StyleHelper.get_primary_button_style())

        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

        dlg.exec()

    def _get_substituted_prompt(self, user_prompt: str, context: dict) -> str:
        """Substitute variables like {name} in the user prompt.

        .. deprecated::
            Use :class:`~src.services.prompt_builder.PromptBuilder` instead.
            Kept for backward compatibility with external callers.

        Args:
            user_prompt: Raw user instruction.
            context: Context dictionary from editor.

        Returns:
            str: Substituted prompt.

        """
        return PromptBuilder().substitute_variables(user_prompt, context)
