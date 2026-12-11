"""Exercise queued experiment preparation, frozen trials and session revocation."""

import asyncio
import json
import sqlite3
import threading
from contextlib import closing
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QMetaObject, Qt, QThread

from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.core.entities import Entity
from src.core.generation_experiment import fingerprint
from src.services.worker import DatabaseWorker

pytestmark = [pytest.mark.ci_fast, pytest.mark.real_qt_invoke]


def test_queued_generation_experiment(qtbot, db_service, monkeypatch, tmp_path):
    from src.integrations.mcp import discovery
    from src.services import generation_experiments

    retrieved = "[Retrieved Context]\nreference"
    draft = f"{retrieved}\n" + "Unrelated manuscript prose. " * 40
    subject = Entity(name="Example", type="Character", description=draft)
    db_service.insert_entity(subject)
    db_service.set_ai_generation_preferences({"rag_enabled": True, "rag_limit": 2})
    path = str(tmp_path / "world.kraken")
    with closing(sqlite3.connect(path)) as connection:
        db_service.require_connection().backup(connection)
    monkeypatch.setattr(
        discovery, "discovery_directory", lambda: tmp_path / "discovery"
    )
    monkeypatch.setattr(
        generation_experiments,
        "get_provider_settings_from_qsettings",
        lambda *_: {
            "generation_model": "local-test",
            "generate_url": "http://127.0.0.1:1234/v1/chat/completions",
            "embed_url": "http://127.0.0.1:1234/v1/embeddings",
        },
    )
    monkeypatch.setattr(
        generation_experiments,
        "get_llm_settings_from_qsettings",
        lambda: {"provider": "offline", "st_model": "local-test"},
    )
    rag = Mock(source_references=(), last_error=None)
    rag.get_context.return_value = "reference"
    monkeypatch.setattr(generation_experiments, "RAGService", lambda *_, **__: rag)
    provider = Mock()
    provider.metadata.return_value = {"supports_streaming": False}
    provider.generate.return_value = {"text": "Candidate", "finish_reason": "stop"}
    monkeypatch.setattr(
        "src.services.providers.lmstudio_provider.LMStudioProvider",
        lambda **_: provider,
    )
    thread = QThread()
    worker = DatabaseWorker(path)
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    context = {
        "world_id": "test",
        "world_name": "Test",
        "database": path,
    }
    coordinator = McpCoordinator(lambda: context, lambda: worker.db_service, thread)
    thread.start()

    def call(tool, args):
        result = {}
        caller = threading.Thread(
            target=lambda: result.update(
                asyncio.run(coordinator._session.call(tool, args))
            )
        )
        caller.start()
        qtbot.waitUntil(lambda: bool(result), timeout=8000)
        caller.join()
        return result

    try:
        with qtbot.waitSignal(worker.initialized, timeout=5000):
            QMetaObject.invokeMethod(
                worker, "initialize_db", Qt.ConnectionType.QueuedConnection
            )
        coordinator.set_scopes(["generation"])
        coordinator.enable()
        qtbot.waitUntil(
            lambda: coordinator.snapshot()["state"] == "Active", timeout=8000
        )
        result = call(
            "prepare_generation_experiment",
            {
                "kind": "entity",
                "target_id": subject.id,
                "task": "Expand {description}, focusing on political conflicts.",
                "include_world_context": False,
                "idempotency_key": "prepare",
            },
        )
        assert result["status"] == "OK", result
        identifier = result["data"]["experiment_id"]
        qtbot.waitUntil(
            lambda: coordinator._experiments.entries[identifier]["state"]
            != "preparing",
            timeout=8000,
        )
        entry = coordinator._experiments.entries[identifier]
        assert entry["state"] == "ready", entry.get("error")
        baseline = dict(entry["baseline"])
        subject_block = entry["blocks"]["subject"]
        task_block = f"Expand {draft}, focusing on political conflicts."
        assert entry["blocks"]["task"] == task_block
        assert baseline["user"] == (
            f"[Entity]\n{subject_block}\n\n{retrieved}\n\n[Task]\n{task_block}"
        )
        assert entry["baseline_hash"] == fingerprint(baseline)
        rag.get_context.assert_called_once_with(
            "Expand the subject, focusing on political conflicts.\n"
            "Subject: entity Example",
            top_k=2,
            exclude_object=("entity", subject.id),
        )
        coordinator.invalidate()
        cases = (
            ({}, baseline["user"]),
            ({"max_tokens": 777}, baseline["user"]),
            (
                {"instruction": "Keep it grounded."},
                baseline["user"] + "\n\nKeep it grounded.",
            ),
            (
                {
                    "exclude": ["retrieved"],
                    "instruction": "Keep it grounded.",
                    "max_tokens": 777,
                },
                f"[Entity]\n{subject_block}\n\n\n\n[Task]\n{task_block}\n\nKeep it grounded.",
            ),
            (
                {
                    "exclude": ["retrieved"],
                    "order": ["task", "subject"],
                    "headings": {"task": "Task", "subject": "Record"},
                    "separator": "\n---\n",
                    "instruction": "Keep it grounded.",
                },
                f"Task\n{task_block}\n---\nRecord\n{subject_block}\n\nKeep it grounded.",
            ),
        )
        for index, (variant, user_message) in enumerate(cases):
            result = call(
                "start_generation_trial",
                {
                    "experiment_id": identifier,
                    "idempotency_key": f"trial-{index}",
                    "variant": variant,
                },
            )
            assert result["status"] == "OK", result
            trial = result["data"]["trial_id"]
            qtbot.waitUntil(
                lambda: entry["trials"][trial]["state"] != "running", timeout=5000
            )
            assert entry["trials"][trial]["state"] == "completed", entry["trials"][
                trial
            ]
            result = call(
                "get_generation_trial", {"experiment_id": identifier, "trial_id": trial}
            )
            evidence = json.loads(result["data"]["content"])
            expected = {"system": baseline["system"], "user": user_message}
            assert evidence["prompt"] == expected
            assert evidence["prompt_hash"] == fingerprint(expected)
            assert evidence["raw_text"] == "Candidate"
            assert provider.generate.call_args.kwargs["prompt"] == expected
            assert provider.generate.call_args.kwargs["max_tokens"] == variant.get(
                "max_tokens", entry["parameters"]["max_tokens"]
            )
        assert rag.get_context.call_count == 1
        assert "generation_remaining" not in coordinator.snapshot()
    finally:
        coordinator.stop()
        qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Off", timeout=5000)
        coordinator._experiments._pool.shutdown(wait=True)
        coordinator._poll.stop()
        with qtbot.waitSignal(worker.cleanup_finished, timeout=5000):
            QMetaObject.invokeMethod(
                worker, "cleanup", Qt.ConnectionType.QueuedConnection
            )
        thread.quit()
        assert thread.wait(5000)
