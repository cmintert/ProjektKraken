"""Regression coverage for session decisions and discovery."""

import asyncio

import pytest

from src.core.mcp_access import McpFailure
from src.services.mcp_authority import Authority, principal
from src.services.mcp_session import McpSession


def test_extensions_and_denials_preserve_staging_until_revocation():
    auth = Authority()
    auth.request("client", "sid", "direct", ["modify", "create"])
    # Explicitly opt out first so this case exercises a later extension.
    auth.configure("sid", 0, "direct", ["modify", "create"])
    auth.request("client", "sid", "direct", ["create"])
    assert not auth.rows()["sid"]["pending"]
    auth.request("client", "sid", "direct", ["media"])
    assert auth.rows()["sid"]["pending"] == ("direct", ("create", "media", "modify"))
    auth.decide("sid", "allow", 1)
    row = auth.rows()["sid"]
    owner = ("client", "sid", row["epoch"])
    job = auth.media.request(owner, "request_image_selection", {})
    auth.request("client", "sid", "reviewed", ["media"])
    assert auth.rows()["sid"]["pending"] == ("reviewed", ("media",))
    auth.decide("sid", "deny", row["decision"])
    assert not auth.rows()["sid"]["pending"]
    assert (
        auth.media.request(owner, "get_image_import_status", job)["state"]
        == "selecting"
    )
    auth.check("sid", owner[2], "commit", {"create", "modify", "media"})
    auth.decide("sid", "revoke", auth.rows()["sid"]["decision"])
    assert not auth.media.jobs
    with pytest.raises(McpFailure):
        auth.check("sid", owner[2], "commit", {"media"})


@pytest.mark.parametrize("mode", ["read", "reviewed", "direct"])
def test_discovery_agrees_even_with_generation_enabled(mode):
    session = McpSession(
        {},
        lambda r: session.complete(
            dict(request_id=r["request_id"], result={"status": "OK", "data": {}})
        ),
        ("generation",),
    )
    if mode != "read":
        session.authority.request("c", "s", mode, ["modify"])
        session.authority.decide("s", "allow", 0)
    token = principal.set(("c", "s"))
    try:
        for tool in ("get_active_world", "get_world_overview", "get_capabilities"):
            data = asyncio.run(session.call(tool, {}))["data"]
            assert data["read_only"] is (mode == "read")
            assert data["saved_world_writes"] is (mode == "direct")
            assert data["authoring"]["can_propose"] is (mode != "read")
            assert data["authoring"]["can_commit"] is (mode == "direct")
    finally:
        principal.reset(token)


def test_retain_media_only_for_same_mode_and_session():
    auth = Authority()
    auth.request("c", "s", "reviewed", ["media"])
    auth.decide("s", "allow", 0)
    job = auth.media.request(("c", "s", 1), "request_image_selection", {})
    auth.request("c", "s", "reviewed", ["create"])
    auth.decide("s", "allow", 1)
    assert (
        auth.media.request(("c", "s", 2), "get_image_import_status", job)["state"]
        == "selecting"
    )
    with pytest.raises(McpFailure):
        auth.check("s", 1, "propose", {"create"})
    auth.configure("s", 2, "direct", ["media"])
    assert not auth.media.jobs
    auth.configure("s", 2, "reviewed", ["modify"])
    assert auth.rows()["s"]["mode"] == "direct"


def test_recovery_requires_same_proof_token_and_deadline(monkeypatch):
    from src.core.mcp_access import failure
    from src.integrations.mcp import connector

    monkeypatch.setattr(connector, "_interrupted", None)
    monkeypatch.setattr(connector, "_instance", "initial")
    monkeypatch.setattr(
        connector, "profile_header", lambda: {"X-Kraken-Author": "proof"}
    )
    connector._interruption(failure("INVALID_INPUT"), "world", "proof")
    connector._interruption(failure("TIMEOUT"), "world", "proof")
    connector._resume("world")
    assert connector._instance == "initial"
    connector._resume("next")
    assert connector._instance != "initial"
    original = connector._instance
    connector._interruption(failure("TRANSIENT_FAILURE"), "next", "other")
    connector._resume("next")
    assert connector._instance != original
    original = connector._instance
    monkeypatch.setattr(connector, "_RECOVERY_SECONDS", 0)
    connector._interruption(failure("TIMEOUT"), "next", "proof")
    connector._resume("next")
    assert connector._instance != original


def test_errors_keep_original_index_and_omit_private_values(db_service):
    from src.commands.mcp_planning import prepare

    data = dict(
        world_id="w",
        version=1,
        title="Example",
        idempotency_key="k",
        operations=[
            dict(operation="create_relation", temp_id="link"),
            dict(
                operation="create_event",
                name="private",
                temp_id="e",
                lore_date="secret",
            ),
        ],
    )
    with pytest.raises(McpFailure) as error:
        prepare(db_service, "w", data)
    result = error.value.as_result()
    assert result["field"] == "operations[1].lore_date"
    assert "secret" not in repr(result)
    assert not db_service.get_all_events()


@pytest.mark.parametrize("theme", ["dark_mode", "light_mode"])
def test_world_preferences_and_session_decisions(
    qtbot, isolated_theme_manager, theme, monkeypatch, tmp_path
):
    from PySide6.QtCore import QSettings, Qt

    from src.app.coordinators import mcp_preferences
    from src.gui.widgets.mcp_access_widget import McpAccessWidget
    from src.gui.widgets.settings_center import SettingsCenter

    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(mcp_preferences, "QSettings", lambda *args: settings)
    isolated_theme_manager.set_theme(theme)
    center = SettingsCenter()
    qtbot.addWidget(center)
    form = McpAccessWidget(center)
    center.add_page("kraken", "Integrations", form)
    center.navigate("integrations.mcp")
    prefs = mcp_preferences.SharingPreferences(form)
    state = dict(
        state="Off",
        world_id="first",
        world_name="First",
        available=True,
        message="",
        activity=[],
    )
    prefs.render(state)
    center.resize(520, 800)
    center.show()
    center.activateWindow()
    form.scope_details.setChecked(True)
    form.remember.click()
    form.scope_boxes["maps"].click()
    form.scope_boxes["generation"].click()
    form.enable_button.click()
    auth = Authority()
    auth.request("a", "s", "reviewed", ["create", "modify"])
    active = dict(state, state="Active", activation="g", scopes=["maps", "generation"])
    prefs.render(dict(active, authors=auth.rows()))
    panel = form.panels["s"]
    qtbot.waitUntil(lambda: panel.apply.isVisibleTo(center))
    assert panel.apply.width() <= center.width()
    assert panel.checks["media"].isChecked()
    assert "import images" in panel.outcome.text()
    center.activateWindow()
    qtbot.waitUntil(center.isActiveWindow)
    assert panel.inbox_details.isVisibleTo(center)
    panel.inbox_details.setFocus()
    qtbot.waitUntil(panel.inbox_details.hasFocus)
    qtbot.keyClick(panel.inbox_details, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: panel.choose_folder.isVisibleTo(center))
    assert not panel.forget.isVisibleTo(center)
    info = dict(folder=str(tmp_path), state="ready")
    prefs.render(dict(active, authors=auth.rows(), inboxes={"s": info}))
    assert panel.inbox_details.hasFocus()
    assert panel.retry.isVisibleTo(center)
    assert panel.choose_folder.width() <= center.width()
    with qtbot.waitSignal(form.inbox_requested) as reset:
        qtbot.keyClick(panel.retry, Qt.Key.Key_Space)
    assert reset.args[0] == dict(panel.identity, retry=True)
    panel.checks["media"].click()
    assert not panel.choose_folder.isVisibleTo(center)
    assert "import images" not in panel.outcome.text()
    panel.mode.setCurrentIndex(panel.mode.findData("direct"))
    assert not panel.checks["media"].isChecked()
    panel.advanced.setChecked(True)
    panel.checks["modify"].click()
    auth.request("b", "other", "reviewed", ["modify"])
    prefs.render(dict(active, authors=auth.rows()))
    assert form.panels["s"] is panel
    assert "immediately" in panel.outcome.text()
    assert auth.rows()["s"]["mode"] == "read"
    qtbot.waitUntil(lambda: form.panels["other"].apply.isVisibleTo(center))
    center.activateWindow()
    panel.apply.setFocus()
    qtbot.waitUntil(panel.apply.hasFocus)
    with qtbot.waitSignal(form.decision) as signal:
        qtbot.keyClick(panel.apply, Qt.Key.Key_Space)
    decision = signal.args[0]
    assert decision["groups"] == ["create"]
    assert decision["mode"] == "direct"
    assert auth.rows()["other"]["mode"] == "read"
    prefs.render(dict(state, world_id="other"))
    assert not form.remember.isChecked()
    assert not form.scope_boxes["maps"].isChecked()
    prefs.render(state)
    assert form.scope_boxes["maps"].isChecked()
    assert not form.scope_boxes["generation"].isChecked()
    assert form.preference == {"mode": "direct", "groups": ["create"]}
    assert not form.panels and form.enable_button.isEnabled()
    prefs.render(dict(active, authors=auth.rows()))
    assert not form.panels["s"].checks["media"].isChecked()
    form.remember.click()
    assert not settings.contains(prefs.key)


@pytest.mark.parametrize("mode", ["reviewed", "direct"])
@pytest.mark.parametrize("requested", [["create"], ["modify"], ["create", "modify"]])
def test_one_authoring_confirmation_covers_generated_images(mode, requested):
    auth = Authority()
    auth.request("c", "s", mode, requested)
    assert not auth.rows()["s"]["groups"]
    with pytest.raises(McpFailure):
        auth.check("s", 0, "propose", {"media"})
    auth.decide("s", "allow", 0)
    access = auth.rows()["s"]
    assert set(access["groups"]) == {*requested, "media"}
    assert "attach_image" in access["operations"]
    auth.request("c", "s", mode, ["media"])
    assert not auth.rows()["s"]["pending"]
    auth.check("s", access["epoch"], "propose", {"media"})
    if mode == "reviewed":
        with pytest.raises(McpFailure):
            auth.check("s", access["epoch"], "commit", {"media"})
    auth.decide("s", "revoke", access["decision"])
    assert not auth.rows()["s"]["groups"]


def test_text_only_choice_survives_other_extensions():
    auth = Authority()
    auth.request("c", "s", "direct", ["create"])
    auth.configure("s", 0, "direct", ["create"])
    auth.request("c", "s", "direct", ["modify"])
    auth.decide("s", "allow", 1)
    assert auth.rows()["s"]["groups"] == ["create", "modify"]
    with pytest.raises(McpFailure):
        auth.check("s", 2, "commit", {"media"})
