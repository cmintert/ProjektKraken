"""Test connector setup without touching real user configuration or credentials."""

import json
import sys
import tomllib

import keyring
import pytest
from PySide6.QtCore import Qt

from src.app.coordinators.mcp_client_setup import ClientSetupController
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.settings_center import SettingsCenter
from src.integrations.mcp import connector
from src.services import mcp_client_profiles as profiles
from src.services.mcp_authority import Authority, authenticate


@pytest.fixture
def local(tmp_path, monkeypatch):
    path = tmp_path / "config"
    monkeypatch.setattr(profiles, "config_path", lambda client: path)
    return path


@pytest.mark.parametrize(
    "env",
    [
        "",
        'env = { OTHER = "private" }',
        '[mcp_servers.projektkraken.env]\nOTHER = "private"',
    ],
)
def test_codex_upgrade_preserves_settings(local, env):
    snippet = profiles.prepare("Codex", False).snippet
    original = (
        "# local\n"
        + snippet
        + "enabled = true\n"
        + env
        + '\n[mcp_servers.other]\ncommand = "private"\n'
    )
    local.write_bytes(original.replace("\n", "\r\n").encode("utf-8-sig"))
    preview = profiles.prepare("Codex", True)
    assert "private" not in preview.snippet
    preview.save()
    assert local.read_bytes().startswith(b"\xef\xbb\xbf# local\r\n")
    result = tomllib.loads(local.read_text(encoding="utf-8-sig"))
    entry = result["mcp_servers"]["projektkraken"]
    assert entry["args"][-2:] == ["--profile", preview.profile]
    del entry["args"][-2:]
    assert result == tomllib.loads(original)
    assert profiles.prepare("Codex", True).replacement == local.read_bytes()


def test_claude_keeps_other_servers_and_rejects_stale_preview(local):
    local.write_text('{"mcpServers":{"other":{"command":"secret"}}}')
    setup = profiles.prepare("Claude Desktop", True)
    setup.save()
    servers = json.loads(local.read_bytes())["mcpServers"]
    assert servers["other"] == {"command": "secret"}
    assert "secret" not in setup.snippet
    assert servers["projektkraken"]["args"][-2:] == ["--profile", setup.profile]
    local.write_text("{}")
    with pytest.raises(ValueError):
        setup.save()
    assert local.read_text() == "{}"


@pytest.mark.parametrize(
    ("client", "bad"),
    [
        ("Codex", "["),
        ("Codex", '[mcp_servers.projektkraken]\ncommand = "unknown"'),
        ("Claude Desktop", '{"a":1,"a":2}'),
    ],
)
def test_refuse_unverified_configuration(local, client, bad):
    local.write_text(bad)
    with pytest.raises(ValueError):
        profiles.prepare(client, True)
    assert local.read_text() == bad


def test_settings_to_relay_requires_explicit_save_and_separate_grant(
    local, qtbot, init_theme_manager, monkeypatch
):
    form = McpAccessWidget()
    qtbot.addWidget(form)
    view = form.clients
    ClientSetupController(view)
    form.resize(360, 900)
    form.show()
    assert view.edit.isVisible() and view.edit.isEnabled()
    assert view.width() <= 360
    monkeypatch.setattr(view, "confirm", lambda message: False)
    view.edit.click()
    assert not local.exists()
    monkeypatch.setattr(view, "confirm", lambda message: str(local) in message)
    view.read.click()
    assert profiles.PROFILE not in local.read_text()
    view.edit.setFocus()
    qtbot.keyClick(view.edit, Qt.Key.Key_Space)
    assert not view.edit.isEnabled()
    entry = tomllib.loads(local.read_text())["mcp_servers"]["projektkraken"]
    name = entry["args"][-1]
    assert name in view.status.text()
    monkeypatch.delenv(profiles.PROFILE, raising=False)
    monkeypatch.setattr(connector, "_arguments", entry["args"][-2:])
    monkeypatch.setattr(connector, "_identity", "")
    vault = {}
    monkeypatch.setattr(keyring, "get_password", lambda s, n: vault.get((s, n)))
    monkeypatch.setattr(
        keyring, "set_password", lambda s, n, v: vault.update({(s, n): v})
    )
    header = connector.profile_header()["X-Kraken-Author"]
    assert vault[("ProjektKraken.MCP", name)] not in local.read_text()
    assert Authority().describe(*authenticate(header.encode()))["mode"] == "read"
    view.client.setCurrentIndex(1)
    assert not view.edit.isEnabled()


def test_packaged_setup_in_settings_center(
    qtbot, init_theme_manager, tmp_path, monkeypatch
):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Kraken.exe"))
    monkeypatch.setattr(profiles, "config_path", lambda client: tmp_path / client)
    center = SettingsCenter()
    qtbot.addWidget(center)
    form = McpAccessWidget(center)
    view = form.clients
    ClientSetupController(view)
    center.add_page("kraken", "Integrations", form)
    center.navigate("integrations.mcp")
    center.show()
    qtbot.waitUntil(view.edit.isVisible)
    before = center.collect()
    view.client.setCurrentText("Claude Desktop")
    monkeypatch.setattr(view, "confirm", lambda message: "Claude Desktop" in message)
    view.edit.click()
    config = json.loads((tmp_path / "Claude Desktop").read_bytes())
    entry = config["mcpServers"]["projektkraken"]
    assert entry["command"] == str(tmp_path / "KrakenMCP.exe")
    assert entry["args"][-1] in view.status.text()
    assert center.collect() == before
    assert not (tmp_path / "Codex").exists()


@pytest.mark.parametrize("conflict", [True, False])
def test_upgrade_preserves_legacy_name_and_comments(local, conflict):
    base = profiles.prepare("Codex", conflict).snippet
    original = base.replace("args = [", "args = [\n # keep\n").replace("]\n", "]\n", 1)
    local.write_text(
        original + 'env = { KRAKEN_MCP_PROFILE = "existing", OTHER = "value" }\n'
    )
    state = profiles.prepare("Codex", False)
    assert bool(state.conflict) == conflict
    assert state.upgrade != conflict
    assert state.original == state.replacement
    preview = profiles.prepare("Codex", True)
    preview.save()
    assert "# keep" in local.read_text()
    entry = tomllib.loads(local.read_text())["mcp_servers"]["projektkraken"]
    assert entry["args"][-2:] == ["--profile", "existing"]
    assert entry["env"]["OTHER"] == "value"
    assert not profiles.prepare("Codex", False).upgrade
    assert "OTHER" not in preview.snippet


def test_connection_check_does_not_launch_or_infer_client(
    local, qtbot, isolated_theme_manager
):
    form = McpAccessWidget()
    qtbot.addWidget(form)
    view = form.clients
    state = dict(state="Off", connections=[])
    controller = ClientSetupController(view, lambda: state)
    form.resize(360, 900)
    form.show()
    assert "Sharing is off" in view.live.text()
    state["state"] = "Active"
    view.check.setFocus()
    qtbot.keyClick(view.check, Qt.Key.Key_Space)
    assert "No connector" in view.live.text()
    row = dict(
        identity="anonymous",
        age=1,
        stale=False,
        relay_version=1,
        authoring_protocol=True,
    )
    state["connections"].append(row)
    controller.render(state)
    assert "Unidentified" in view.live.text() and "Codex" not in view.live.text()
    view.details.click()
    assert view.history.isVisible()
    row.update(
        identity="identified",
        client="abcdef",
        session="654321",
        mode="reviewed",
        groups=["create"],
        pending=True,
    )
    for theme in isolated_theme_manager.themes:
        isolated_theme_manager.set_theme(theme, persist=False)
        controller.render(state)
        assert "654321" in view.live.text() and "pending" in view.live.text()
        assert "Reviewed authoring" in view.history.text()
        assert view.width() <= 360
        assert view.check.isEnabled()
    state["connections"].clear()
    controller.render(state)
    assert "654321" not in view.history.text()
    assert not local.exists()
