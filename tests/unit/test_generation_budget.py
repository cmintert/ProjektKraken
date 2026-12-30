"""Bounds and source preservation for expanded generation experiments."""

from unittest.mock import patch

import pytest

from scripts.grounding_budget_benchmark import _archive
from scripts.grounding_cases import seed
from src.core.generation_budget import ContextBudgetError, EvidenceBudget, fits
from src.core.generation_grounding import GroundingPolicy
from src.core.generation_quality import estimate_tokens
from src.core.mcp_access import McpFailure
from src.services.generation_evidence import GenerationEvidenceSelector
from src.services.generation_experiments import GenerationExperiments
from src.services.rag_service import RAGService


@pytest.fixture
def store(qapp):
    experiments = GenerationExperiments()
    yield experiments
    experiments.reset()
    experiments._pool.shutdown(wait=True)


def prepare(store, case, path, arm, window):
    return store._prepare(
        case["snapshot"],
        dict(case["args"], grounding_variant=arm, model_context_window=window),
        str(path),
        {"_embedding": {"provider": "offline"}},
        maps=True,
    )


def test_section_reservations():
    sections = (
        ("subject", "draft"),
        ("task", "custom"),
        ("authoring", ""),
        ("retrieved", ""),
        ("spatial", ""),
    )
    assert EvidenceBudget.allocate(
        36864, "persona", "", sections, 8192
    ) == EvidenceBudget(36864, 8192, 4096, 2048)
    small = EvidenceBudget.allocate(4096, "persona", "", sections, 2048)
    assert 0 < small.spatial < small.retrieved < small.authoring < 1024
    with pytest.raises(ContextBudgetError):
        EvidenceBudget.allocate(4096, "persona", "", (("subject", "猫" * 4000),), 2048)


def test_archive_budget_keeps_whole_ranked_facts(store, tmp_path):
    path = tmp_path / "archive.kraken"
    case = _archive(path, 81)
    large = prepare(store, case, path, "F", 36864)
    small = prepare(store, case, path, "G", 4096)
    assert large["diagnostics"]["retained"] == 181
    assert 1 < small["diagnostics"]["retained"] < 181
    assert "authoring" in small["diagnostics"]["limited_sections"]
    for entry, window in ((large, 36864), (small, 4096)):
        block = entry["blocks"]["authoring"]
        assert "writing_ink: sapphire" in block
        assert estimate_tokens(block) <= entry["diagnostics"]["budget"]["authoring"]
        assert entry["parameters"]["max_tokens"] == 64
        assert fits(window, entry["baseline"], 64)
        assert all(
            "date of acquisition." in line
            for line in block.splitlines()
            if line.startswith("- entry")
        )
        assert entry["baseline"]["user"].endswith(case["args"]["task"])


def test_manual_window_and_frozen_output_override(store, tmp_path):
    path = tmp_path / "world.kraken"
    case = seed(path, 61)
    original = prepare(store, case, path, "E", None)
    expanded = prepare(store, case, path, "F", 4096)
    assert expanded["parameters"]["max_tokens"] == 2048
    assert original["parameters"]["max_tokens"] == 1024
    assert expanded["baseline"] == original["baseline"]
    assert set(expanded["blocks"]) == {"task", "subject"}
    for size in (None, 1024):
        with pytest.raises(McpFailure):
            prepare(store, case, path, "G", size)
    store.entries["trial"] = {**expanded, "state": "ready", "keys": {}, "trials": {}}
    with pytest.raises(McpFailure):
        store.start(
            "trial", {"idempotency_key": "over", "variant": {"max_tokens": 4096}}
        )
    assert not store.entries["trial"]["trials"]


def test_rag_budget_tracks_retained_sources():
    rag = RAGService("unused")
    selector = GenerationEvidenceSelector(GroundingPolicy("F"), "", "root")
    rag.selector = selector
    hits = [
        dict(
            object_type="entity",
            object_id=str(i),
            name=f"Record {i}",
            text_content="Description: " + "x" * 90,
        )
        for i in range(5)
    ]
    first = rag.format_hits(hits[:1], "none")
    selector.budget = EvidenceBudget(
        4096, 0, estimate_tokens("[Retrieved Context]\n" + first), 0
    )
    captured = []
    rag.capture_hits = captured.extend
    with patch.object(rag, "search", return_value=hits):
        assert rag.get_context("records", enrichment="none") == first
    assert captured == hits[:1]
    assert rag.source_references == (("entity", "0"),)
    assert selector.omitted == 4


def test_window_discovery_uses_exact_local_instance():
    from src.services.lmstudio_config import active_context_window

    with patch("src.services.lmstudio_config.requests.Session") as session:
        transport = session.return_value.__enter__.return_value
        reply = transport.get.return_value
        reply.status_code = 200
        reply.json.return_value = {
            "models": [
                {
                    "key": "other",
                    "max_context_length": 1024000,
                    "loaded_instances": [
                        {"id": "local", "config": {"context_length": 36864}}
                    ],
                }
            ]
        }
        assert active_context_window("https://example.org", "local") is None
        transport.get.assert_not_called()
        assert active_context_window("http://localhost:1234", "other") is None
        assert active_context_window("http://localhost:1234/v1", "local") == 36864
        assert transport.trust_env is False
        assert transport.get.call_args.kwargs["allow_redirects"] is False
        reply.status_code = 302
        assert active_context_window("http://localhost:1234", "local") is None


def test_desktop_window_resolved_only_in_preparation():
    from src.core.ai_generation import GenerationRequest
    from src.services.generation_evidence import desktop_request
    from src.services.generation_worker import GenerationWorker

    req = GenerationRequest(
        {"system": "persona", "user": "task"},
        budget_mode="auto",
        max_tokens=1024,
        prompt_sections=(("task", "task"),),
        rag_enabled=False,
    )
    assert desktop_request(req, "other") == req
    with (
        patch(
            "src.services.generation_worker.get_provider_settings_from_qsettings",
            return_value={},
        ),
        patch(
            "src.services.generation_worker.active_context_window", return_value=36864
        ) as detect,
    ):
        expanded = desktop_request(req)
        worker = GenerationWorker(None, req.prompt, 1024, 0.3, request=expanded)
        detect.assert_not_called()
        result = worker.prepare_context()
        assert result.diagnostics["budget"]["window"] == 36864
        assert result.prompt["user"] == "task"
        assert worker.max_tokens == result.diagnostics["output_allowance"] == 2048
        assert result.diagnostics["variant"] == "G"
        assert worker.prepare_context() == result
        detect.assert_called_once()


@pytest.mark.parametrize("window", [None, 4096])
def test_unverified_or_small_window_retains_original_request(window):
    from src.core.ai_generation import GenerationRequest
    from src.services.generation_evidence import desktop_request
    from src.services.generation_worker import GenerationWorker

    req = desktop_request(
        GenerationRequest(
            {"system": "persona", "user": "task"},
            budget_mode="auto",
            max_tokens=1024,
            prompt_sections=(("task", "task"),),
            rag_enabled=False,
        )
    )
    with (
        patch(
            "src.services.generation_worker.get_provider_settings_from_qsettings",
            return_value={},
        ),
        patch(
            "src.services.generation_worker.active_context_window", return_value=window
        ),
    ):
        worker = GenerationWorker(None, req.prompt, 1024, 0.3, request=req)
        result = worker.prepare_context()
        assert result.prompt == req.prompt
        assert worker.max_tokens == 1024
        assert result.diagnostics["variant"] == "A"


def test_preview_preserves_expanded_allowance(qtbot):
    from src.core.ai_generation import GenerationRequest
    from src.gui.dialogs.prepared_generation_dialog import PreparedGenerationDialog
    from src.gui.widgets.llm_generation_widget import LLMGenerationWidget
    from src.services.generation_evidence import desktop_request
    from src.services.generation_worker import GenerationWorker

    panel = LLMGenerationWidget()
    qtbot.addWidget(panel)
    dialog = PreparedGenerationDialog(panel)
    panel._preview_dialog = dialog
    request = desktop_request(
        GenerationRequest(
            {"system": "persona", "user": "task"},
            budget_mode="auto",
            max_tokens=1024,
            prompt_sections=(("task", "task"),),
            rag_enabled=False,
        )
    )
    with (
        patch(
            "src.services.generation_worker.get_provider_settings_from_qsettings",
            return_value={},
        ),
        patch(
            "src.services.generation_worker.active_context_window", return_value=8192
        ) as detect,
    ):
        prepared = GenerationWorker(
            None, request.prompt, 1024, 0.3, request=request
        ).prepare_context()
        panel._present_prepared_preview(
            request, panel._preview_epoch, prepared.to_dict()
        )
        frozen = panel._prepared_request
        sending = GenerationWorker(None, request.prompt, 1024, 0.3, request=frozen)
        assert sending.prepare_context().prompt == prepared.prompt
        assert sending.max_tokens == frozen.max_tokens == 2048
        detect.assert_called_once()
    panel._preview_dialog = None


def test_auto_output_cap_and_manual_override():
    from src.core.generation_budget import expanded_output

    assert expanded_output(12000, "auto") == 8192
    assert expanded_output(137, "manual") == 137
    assert expanded_output(12000, "manual") == 12000


def test_oversized_map_context_omitted_as_one_block():
    from src.core.ai_generation import GenerationRequest
    from src.services.generation_worker import GenerationWorker

    req = GenerationRequest(
        {"system": "persona", "user": "task"},
        grounding_variant="G",
        model_context_window=8192,
        db_path="unused",
        target_id="entity",
        object_type="entity",
        active_map_id="map",
        spatial_enabled=True,
        rag_enabled=False,
        prompt_sections=(("spatial", ""), ("task", "task")),
    )
    worker = GenerationWorker(None, req.prompt, 512, 0.3, request=req)
    with patch(
        "src.services.generation_worker.lookup_spatial_context",
        return_value="猫" * 3000,
    ):
        prepared = worker.prepare_context()
    assert prepared.spatial_context is None
    assert "猫" not in prepared.prompt["user"]
    assert prepared.diagnostics["limited_sections"] == ["spatial"]
    assert prepared.context_warnings
