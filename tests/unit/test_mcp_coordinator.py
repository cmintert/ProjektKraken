"""Queued database ownership, UI session intent and context preservation."""

import asyncio
import threading
from functools import partial
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QMetaObject, Qt, QThread
from PySide6.QtTest import QSignalSpy

from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.core.mcp_access import AccessPolicy, McpFailure
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.settings_center import SettingsCenter
from src.services.worker import DatabaseWorker

pytestmark = [pytest.mark.ci_fast, pytest.mark.real_qt_invoke]


def page_state(policy=None, **changes):
    """Describe one Integrations page state as the access controller sends it."""
    state = dict(
        state="Off",
        world_name="Northwatch",
        message="",
        available=True,
        activity=[],
        policy=(policy or AccessPolicy()).to_dict(),
    )
    return dict(state, **changes)


def test_queued_reads_and_stop_do_not_touch_main_thread_database(
    qtbot, tmp_path, monkeypatch
):
    from src.integrations.mcp import discovery

    monkeypatch.setattr(
        discovery, "discovery_directory", lambda: tmp_path / "discovery"
    )
    path = str(tmp_path / "world.kraken")
    thread = QThread()
    worker = DatabaseWorker(path)
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    context = {"world_id": "a", "world_name": "Saved world", "database": path}
    view = {"world_now": 2.0, "playhead": 0.0}

    def capture_view():
        assert QThread.currentThread() == coordinator.thread()
        return dict(view)

    coordinator = McpCoordinator(
        lambda: dict(context),
        lambda: worker.db_service,
        thread,
        view_context=capture_view,
    )
    try:
        with qtbot.waitSignal(worker.initialized, timeout=5000):
            QMetaObject.invokeMethod(
                worker, "initialize_db", Qt.ConnectionType.QueuedConnection
            )
        assert coordinator.snapshot()["state"] == "Off"
        coordinator.enable()
        qtbot.waitUntil(
            lambda: coordinator.snapshot()["state"] == "Active", timeout=8000
        )
        session = coordinator._session
        output = {}
        additional = {}

        def client():
            output.update(asyncio.run(session.call("get_active_world", {})))
            additional["time"] = asyncio.run(session.call("get_time_context", {}))
            additional["overview"] = asyncio.run(session.call("get_world_overview", {}))
            additional["batch"] = asyncio.run(
                session.call(
                    "get_objects",
                    {
                        "objects": [{"kind": "entity", "id": "missing"}],
                        "detail": "compact",
                    },
                )
            )
            additional["browse"] = asyncio.run(session.call("browse_world", {}))

        caller = threading.Thread(target=client)
        caller.start()
        qtbot.waitUntil(lambda: "browse" in additional, timeout=5000)
        caller.join()
        assert output["data"]["name"] == "Saved world"
        assert additional["overview"]["data"]["counts"]["entity"]["total"] == 0
        assert (
            additional["batch"]["data"]["content"]["results"][0]["status"]
            == "NOT_FOUND"
        )
        assert additional["browse"]["data"]["done"]
        first_time = additional["time"]
        assert first_time["data"]["playhead"]["lore_day"] == 0.0
        assert first_time["data"]["displayed_world_now"]["lore_day"] == 2.0
        assert first_time["data"]["system_time"]["utc"].endswith("+00:00")
        view["playhead"] = -5.0
        before = coordinator._lore_epoch
        coordinator.view_changed()
        caller = threading.Thread(
            target=lambda: additional.update(
                time_after=asyncio.run(session.call("get_time_context", {}))
            )
        )
        caller.start()
        qtbot.waitUntil(lambda: "time_after" in additional, timeout=5000)
        caller.join()
        assert additional["time_after"]["data"]["playhead"]["lore_day"] == -5.0
        assert additional["time_after"]["data"]["view_version"] == 1
        assert additional["time_after"]["revision"] == first_time["revision"]
        assert coordinator._lore_epoch == before
        context["world_id"] = "b"
        qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Off", timeout=5000)
        assert not session.active
    finally:
        coordinator.stop()
        qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Off", timeout=5000)
        coordinator._poll.stop()
        with qtbot.waitSignal(worker.cleanup_finished, timeout=5000):
            QMetaObject.invokeMethod(
                worker, "cleanup", Qt.ConnectionType.QueuedConnection
            )
        thread.quit()
        assert thread.wait(5000)
    assert coordinator.snapshot()["available"] is False
    coordinator.enable()
    assert coordinator.snapshot()["state"] == "Off"
    assert coordinator._server is None


def test_page_is_independent_of_settings_drafts(qtbot, init_theme_manager):
    center = SettingsCenter()
    qtbot.addWidget(center)
    before = center.collect()
    form = McpAccessWidget(center)
    center.add_page("kraken", "Integrations", form)
    form.render_state(page_state())
    center.navigate("integrations.mcp")
    assert center.selected_target()[:2] == ("kraken", "Integrations")
    with qtbot.waitSignal(form.policy_changed) as signal:
        form.enabled.click()
    assert signal.args[0]["enabled"]
    assert center.collect() == before
    center.search.setText("MCP")
    assert center.navigation.count() == 1


def test_choices_apply_to_live_assistants(semantic_coordinator, qtbot):
    coordinator, preparations, _ = semantic_coordinator
    coordinator.set_access(["maps"], "direct", ["create"])
    coordinator.enable()
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Active")
    session = coordinator._session
    epoch = session.authority.admit("client", "sid")
    withdrawn = []
    session.complete = withdrawn.append
    coordinator._requests["read"] = ("read_map", 0.0, 0)
    coordinator._requests["write"] = ("submit_changeset", 0.0, 0)
    coordinator.set_access(["maps", "semantic"], "direct", ["create", "media"])
    assert coordinator._session is session and session.active
    assert preparations.count() == 1 and not withdrawn
    session.authority.check("sid", epoch, "commit", {"create", "media"})
    coordinator.set_access([], "read")
    assert session.active and session.scopes == ()
    assert coordinator.snapshot()["semantic_state"] == "unprepared"
    # A saved change still reports its outcome. Reads end without content.
    assert [r["request_id"] for r in withdrawn] == ["read"]
    assert withdrawn[0]["result"]["reason_code"] == "SCOPE_DISABLED"
    assert list(coordinator._requests) == ["write"]
    with pytest.raises(McpFailure):
        session.authority.check("sid", epoch, "commit", {"create"})


def test_waiting_request_uses_narrowed_scopes(semantic_coordinator, qtbot):
    coordinator, _, _ = semantic_coordinator
    coordinator.set_access(["maps"])
    coordinator.enable()
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Active")
    session = coordinator._session
    session.expired = lambda _identifier: False
    coordinator.requested.disconnect(coordinator._task.run)
    sent = QSignalSpy(coordinator.requested)
    request = dict(
        session.world,
        generation=session.generation,
        request_id="late",
        tool="read_map",
        arguments={},
        scopes=["maps"],
    )
    coordinator.set_access([])
    coordinator._dispatch(request)
    assert sent.at(0)[0]["scopes"] == []


@pytest.fixture
def semantic_coordinator(qtbot, monkeypatch):
    """Observe coordinator intent without loading a model or using user discovery."""
    from src.integrations.mcp import discovery, server

    class Server:
        def __init__(self, session, discovery, ready):
            self.ready = ready

        def start(self):
            pass

        def stop(self):
            pass

        def is_alive(self):
            return False

    monkeypatch.setattr(server, "LocalMcpServer", Server)
    monkeypatch.setattr(discovery, "SessionDiscovery", lambda: None)
    thread = QThread()
    thread.start()
    context = {"world_id": "world", "world_name": "World", "database": "saved.kraken"}
    coordinator = McpCoordinator(
        lambda: dict(context),
        lambda: None,
        thread,
        local_model=lambda: "installed-model",
    )
    coordinator._prepare.disconnect(coordinator._task.preparation.prepare)
    preparations = QSignalSpy(coordinator._prepare)
    yield coordinator, preparations, context
    coordinator.stop()
    coordinator._poll.stop()
    QMetaObject.invokeMethod(
        coordinator._task, "reset", Qt.ConnectionType.BlockingQueuedConnection
    )
    thread.quit()
    assert thread.wait(5000)


@pytest.mark.parametrize("scopes", [[], ["semantic"]])
def test_semantic_opt_in_prepares_once_after_secure_start(
    semantic_coordinator, qtbot, scopes
):
    coordinator, preparations, _ = semantic_coordinator
    coordinator.set_access(scopes)
    coordinator.enable()
    assert coordinator.snapshot()["state"] == "Starting"
    assert preparations.count() == 0
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Active")
    assert preparations.count() == bool(scopes)
    if scopes:
        preparation = preparations.at(0)[0]
        assert preparation["model"] == "installed-model"
        assert not coordinator._expired(preparation["request_id"])
        assert coordinator.snapshot()["semantic_state"] == "preparing"
    coordinator._on_started({"generation": coordinator._session.generation, "port": 1})
    assert preparations.count() == bool(scopes)


def test_failed_start_does_not_prepare_semantics(semantic_coordinator, qtbot):
    coordinator, preparations, _ = semantic_coordinator
    coordinator.set_access(["semantic"])
    coordinator.enable()
    coordinator._server.ready({"error": "Secure startup rejected"})
    qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Off")
    assert preparations.count() == 0


def test_saved_edits_refresh_automatically_and_ignore_old_preparation(
    semantic_coordinator, qtbot
):
    coordinator, preparations, _ = semantic_coordinator
    coordinator.set_access(["semantic"])
    coordinator.enable()
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: preparations.count() == 1)
    original = preparations.at(0)[0]
    coordinator._semantic_changed({**original, "state": "ready"})
    coordinator.view_changed()
    assert coordinator.snapshot()["semantic_state"] == "ready"
    assert preparations.count() == 1
    for _ in range(3):
        coordinator.invalidate()
    assert coordinator._expired(original["request_id"])
    coordinator._semantic_changed({**original, "state": "ready"})
    assert coordinator.snapshot()["semantic_state"] == "stale"
    qtbot.waitUntil(lambda: preparations.count() == 2, timeout=2000)
    latest = preparations.at(1)[0]
    assert latest["request_id"] != original["request_id"]
    coordinator._semantic_changed({**original, "state": "unavailable"})
    assert coordinator.snapshot()["semantic_state"] == "preparing"
    coordinator._semantic_changed({**latest, "state": "ready"})
    assert coordinator.snapshot()["semantic_state"] == "ready"


@pytest.mark.parametrize("reason", ["stop", "world_switch"])
def test_stop_cancels_pending_automatic_refresh(semantic_coordinator, qtbot, reason):
    coordinator, preparations, context = semantic_coordinator
    coordinator.set_access(["semantic"])
    coordinator.enable()
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: preparations.count() == 1)
    original = preparations.at(0)[0]
    coordinator._semantic_changed({**original, "state": "ready"})
    coordinator.invalidate()
    assert coordinator._semantic_refresh.isActive()
    if reason == "stop":
        coordinator.stop()
    else:
        context["world_id"] = "replacement"
        coordinator._check()
    coordinator._semantic_changed({**original, "state": "ready"})
    coordinator.prepare_semantic()
    assert not coordinator._semantic_refresh.isActive()
    assert coordinator.snapshot()["state"] == "Off"
    assert preparations.count() == 1 and coordinator._expired(original["request_id"])


def test_model_failure_waits_for_local_retry(semantic_coordinator, qtbot):
    coordinator, preparations, _ = semantic_coordinator
    coordinator.set_access(["semantic"])
    coordinator.enable()
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: preparations.count() == 1)
    coordinator._semantic_changed({**preparations.at(0)[0], "state": "unavailable"})
    coordinator.invalidate()
    assert not coordinator._semantic_refresh.isActive()
    coordinator.prepare_semantic()
    assert preparations.count() == 2


@pytest.mark.parametrize(
    "cause,expected",
    [
        ("stop", "SHARING_DISABLED"),
        ("no_world", "NO_WORLD_SELECTED"),
        ("loading_world", "WORLD_NOT_READY"),
        ("changed_world", "WORLD_CHANGED"),
    ],
)
def test_session_end_reason_comes_from_trusted_local_state(
    semantic_coordinator, qtbot, cause, expected
):
    coordinator, _, context = semantic_coordinator
    coordinator.enable()
    coordinator._server.ready({"port": 1})
    qtbot.waitUntil(lambda: coordinator.snapshot()["state"] == "Active")
    session = coordinator._session
    if cause == "stop":
        coordinator.stop_sharing()
    else:
        if cause == "no_world":
            context["database"] = ""
            context["world_id"] = ""
        elif cause == "loading_world":
            context["database"] = ""
        else:
            context["world_id"] = "replacement"
        coordinator._check()
    result = asyncio.run(session.call("get_active_world", {}))
    assert result["reason_code"] == expected
    assert result["data"] is None


@pytest.mark.parametrize("semantic_state", ["preparing", "ready", "unavailable"])
def test_semantic_recovery_is_only_shown_when_needed(
    qtbot, init_theme_manager, semantic_state
):
    form = McpAccessWidget()
    qtbot.addWidget(form)
    policy = AccessPolicy(enabled=True, scopes=("semantic",))
    form.render_state(page_state(policy, state="Active", semantic_state=semantic_state))
    assert form.prepare_button.isHidden() is (semantic_state != "unavailable")
    assert semantic_state in form.semantic.text() and not form.semantic.isHidden()
    assert "automatically" in form.scope_boxes["semantic"].toolTip()


def _delivering(scopes, tool):
    """Enough of a coordinator to deliver one worker answer."""
    coordinator = MagicMock()
    coordinator._scopes = scopes
    coordinator._lore_epoch = 1
    coordinator._activity = []
    coordinator._experiment_verifications = {}
    coordinator._experiment_preparations = {}
    coordinator._requests = {"r": (tool, 0.0, 1)}
    coordinator._context.return_value = coordinator._session.world
    coordinator._session.expired.return_value = False
    coordinator._record_ids.return_value = []
    coordinator._withhold_maps = partial(McpCoordinator._withhold_maps, coordinator)
    return coordinator


def test_delivery_withholds_maps_after_access_narrows():
    coordinator = _delivering((), "submit_changeset")
    data = {"border_notices": ["Coast"], "map_changes": [{"name": "Hidden Realm"}]}
    response = {"request_id": "r", "result": {"status": "OK", "data": data}}

    McpCoordinator._completed(coordinator, response)

    sent = coordinator._session.complete.call_args.args[0]
    assert "Coast" not in str(sent) and "Hidden Realm" not in str(sent)


@pytest.mark.parametrize("scopes,maps", [(("maps",), True), ((), False)])
def test_experiment_preparation_receives_maps_access(scopes, maps):
    coordinator = _delivering(scopes, "prepare_generation_experiment")
    coordinator._experiment_preparations = {"r": ("e1", {})}
    coordinator._experiment_result.return_value = {"status": "OK", "data": {}}
    response = {"request_id": "r", "result": {"revision": "1"}}

    McpCoordinator._completed(coordinator, response)

    assert coordinator._experiments.prepare.call_args.kwargs["maps"] is maps
