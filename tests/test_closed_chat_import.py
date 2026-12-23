"""Closed-chat import keeps the original, skips repeats, and retains conflicts."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState, NotFound
from threaddesk.services.closed_chat_import import (
    SOURCE_SYSTEM,
    import_closed_chat,
)
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore

ORIGINAL = "Geschlossener Verlauf.\nZeile zwei bleibt unverändert.\n"
OTHER = "Gleicher Gesprächsname, anderer Wortlaut.\n"


@pytest.fixture(params=[JsonStore, SQLiteStore], ids=["json", "sqlite"])
def svc(request: pytest.FixtureRequest, tmp_path: Path) -> ThreadService:
    return ThreadService(store=request.param(tmp_path / "desk"))


def _file(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))
    return path


def _archive(svc: ThreadService, digest: str) -> Path:
    return Path(svc.store.root) / "artifacts" / "closed-chat" / digest


def _imports(svc: ThreadService, thread_id: str) -> list:
    return [
        entry
        for entry in svc.whiteboard(thread_id)
        if entry.metadata.get("kind") == "closed-chat-original"
    ]


def test_repeat_import_keeps_one_copy_and_one_reference(
    svc: ThreadService, tmp_path: Path
) -> None:
    thread = svc.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    first = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=source
    )
    archived = _archive(svc, first.content_sha256)
    archived_mtime = archived.stat().st_mtime_ns
    copy = _file(tmp_path / "copy.txt", ORIGINAL)

    second = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=copy
    )

    entries = _imports(svc, thread.id)
    assert first.status == "imported"
    assert first.duplicate is False
    assert second.status == "duplicate"
    assert second.duplicate is True
    assert second.whiteboard_id == first.whiteboard_id
    assert [entry.id for entry in entries] == [first.whiteboard_id]
    assert archived.read_bytes() == ORIGINAL.encode("utf-8")
    assert hashlib.sha256(archived.read_bytes()).hexdigest() == first.content_sha256
    assert archived.stat().st_mtime_ns == archived_mtime
    assert (archived.stat().st_mode & 0o777) == 0o600
    assert len(svc.store.list_source_records(SOURCE_SYSTEM)) == 1
    record = svc.store.get_source_record(SOURCE_SYSTEM, "chat-1")
    assert record.source_hash == first.content_sha256
    assert record.target_id == first.whiteboard_id
    assert record.bundle_id == thread.id
    assert record.mapping_rule == "closed-chat-original-v1"


def test_source_bytes_stay_unchanged(svc: ThreadService, tmp_path: Path) -> None:
    thread = svc.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    before = source.stat()

    import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=source
    )
    other = _file(tmp_path / "other.txt", OTHER)
    import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=other
    )

    after = source.stat()
    assert source.read_bytes() == ORIGINAL.encode("utf-8")
    assert after.st_mtime_ns == before.st_mtime_ns
    assert after.st_size == before.st_size
    neighbor = tmp_path / "sealed.txt"
    neighbor.write_bytes("nicht lesen\n".encode("utf-8"))
    neighbor.chmod(0)
    try:
        import_closed_chat(
            svc, thread_id=thread.id, conversation_id="chat-1", source=source
        )
    finally:
        neighbor.chmod(0o600)
    assert neighbor.read_bytes() == "nicht lesen\n".encode("utf-8")


def test_restart_after_archive_and_after_whiteboard(
    svc: ThreadService, tmp_path: Path
) -> None:
    thread = svc.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)

    def stop_after_archive() -> None:
        raise RuntimeError("stop-after-archive")

    with pytest.raises(RuntimeError, match="stop-after-archive"):
        import_closed_chat(
            svc,
            thread_id=thread.id,
            conversation_id="chat-1",
            source=source,
            _after_archive=stop_after_archive,
        )
    digest = hashlib.sha256(ORIGINAL.encode("utf-8")).hexdigest()
    assert _archive(svc, digest).read_bytes() == ORIGINAL.encode("utf-8")
    assert _imports(svc, thread.id) == []

    resumed = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=source
    )
    assert resumed.status == "imported"
    assert len(_imports(svc, thread.id)) == 1

    def stop_after_whiteboard() -> None:
        raise RuntimeError("stop-after-whiteboard")

    with pytest.raises(RuntimeError, match="stop-after-whiteboard"):
        import_closed_chat(
            svc,
            thread_id=thread.id,
            conversation_id="chat-2",
            source=source,
            _after_whiteboard=stop_after_whiteboard,
        )
    assert len(_imports(svc, thread.id)) == 2
    with pytest.raises(NotFound):
        svc.store.get_source_record(SOURCE_SYSTEM, "chat-2")

    again = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-2", source=source
    )
    assert again.status == "duplicate"
    assert len(_imports(svc, thread.id)) == 2
    assert svc.store.get_source_record(SOURCE_SYSTEM, "chat-2").source_hash == digest
    assert _archive(svc, digest).read_bytes() == ORIGINAL.encode("utf-8")


def test_different_content_is_kept_as_conflict(
    svc: ThreadService, tmp_path: Path
) -> None:
    thread = svc.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    first = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=source
    )
    stored = svc.whiteboard(thread.id)[0].to_dict()
    first_record = svc.store.get_source_record(SOURCE_SYSTEM, "chat-1").to_dict()
    other = _file(tmp_path / "other.txt", OTHER)

    second = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=other
    )
    repeat = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=other
    )

    entries = _imports(svc, thread.id)
    assert second.status == "conflict"
    assert second.duplicate is False
    assert second.content_sha256 != first.content_sha256
    assert repeat.status == "duplicate"
    assert repeat.whiteboard_id == second.whiteboard_id
    assert [entry.metadata["content_sha256"] for entry in entries] == [
        first.content_sha256,
        second.content_sha256,
    ]
    assert svc.whiteboard(thread.id)[0].to_dict() == stored
    assert svc.store.get_source_record(SOURCE_SYSTEM, "chat-1").to_dict() == first_record
    conflict = svc.store.get_source_record(
        SOURCE_SYSTEM, f"chat-1:{second.content_sha256}"
    )
    assert conflict.source_hash == second.content_sha256
    assert conflict.target_id == second.whiteboard_id
    assert _archive(svc, first.content_sha256).read_bytes() == ORIGINAL.encode()
    assert _archive(svc, second.content_sha256).read_bytes() == OTHER.encode()
    assert entries[1].metadata["prior_sha256"] == first.content_sha256
    assert entries[1].metadata["status"] == "conflict"


def test_reference_does_not_contain_chat_text(
    svc: ThreadService, tmp_path: Path
) -> None:
    thread = svc.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    imported = import_closed_chat(
        svc, thread_id=thread.id, conversation_id="chat-1", source=source
    )

    entry = svc.whiteboard(thread.id)[0]
    visible = json.dumps(entry.to_dict(), ensure_ascii=False)
    assert "Zeile zwei bleibt unverändert" not in visible
    assert "Zeile zwei bleibt unverändert" not in json.dumps(imported.to_dict())
    assert entry.metadata["archive_path"] == imported.archive_path
    assert entry.metadata["origin"] == "local-file"
    assert "unveränderte Originalkopie" in entry.content


def test_missing_thread_is_not_created(svc: ThreadService, tmp_path: Path) -> None:
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    before = source.stat().st_mtime_ns

    with pytest.raises(NotFound):
        import_closed_chat(
            svc, thread_id="missing-thread", conversation_id="chat-1", source=source
        )

    assert svc.list() == []
    assert source.stat().st_mtime_ns == before
    assert not (Path(svc.store.root) / "artifacts" / "closed-chat").exists()


def test_corrupt_archive_is_not_replaced_or_referenced(
    svc: ThreadService, tmp_path: Path
) -> None:
    thread = svc.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    digest = hashlib.sha256(ORIGINAL.encode("utf-8")).hexdigest()
    target = _archive(svc, digest)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"beschaedigt")

    with pytest.raises(InvalidState, match="closed_chat_archive_mismatch"):
        import_closed_chat(
            svc, thread_id=thread.id, conversation_id="chat-1", source=source
        )

    assert target.read_bytes() == b"beschaedigt"
    assert _imports(svc, thread.id) == []
    assert svc.store.list_source_records(SOURCE_SYSTEM) == []


def test_same_conversation_is_not_rebound(
    svc: ThreadService, tmp_path: Path
) -> None:
    first = svc.create("Eins")
    second = svc.create("Zwei")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    import_closed_chat(
        svc, thread_id=first.id, conversation_id="chat-1", source=source
    )
    other = _file(tmp_path / "other.txt", OTHER)

    with pytest.raises(InvalidState, match="closed_chat_thread"):
        import_closed_chat(
            svc, thread_id=second.id, conversation_id="chat-1", source=other
        )

    assert _imports(svc, second.id) == []
    assert _archive(svc, hashlib.sha256(OTHER.encode()).hexdigest()).exists() is False
    assert len(_imports(svc, first.id)) == 1


def test_cli_imports_one_explicit_file_and_creates_no_thread(tmp_path: Path) -> None:
    home = tmp_path / "desk"
    service = ThreadService(store=JsonStore(home))
    thread = service.create("Bestehend")
    source = _file(tmp_path / "chat.txt", ORIGINAL)
    script = Path(__file__).resolve().parents[1] / "scripts" / "import_closed_chat.py"
    env = os.environ.copy()
    env["THREADDESK_HOME"] = str(home)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    env.pop("THREADDESK_STORAGE", None)

    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--thread",
            thread.id,
            "--conversation-id",
            "chat-1",
            "--file",
            str(source),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    missing = subprocess.run(
        [
            sys.executable,
            str(script),
            "--thread",
            "missing-thread",
            "--conversation-id",
            "chat-9",
            "--file",
            str(source),
            "--root",
            str(home),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["status"] == "imported"
    assert payload["thread_id"] == thread.id
    assert "Zeile zwei bleibt unverändert" not in completed.stdout
    assert source.read_bytes() == ORIGINAL.encode("utf-8")
    assert missing.returncode == 1
    assert "Thread nicht gefunden" in missing.stderr
    assert "Zeile zwei bleibt unverändert" not in missing.stderr
    assert service.get(thread.id).title == "Bestehend"
    reloaded = ThreadService(store=JsonStore(home))
    assert [item.id for item in reloaded.list()] == [thread.id]
