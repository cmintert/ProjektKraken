"""Prepare explicit, narrowly scoped desktop connector configuration changes."""

import json
import os
import re
import secrets
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROFILE = "KRAKEN_MCP_PROFILE"
CLIENTS = ("Codex", "Claude Desktop")
SERVER = "projektkraken"


def config_path(client: str) -> Path:
    """Locate the per-user configuration, independent of the current world."""
    if client not in CLIENTS:
        raise ValueError
    if client == "Codex":
        return Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    base = Path(os.getenv("APPDATA") or Path.home() / "AppData/Roaming")
    if sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    elif sys.platform != "win32":
        base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "Claude/claude_desktop_config.json"


def _launch() -> dict[str, Any]:
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return {"command": str(executable.with_name("KrakenMCP.exe")), "args": []}
    if executable.name.lower() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    launcher = Path(__file__).resolve().parents[2] / "mcp_launcher.py"
    return {"command": str(executable), "args": [str(launcher)]}


def _validate(entry: dict[str, Any]) -> tuple[str, str]:
    launch = _launch()
    command = entry.get("command")
    args = entry.get("args", [])
    if not isinstance(command, str) or Path(command) != Path(launch["command"]):
        raise ValueError
    base = launch["args"]
    if not isinstance(args, list) or args[: len(base)] != base or "url" in entry:
        raise ValueError
    match args[len(base) :]:
        case []:
            argument = ""
        case ["--profile", str(value)] if value:
            argument = value
        case _:
            raise ValueError
    env = entry.get("env", {})
    if not isinstance(env, dict):
        raise ValueError
    name = env.get(PROFILE, "")
    for item in (name, argument):
        if not isinstance(item, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{0,48}", item):
            raise ValueError
    return name, argument


def _snippet(client: str, profile: str) -> str:
    entry = _launch()
    if profile:
        entry["args"].extend(["--profile", profile])
    if client == "Claude Desktop":
        return json.dumps({"mcpServers": {SERVER: entry}}, indent=2)
    lines = ["[mcp_servers.projektkraken]"]
    lines.extend(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in entry.items())
    return "\n".join(lines) + "\n"


def _insert(text: str, args: list[str], conflict: str) -> str:
    """Replace only the launch array and verify the full parsed result downstream."""
    header = re.search(r"(?m)^\[mcp_servers\.projektkraken\][^\n]*", text)
    if not header:
        raise ValueError
    offset = header.end()
    section = text[offset:].split("\n[", 1)[0]
    start = re.search(r"(?m)^[ \t]*args[ \t]*=[ \t]*(?=\[)", section)
    encoded = json.dumps(args, ensure_ascii=False)
    if not start:
        return text[:offset] + "\nargs = " + encoded + text[offset:]
    array = section[start.end() :]
    # Match quoted strings as units so paths can contain # and ].
    tokens = re.finditer(r"""#[^\n]*|"(?:\\.|[^"\\])*"|'[^']*'|\]""", array)
    last = None
    for token in tokens:
        if token.group() == "]":
            break
        if not token.group().startswith("#"):
            last = token
    index = offset + start.end()
    if not last:
        return text[: index + 1] + encoded[1:-1] + text[index + 1 :]
    if conflict:
        return (
            text[: index + last.start()]
            + json.dumps(args[-1])
            + text[index + last.end() :]
        )
    return (
        text[: index + last.end()]
        + ', "--profile", '
        + json.dumps(args[-1])
        + text[index + last.end() :]
    )


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


@dataclass(frozen=True, repr=False)
class ClientSetup:
    """Keep the original file private and reject stale confirmations."""

    path: Path
    original: bytes | None
    replacement: bytes
    snippet: str
    profile: str
    installed: bool
    disabled: bool
    upgrade: bool = False
    conflict: str = ""

    def save(self) -> None:
        """Replace only the reviewed version, using a sibling temporary file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as handle:
            temp = Path(handle.name)
            try:
                handle.write(self.replacement)
                handle.close()
                if self.path.is_symlink() or _read(self.path) != self.original:
                    raise ValueError
                os.replace(temp, self.path)
            finally:
                handle.close()
                temp.unlink(missing_ok=True)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def prepare(client: str, editing: bool) -> ClientSetup:
    """Preview a new connector or opt an existing local connector into requests."""
    path = config_path(client)
    if not path.is_absolute():
        raise ValueError
    raw = _read(path)
    data = raw or b""
    text = data.decode("utf-8-sig").replace("\r\n", "\n")
    codex = client == "Codex"
    config = (
        tomllib.loads(text)
        if codex
        else json.loads(text if raw is not None else "{}", object_pairs_hook=_unique)
    )
    if not isinstance(config, dict):
        raise ValueError
    servers = config.setdefault("mcp_servers" if codex else "mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError
    installed = SERVER in servers
    entry = servers.setdefault(SERVER, _launch())
    if not isinstance(entry, dict):
        raise ValueError
    legacy, argument = _validate(entry)
    existing = legacy or argument
    conflict = argument if legacy and argument and legacy != argument else ""
    upgrade = bool(legacy and not argument)
    profile = existing or (
        client.split()[0].lower() + "-" + secrets.token_hex(8) if editing else ""
    )
    snippet = _snippet(client, profile)
    if installed and (not editing or profile == argument):
        return ClientSetup(
            path,
            raw,
            data,
            snippet,
            profile,
            True,
            entry.get("enabled") is False,
            upgrade,
            conflict,
        )
    if profile:
        entry["args"] = [*_launch()["args"], "--profile", profile]
    if codex:
        candidate = (
            _insert(text, entry["args"], conflict)
            if installed
            else text + ("\n" if text else "") + snippet
        )
    if not codex:
        candidate = (
            json.dumps(config, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        )
    elif tomllib.loads(candidate) != config:
        raise ValueError
    if b"\r\n" in data:
        candidate = candidate.replace("\n", "\r\n")
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    return ClientSetup(
        path,
        raw,
        candidate.encode(encoding),
        snippet,
        profile,
        installed,
        entry.get("enabled") is False,
        upgrade,
        conflict,
    )
