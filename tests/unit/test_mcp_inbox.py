"""Shared image transfer stays inside user-approved local workspaces."""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QSettings

from src.app.coordinators.mcp_inbox_setup import InboxSetup
from src.core.mcp_access import McpFailure
from src.services.mcp_inbox import MAX_BYTES, ApprovedParent, InboxFile
from src.services.mcp_media import CLIENT_JOBS, MediaQueue

OWNER = ("codex", "session", 1)


def test_inbox_read_limit_before_open(tmp_path):
    item = InboxFile(tmp_path / "missing", (1, 2), (1, 3), MAX_BYTES + 1)
    with pytest.raises(McpFailure) as error:
        item.read()
    assert error.value.reason_code == "IMAGE_LIMIT"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file open flags")
def test_fifo_substitution_does_not_block(tmp_path, monkeypatch):
    item = InboxFile.create(tmp_path, ApprovedParent.select(str(tmp_path)).identity, 1)
    item.path.write_bytes(b"x")
    original = os.open

    def substitute(path, flags):
        assert flags & os.O_NONBLOCK and flags & os.O_NOFOLLOW
        path.rename(tmp_path / "original")
        os.mkfifo(path)
        return original(path, flags)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", substitute)
        with pytest.raises(McpFailure):
            item.read()


def test_discard_original_and_retire(tmp_path):
    folder = tmp_path / "session"
    folder.mkdir()
    item = InboxFile.create(folder, ApprovedParent.select(str(folder)).identity, 1)
    item.discard(retire=True)
    assert not item.path.exists()
    if os.name == "nt":
        assert not folder.exists()


def test_discard_rechecks_after_path_lookup(tmp_path, monkeypatch):
    from src.services import mcp_inbox

    item = InboxFile.create(tmp_path, ApprovedParent.select(str(tmp_path)).identity, 1)
    original = mcp_inbox._identity

    def swap(path, *, directory=True):
        identity = original(path, directory=directory)
        if path == item.path:
            path.rename(tmp_path / "old")
            path.write_bytes(b"replacement")
        return identity

    monkeypatch.setattr(mcp_inbox, "_identity", swap)
    item.discard()
    assert item.path.read_bytes() == b"replacement"


def exchange(queue, tool, size=0, **args):
    item, file = queue.inbox.exchange(*OWNER[:2], tool, args, size)
    return queue.admit_transfer(OWNER, tool, item, file, 0)


def verify(queue, path):
    proof = exchange(queue, "prepare_image_transfer", workspace=str(path))
    Path(proof["destination"]).write_bytes(proof["challenge"].encode("ascii"))
    token = proof["transfer_id"]
    assert (
        exchange(queue, "verify_image_transfer", transfer_id=token)["state"] == "ready"
    )
    return token


@pytest.fixture
def media(tmp_path):
    queue = MediaQueue()
    queue.set_parent("codex", ApprovedParent.select(str(tmp_path)))
    yield queue
    queue.purge()


def test_explicit_parent_and_scoped_workspace(media, tmp_path):
    inbox = media.inbox
    with pytest.raises(McpFailure) as missing:
        inbox.prepare("other", "session", str(tmp_path))
    assert missing.value.reason_code == "INBOX_NOT_CONFIGURED"
    for path in [
        tmp_path.parent,
        tmp_path / "..",
        tmp_path / "missing",
        Path("relative"),
    ]:
        with pytest.raises(McpFailure):
            exchange(media, "prepare_image_transfer", workspace=str(path))
    assert not (tmp_path / "missing").exists()


def test_proof_expiry_wrong_content_and_replay(media, tmp_path):
    data = exchange(media, "prepare_image_transfer", workspace=str(tmp_path))
    target = Path(data["destination"])
    for content in [b"", b"x" * len(data["challenge"])]:
        target.write_bytes(content)
        with pytest.raises(McpFailure) as error:
            exchange(media, "verify_image_transfer", transfer_id=data["transfer_id"])
        assert error.value.reason_code in {"INBOX_INCOMPLETE", "INBOX_PROOF_FAILED"}
    media.inbox.sessions["session"].expires = 0
    target.write_bytes(data["challenge"].encode("ascii"))
    with pytest.raises(McpFailure):
        exchange(media, "verify_image_transfer", transfer_id=data["transfer_id"])
    token = verify(media, tmp_path)
    with pytest.raises(McpFailure):
        exchange(media, "verify_image_transfer", transfer_id=token)


def test_second_workspace_same_parent_new_proof_and_session(media, tmp_path):
    token = verify(media, tmp_path)
    media.set_parent("other", media.inbox.parents["codex"])
    for owner in [("other", "session"), ("codex", "another")]:
        assert media.inbox.status(*owner) == "unverified"
        with pytest.raises(McpFailure):
            media.inbox.lookup(*owner, token, ready=True)
    child = tmp_path / "new-chat"
    child.mkdir()
    second = verify(media, child)
    assert token != second
    with pytest.raises(McpFailure):
        media.inbox.lookup(*OWNER[:2], token, ready=True)
    media.purge("session")
    assert media.inbox.status(*OWNER[:2]) == "unverified"
    media.set_parent("codex", None)
    assert media.inbox.status(*OWNER[:2]) == "unconfigured"


@pytest.mark.parametrize("attack", ["replace", "hardlink", "short", "oversize"])
def test_only_exact_original_file_accepted(media, tmp_path, attack):
    token = verify(media, tmp_path)
    job = exchange(media, "prepare_image_import", size=4, transfer_id=token)
    file = media.jobs[job["import_id"]].inbox_file
    file.path.write_bytes(b"test")
    assert file.read() == b"test"
    other = tmp_path / "foreign"
    if attack == "replace":
        file.path.rename(other)
        file.path.write_bytes(b"fake")
    elif attack == "hardlink":
        other.hardlink_to(file.path)
    else:
        file.path.write_bytes(b"a" if attack == "short" else b"abcde")
    with pytest.raises(McpFailure):
        file.read()
    file.discard()
    if attack in ("replace", "hardlink"):
        assert other.read_bytes() == b"test"
        assert file.path.exists()


def test_changed_parent_rejected_even_with_same_name(tmp_path):
    path = tmp_path / "workspace"
    path.mkdir()
    parent = ApprovedParent.select(str(path))
    path.rename(tmp_path / "old")
    path.mkdir()
    with pytest.raises(McpFailure) as failure:
        parent.workspace(str(path))
    assert failure.value.reason_code == "INBOX_PARENT_CHANGED"


def test_shared_and_private_jobs_use_same_capacity(media, tmp_path):
    token = verify(media, tmp_path)
    for _ in range(CLIENT_JOBS):
        exchange(media, "prepare_image_import", size=4, transfer_id=token)
    with pytest.raises(McpFailure) as failure:
        media.request(OWNER, "prepare_image_import", {})
    assert failure.value.code == "BUSY"
    media.set_parent("codex", None)
    assert not media.jobs


def test_new_world_loads_only_profile_parent(qtbot, tmp_path, media):
    from src.services.mcp_authority import Authority

    session = SimpleNamespace(generation="test", authority=Authority())
    auth = session.authority
    auth.sessions["session"] = SimpleNamespace(client="codex")
    parent = QObject()
    setup = InboxSetup(lambda: session, parent)
    setup.settings = QSettings(str(tmp_path / "test.ini"), QSettings.Format.IniFormat)
    choice = dict(activation="test", sid="session", folder=str(tmp_path))
    with qtbot.waitSignal(setup.changed):
        setup.choose(choice)
    verify(auth.media, tmp_path)
    fresh = SimpleNamespace(authority=Authority())
    setup.load(fresh, "codex")
    setup.load(fresh, "other")
    assert not fresh.authority.sessions
    assert fresh.authority.media.inbox.status(*OWNER[:2]) == "unverified"
    assert fresh.authority.media.inbox.parents == media.inbox.parents
    setup.choose(dict(choice, folder=""))
    assert not auth.media.inbox.parents
    assert not auth.media.inbox.sessions


def test_missing_transfer_folder_invalidates_ready_state(media, tmp_path, qtbot):
    token = verify(media, tmp_path)
    challenge = media.inbox.sessions["session"].challenge.path
    if os.name == "nt":
        # Windows blocks parent renames while async deletion holds the file.
        qtbot.waitUntil(lambda: not challenge.exists())
    folder = challenge.parent
    folder.rename(tmp_path / "moved")
    with pytest.raises(McpFailure):
        exchange(media, "prepare_image_import", size=4, transfer_id=token)
    assert media.inbox.status(*OWNER[:2]) == "unverified"


@pytest.mark.skipif(os.name != "nt", reason="Windows workspace ACL inheritance")
def test_windows_inbox_inherits_workspace_permissions(media, tmp_path, monkeypatch):
    original = Path.mkdir
    modes = []

    def observe(path, mode=0o777, *args, **kwargs):
        if ".kraken-inbox" in path.parts:
            modes.append(mode)
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", observe)
    verify(media, tmp_path)
    # Python 3.13 special-cases 0700, excluding the restricted Codex token.
    assert modes == [0o777, 0o777]


def test_redirected_inbox_root_is_rejected(media, tmp_path):
    root = tmp_path / ".kraken-inbox"
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(outside), str(root))
    else:
        root.symlink_to(outside, target_is_directory=True)
    with pytest.raises(McpFailure):
        exchange(media, "prepare_image_transfer", workspace=str(tmp_path))
    assert not list(outside.iterdir())
