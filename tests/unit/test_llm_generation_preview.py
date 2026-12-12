from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QPlainTextEdit

from src.app.constants import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.core.authoring_context import EntityAuthoringContext
from src.gui.widgets.llm_generation_widget import GenerationWorker, LLMGenerationWidget


@pytest.fixture
def widget(qtbot, tmp_path):
    """Fixture for LLMGenerationWidget."""
    original_format = QSettings.defaultFormat()
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path),
    )
    settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.clear()
    widget = LLMGenerationWidget()
    widget.undated_cb.setChecked(True)  # These tests explicitly exercise raw retrieval.
    qtbot.addWidget(widget)
    yield widget
    QSettings.setDefaultFormat(original_format)


@patch("src.services.generation_worker.RAGService")
def test_preview_rag_success(mock_rag_cls, widget, qtbot):
    """Verify preview works correctly with RAGService."""
    _assert_preview_rag_success(
        mock_rag_cls, widget, qtbot, world_context_enabled=False
    )


@patch("src.services.generation_worker.RAGService")
def test_preview_rag_with_world_context(mock_rag_cls, widget, qtbot):
    _assert_preview_rag_success(mock_rag_cls, widget, qtbot, world_context_enabled=True)


def _assert_preview_rag_success(mock_rag_cls, widget, qtbot, world_context_enabled):
    # 1. Setup RAG Mock
    mock_service = MagicMock()
    mock_rag_cls.return_value = mock_service
    mock_service.get_context.return_value = "Verified RAG Context"

    # 2. Setup Widget State
    widget.rag_cb.setChecked(True)
    widget.rag_limit_input.setText("2")
    widget.world_context_cb.setChecked(world_context_enabled)
    widget._resolve_playhead_date = MagicMock(return_value=10.0)
    widget._get_generation_context = MagicMock(
        return_value={
            "name": "Northwatch",
            "type": "Character",
            "object_type": "entity",
            "object_id": "northwatch-id",
            "existing_description": "Unrelated manuscript prose. " * 40,
        }
    )

    # Mock window traversal for db_path
    mock_window = MagicMock()
    mock_window.db_path = "dummy.db"
    widget.window = MagicMock(return_value=mock_window)

    widget.custom_prompt_edit.setPlainText(
        "Find past conflicts with {name} {{RAG_CONTEXT}}"
    )

    captured = {}

    def capture_preview(dialog):
        qtbot.waitUntil(lambda: widget._prepared_request is not None)
        text_edits = dialog.findChildren(QPlainTextEdit)
        assert len(text_edits) == 2
        assert dialog.context_details.isReadOnly()
        captured["display_text"] = dialog.text.toPlainText()
        return 0

    # Patch only exec(), retaining a real dialog and child widgets so layout
    # construction and preview rendering are still exercised.
    with (
        patch(
            "src.gui.widgets.llm_generation_widget.QDialog.exec",
            new=capture_preview,
        ),
        patch(
            "src.gui.widgets.llm_generation_widget.QMessageBox.warning"
        ) as mock_warning,
        patch(
            "src.services.generation_worker.lookup_entity_authoring_context",
            return_value=EntityAuthoringContext("northwatch-id"),
        ),
    ):
        widget._on_preview_clicked()

        mock_warning.assert_not_called()
        mock_rag_cls.assert_called_with("dummy.db")
        mock_service.get_context.assert_called_once()
        call_args = mock_service.get_context.call_args
        assert call_args.args[0] == (
            "Find past conflicts with Northwatch\nSubject: entity Northwatch"
        )
        assert call_args.kwargs == {
            "top_k": 2,
            "enrichment": "none",
            "exclude_object": ("entity", "northwatch-id"),
        }

        display_text = captured["display_text"]
        assert "Verified RAG Context" in display_text
        assert display_text.count("{{RAG_CONTEXT}}") == 1
        assert "Find past conflicts with Northwatch {{RAG_CONTEXT}}" in display_text
        assert ("[Authoritative Context]" in display_text) == world_context_enabled


@patch("src.services.generation_worker.RAGService")
@pytest.mark.parametrize("rag_enabled,rag_limit", [(False, "2"), (True, "0")])
def test_preview_skips_retrieval_when_disabled_or_zero(
    mock_rag_cls, widget, rag_enabled, rag_limit
):
    widget.world_context_cb.setChecked(False)
    widget.rag_cb.setChecked(rag_enabled)
    widget.rag_limit_input.setText(rag_limit)
    widget.custom_prompt_edit.setPlainText("Find conflicts")
    widget._get_generation_context = MagicMock(
        return_value={"name": "Northwatch", "object_type": "entity"}
    )
    widget._resolve_db_path = MagicMock(return_value="dummy.db")

    with patch("src.gui.widgets.llm_generation_widget.QDialog.exec", return_value=0):
        widget._on_preview_clicked()

    mock_rag_cls.assert_not_called()


@patch("src.services.generation_worker.RAGService")
def test_preview_and_generation_use_identical_retrieval_arguments(
    mock_rag_cls, widget, qtbot
):
    widget.world_context_cb.setChecked(False)
    context = {
        "name": "Northwatch",
        "object_id": "northwatch-id",
        "object_type": "entity",
        "existing_description": "Unrelated manuscript prose. " * 40,
    }
    widget._get_generation_context = MagicMock(return_value=context)
    widget._resolve_db_path = MagicMock(return_value="dummy.db")
    widget.rag_cb.setChecked(True)
    widget.rag_limit_input.setText("2")
    widget.custom_prompt_edit.setPlainText(
        "Expand {description}, focusing on political conflicts."
    )
    mock_rag_cls.return_value.get_context.return_value = "Relevant conflict"

    def finish_preview(_dialog):
        qtbot.waitUntil(lambda: widget._prepared_request is not None)
        return 0

    with patch(
        "src.gui.widgets.llm_generation_widget.QDialog.exec", new=finish_preview
    ):
        widget._on_preview_clicked()
    preview_call = mock_rag_cls.return_value.get_context.call_args

    widget.db_path = "dummy.db"
    with (
        patch.object(GenerationWorker, "start") as start,
        patch("src.gui.widgets.llm_generation_widget.create_provider"),
    ):
        widget._on_generate_clicked()
        start.assert_called_once()
    worker = widget._worker
    assert worker is not None
    assert not worker.isRunning()
    prepared = worker.prepare_context()

    assert preview_call.args[0] == (
        "Expand the subject, focusing on political conflicts.\n"
        "Subject: entity Northwatch"
    )
    assert preview_call == mock_rag_cls.return_value.get_context.call_args
    assert prepared.prompt["user"].count("Relevant conflict") == 1
    assert f"Expand {context['existing_description']}" in prepared.prompt["user"]


def test_quality_defaults_do_not_overwrite_saved_settings(widget, qtbot):
    settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.setValue("ai_gen_max_tokens", 3072)
    settings.setValue("ai_gen_budget_mode", "auto")
    settings.setValue("ai_gen_operation", "condense")
    other = LLMGenerationWidget()
    qtbot.addWidget(other)
    assert other.max_tokens_spin.value() == 3072
    assert other.auto_budget_cb.isChecked()
    assert other.operation_combo.currentData() == "condense"
    assert int(settings.value("ai_gen_max_tokens")) == 3072


def test_fresh_generation_uses_auto_budget(widget, qtbot):
    settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
    settings.clear()
    other = LLMGenerationWidget()
    qtbot.addWidget(other)
    assert other.auto_budget_cb.isChecked()
    assert not settings.contains("ai_gen_max_tokens")
