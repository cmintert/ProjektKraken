"""Measure managed uploads from real Codex sessions against a disposable world.

Each case is one `codex exec` session in its own folder. Kraken issues every
upload token. The host approves only the throwaway profiles created here and
deletes their credentials afterwards. Close Kraken first, because one user can
publish only one sharing session. Codex keeps the sessions in its own history.

    python -m docs.ux.evidence.krt296.codex_uploads --output <new folder>
        [--executable <packaged KrakenMCP.exe>] [--case small ...]
"""

import argparse
import hashlib
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import keyring
from PIL import Image
from PySide6.QtCore import QMetaObject, Qt, QThread, QTimer
from PySide6.QtWidgets import QApplication

from src.app.coordinators.mcp_coordinator import McpCoordinator
from src.commands.registry import get_command_types
from src.integrations.mcp.upload_route import UploadRoute
from src.services.worker import DatabaseWorker

SERVICE = "ProjektKraken.MCP"
ROOT = Path(__file__).resolve().parents[4]
CUT_AFTER = 3_000_000
SESSION_SECONDS = 240
# name: (pixels per side, purpose, connection is cut once)
CASES = {
    "small": (120, "gallery_image", False),
    "large": (3340, "gallery_image", False),
    "resumed": (1650, "gallery_image", True),
    "map": (1600, "map_background", False),
}


def picture(edge: int) -> bytes:
    """Store random pixels uncompressed so size follows the dimensions."""
    result = io.BytesIO()
    image = Image.frombytes("RGB", (edge, edge), os.urandom(edge * edge * 3))
    image.save(result, "PNG", compress_level=0)
    return result.getvalue()


def cut_connection(sizes: set[int], log: list[dict[str, int]]) -> None:
    """Lose the client once per chosen file, after part of it has arrived."""
    original = UploadRoute._append

    async def append(headers: Any, receive: Any, upload: Any) -> None:
        seen = 0
        entry = dict(file_bytes=upload.size, from_offset=upload.received)
        log.append(entry)

        async def lossy() -> Any:
            nonlocal seen
            if upload.size in sizes and seen >= CUT_AFTER:
                sizes.discard(upload.size)
                entry["connection_lost_after"] = seen
                return {"type": "http.disconnect"}
            message = await receive()
            seen += len(message.get("body", b""))
            return message

        await original(headers, lossy, upload)

    UploadRoute._append = staticmethod(append)


def token_cost(thread: str) -> dict[str, Any]:
    """Compare Codex's own context counts before and after the transfer."""
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    (log,) = (home / "sessions").rglob(f"*{thread}.jsonl")
    calls: list[dict[str, int]] = []
    start = None
    for line in log.read_text(encoding="utf-8").splitlines():
        payload = json.loads(line).get("payload") or {}
        if payload.get("type") == "token_count" and payload.get("info"):
            usage = payload["info"]["last_token_usage"]
            if not calls or usage != calls[-1]:
                calls.append(usage)
        elif start is None and str(payload.get("type")).endswith("_call"):
            # Codex logs a call before the token count of the turn that made it.
            if "filehash" in line.lower() or "certutil" in line.lower():
                start = len(calls)
    first, last = calls[0], calls[-1]
    end = last["input_tokens"] + last["output_tokens"]
    result = dict(
        model_calls=len(calls),
        session_growth=end - first["input_tokens"],
        reasoning=sum(c.get("reasoning_output_tokens", 0) for c in calls),
        output=sum(c["output_tokens"] for c in calls),
    )
    if start is not None:
        # Everything from computing the digest to the final answer.
        result["transfer"] = end - calls[start]["input_tokens"]
    return result


class Run:
    """One Codex session with its own profile and folder."""

    def __init__(self, name: str, root: Path, executable: Path | None) -> None:
        """Write the picture and register the profile."""
        self.name = name
        edge, self.purpose, _ = CASES[name]
        self.data = picture(edge)
        self.folder = root / name
        self.folder.mkdir()
        (self.folder / "artwork.png").write_bytes(self.data)
        self.profile = "probe-" + uuid.uuid4().hex
        secret = secrets.token_hex(32)
        self.identity = hashlib.sha256(secret.encode()).hexdigest()
        keyring.set_password(SERVICE, self.profile, secret)
        self.command = [str(executable)] if executable else [sys.executable]
        if not executable:
            self.command.append(str(ROOT / "mcp_launcher.py"))
        self.command += ["--profile", self.profile]
        self.result: dict[str, Any] = {}
        self.thread = threading.Thread(target=self._run)

    def _run(self) -> None:
        server = "mcp_servers.projektkraken."
        prompt = (
            "Use the projektkraken MCP server. Request reviewed access with the "
            "media group. It is approved automatically. Upload artwork.png from "
            f"the current folder to Kraken with purpose {self.purpose}. "
            "Reply with only the staged image ID."
        )
        started = time.monotonic()
        done = subprocess.run(
            [
                shutil.which("codex.cmd") or shutil.which("codex") or "codex",
                "exec",
                "--json",
                "--skip-git-repo-check",
                "-s",
                "workspace-write",
                "-C",
                str(self.folder),
                "-c",
                server + "command=" + json.dumps(self.command[0]),
                "-c",
                server + "args=" + json.dumps(self.command[1:]),
                "-c",
                server + "env.KRAKEN_MCP_PROFILE=" + json.dumps(self.profile),
                "-c",
                server + "default_tools_approval_mode='approve'",
                "-",
            ],
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=SESSION_SECONDS,
            check=False,
        )
        seconds = round(time.monotonic() - started, 1)
        (self.folder / "events.jsonl").write_text(done.stdout, encoding="utf-8")
        (self.folder / "stderr.txt").write_text(done.stderr, encoding="utf-8")
        events = [json.loads(x) for x in done.stdout.splitlines() if x[:1] == "{"]
        thread = next(e["thread_id"] for e in events if "thread_id" in e)
        items = [e["item"] for e in events if e["type"] == "item.completed"]
        self.result.update(
            bytes=len(self.data),
            seconds=seconds,
            exit_code=done.returncode,
            shell_commands=sum(i["type"] == "command_execution" for i in items),
            tools=[i["tool"] for i in items if i["type"] == "mcp_tool_call"],
            answer=[i["text"] for i in items if i["type"] == "agent_message"][-1:],
            tokens=token_cost(thread),
        )

    def check(self, media: Any) -> None:
        """Compare what Kraken holds with the source, not with Codex's reply."""
        with media.lock:
            jobs = [j for j in media.jobs.values() if j.owner[0] == self.identity]
            staged = {k: v for job in jobs for k, v in job.images.items()}
        answer = " ".join(self.result.get("answer", []))
        self.result["staged"] = [v.metadata() for v in staged.values()]
        self.result["passed"] = len(staged) == 1 and all(
            key in answer
            and (self.purpose == "gallery_image" or image.image == self.data)
            for key, image in staged.items()
        )


def main() -> None:
    """Host the disposable world until every Codex session has finished."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--case", action="append", choices=list(CASES))
    options = parser.parse_args()
    root = options.output.resolve()
    root.mkdir(parents=True)
    app = QApplication([])
    database = str(root / "fictional.kraken")
    context = dict(world_id="uploads", world_name="Uploads", database=database)
    thread = QThread()
    worker = DatabaseWorker(database, get_command_types())
    worker.moveToThread(thread)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    host = McpCoordinator(lambda: context, lambda: worker.db_service, thread)
    executable = options.executable.resolve() if options.executable else None
    runs = [Run(name, root, executable) for name in options.case or CASES]
    transfers: list[dict[str, int]] = []
    cut_connection({len(r.data) for r in runs if CASES[r.name][2]}, transfers)
    known = {run.identity for run in runs}
    report: dict[str, Any] = dict(connector="packaged" if executable else "source")

    def poll() -> None:
        session = host._session
        if session:
            for sid, row in session.authority.rows().items():
                if row["pending"] and session.authority.sessions[sid].client in known:
                    host.decide(sid, "allow", row["decision"])
        if host.snapshot()["state"] == "Active" and not report.get("started"):
            report["started"] = True
            for run in runs:
                run.thread.start()
        if report.get("started") and not any(r.thread.is_alive() for r in runs):
            timer.stop()
            for run in runs:
                run.check(session.authority.media)
                report[run.name] = run.result
            app.quit()

    timer = QTimer()
    timer.setInterval(50)
    timer.timeout.connect(poll)
    timer.start()
    queued = Qt.ConnectionType.QueuedConnection
    worker.initialized.connect(lambda _ok: host.enable(), queued)
    QMetaObject.invokeMethod(worker, "initialize_db", queued)
    # Never wait forever if sharing cannot start.
    QTimer.singleShot((SESSION_SECONDS + 30) * 1000, app.quit)
    try:
        app.exec()
    finally:
        for run in runs:
            keyring.delete_password(SERVICE, run.profile)
        host.stop()
        host._poll.stop()
        blocking = Qt.ConnectionType.BlockingQueuedConnection
        QMetaObject.invokeMethod(worker, "cleanup", blocking)
        thread.quit()
        thread.wait(5000)
    from src.services.mcp_media import import_root

    report["transfers"] = transfers
    report["files_left"] = len(list((import_root() / "mcp-uploads").glob("upload-*")))
    text = json.dumps(report, indent=2)
    (root / "report.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    passed = all(report.get(r.name, {}).get("passed") for r in runs)
    raise SystemExit(0 if passed and not report["files_left"] else 1)


if __name__ == "__main__":
    main()
