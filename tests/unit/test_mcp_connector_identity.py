"""Profile selection must be explicit, unambiguous and credential-free."""

import keyring
import pytest

from src.integrations.mcp import connector


@pytest.mark.parametrize(
    ("args", "env", "state"),
    [
        ([], "", "anonymous"),
        ([], "a", "identified"),
        (["--profile", "a"], "", "identified"),
        (["--profile", "a"], "a", "identified"),
        (["--profile", "a"], "b", "conflict"),
        (["--profile", "bad name"], "", "invalid"),
        (["--profile"], "", "invalid"),
        (["--profile", "a", "--profile", "b"], "", "invalid"),
    ],
)
def test_selection(monkeypatch, args, env, state):
    monkeypatch.setattr(connector, "_arguments", args)
    monkeypatch.setenv("KRAKEN_MCP_PROFILE", env)
    monkeypatch.setattr(connector, "_identity", "")
    monkeypatch.setattr(keyring, "get_password", lambda service, name: "a" * 64)
    headers = connector.profile_header()
    assert headers["X-Kraken-Identity"] == state
    assert ("X-Kraken-Author" in headers) == (state == "identified")


def test_locked_keyring(monkeypatch):
    monkeypatch.setenv("KRAKEN_MCP_PROFILE", "fixture")
    monkeypatch.setattr(connector, "_identity", "")

    def locked(*args):
        raise RuntimeError("private")

    monkeypatch.setattr(keyring, "get_password", locked)
    headers = connector.profile_header()
    assert headers["X-Kraken-Identity"] == "keyring_unavailable"
    assert "private" not in repr(headers)
    assert "X-Kraken-Author" not in headers
