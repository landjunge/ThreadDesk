"""Import one explicit local chat text file onto one existing thread.

The source file is only read. Its bytes are stored once, under their SHA-256
name. The whiteboard receives a reference through ThreadService, never the chat
text. The same bytes are not imported twice. Different bytes for the same
conversation id stay beside the first copy.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import InvalidState, NotFound
from threaddesk.core.models import Thread, WhiteboardEntry
from threaddesk.core.provenance import SourceRecord

SOURCE_SYSTEM = "closed-chat"
MAPPING_RULE = "closed-chat-original-v1"
KIND = "closed-chat-original"
ARCHIVE_DIR = Path("artifacts") / "closed-chat"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,199}$")


@dataclass(frozen=True)
class ClosedChatImport:
    status: str
    thread_id: str
    conversation_id: str
    content_sha256: str
    byte_size: int
    archive_path: str
    source_path: str
    whiteboard_id: str
    duplicate: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def import_closed_chat(
    service: ThreadService,
    *,
    thread_id: str,
    conversation_id: str,
    source: str | Path,
    actor: str = "system",
    actor_type: str = "system",
    task_id: str | None = None,
    _after_archive: Callable[[], None] | None = None,
    _after_whiteboard: Callable[[], None] | None = None,
) -> ClosedChatImport:
    """Copy one named chat file and reference it on the given thread.

    ``_after_archive`` and ``_after_whiteboard`` are resume seams for tests.
    They run only after the corresponding write has finished.
    """

    conversation_id = _conversation_id(conversation_id)
    thread = _existing_thread(service, thread_id)
    _bound_to_this_thread(service, conversation_id, thread.id)
    source_path = _source_file(source)
    data = _read_text(source_path)
    digest = hashlib.sha256(data).hexdigest()
    relative = _archive(Path(service.store.workspace_path), digest, data)
    if _after_archive is not None:
        _after_archive()

    existing = _entries(service, thread.id, conversation_id)
    same = [entry for entry in existing if _hash_of(entry) == digest]
    if same:
        _ensure_record(
            service,
            source_id=_provenance_id(conversation_id, digest, _hash_of(existing[0])),
            target_id=same[0].id,
            digest=digest,
            thread_id=thread.id,
            imported_at=same[0].created_at,
        )
        return _result(
            "duplicate",
            thread.id,
            conversation_id,
            digest,
            len(data),
            relative,
            source_path,
            same[0].id,
            True,
        )

    status = "conflict" if existing else "imported"
    prior = _hash_of(existing[0]) if existing else None
    if existing:
        if prior is None:
            raise InvalidState("closed_chat_provenance_conflict")
        _ensure_record(
            service,
            source_id=conversation_id,
            target_id=existing[0].id,
            digest=prior,
            thread_id=thread.id,
            imported_at=existing[0].created_at,
        )
    posted = service.append_whiteboard(
        thread.id,
        actor=actor,
        actor_type=actor_type,
        entry_type="note",
        content=_reference(
            conversation_id=conversation_id,
            digest=digest,
            size=len(data),
            status=status,
            archive_path=relative,
            prior=prior,
        ),
        task_id=task_id,
        external_key=f"closed-chat:{conversation_id}:{digest}",
        metadata=_metadata(
            conversation_id=conversation_id,
            digest=digest,
            size=len(data),
            archive_path=relative,
            source_path=source_path,
            status=status,
            prior=prior,
        ),
    )
    if _after_whiteboard is not None:
        _after_whiteboard()
    entry = posted["entry"]
    _ensure_record(
        service,
        source_id=_provenance_id(conversation_id, digest, prior),
        target_id=str(entry["id"]),
        digest=digest,
        thread_id=thread.id,
        imported_at=str(entry["created_at"]),
    )
    if posted["duplicate"]:
        status = "duplicate"
    return _result(
        status,
        thread.id,
        conversation_id,
        digest,
        len(data),
        relative,
        source_path,
        str(entry["id"]),
        bool(posted["duplicate"]),
    )


def _conversation_id(value: str) -> str:
    if not isinstance(value, str) or _ID.fullmatch(value) is None:
        raise InvalidState("closed_chat_conversation_id")
    return value


def _existing_thread(service: ThreadService, thread_id: str) -> Thread:
    if not isinstance(thread_id, str):
        raise NotFound("Thread nicht gefunden.")
    key = thread_id.strip()
    if (
        not key
        or key in {".", ".."}
        or "/" in key
        or "\\" in key
        or key != Path(key).name
    ):
        raise NotFound(f"Thread nicht gefunden: {thread_id}")
    return service.store.get_thread(key)


def _bound_to_this_thread(
    service: ThreadService, conversation_id: str, thread_id: str
) -> None:
    try:
        current = service.store.get_source_record(SOURCE_SYSTEM, conversation_id)
    except NotFound:
        return
    if current.bundle_id != thread_id:
        raise InvalidState("closed_chat_thread")


def _source_file(source: str | Path) -> Path:
    if not isinstance(source, (str, Path)):
        raise InvalidState("closed_chat_source")
    path = Path(source)
    if path.is_symlink() or not path.is_file():
        raise InvalidState("closed_chat_source")
    resolved = path.resolve(strict=True)
    if resolved.is_symlink() or not resolved.is_file():
        raise InvalidState("closed_chat_source")
    return resolved


def _read_text(path: Path) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise InvalidState("closed_chat_source") from exc
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidState("closed_chat_encoding") from exc
    if not text.strip():
        raise InvalidState("closed_chat_empty")
    return data


def _archive(root: Path, digest: str, data: bytes) -> str:
    folder = root / ARCHIVE_DIR
    try:
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o700)
        target = folder / digest
        if target.exists():
            _verify(target, digest, data)
            return ARCHIVE_DIR.joinpath(digest).as_posix()
        partial = folder / f".{digest}.partial"
        with partial.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        partial.chmod(0o600)
        try:
            _verify(partial, digest, data)
        except InvalidState:
            partial.unlink(missing_ok=True)
            raise
        partial.replace(target)
        target.chmod(0o600)
        directory = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        _verify(target, digest, data)
    except OSError as exc:
        raise InvalidState("closed_chat_archive") from exc
    return ARCHIVE_DIR.joinpath(digest).as_posix()


def _verify(path: Path, digest: str, data: bytes) -> None:
    try:
        current = path.read_bytes()
    except OSError as exc:
        raise InvalidState("closed_chat_archive_mismatch") from exc
    if current != data or hashlib.sha256(current).hexdigest() != digest:
        raise InvalidState("closed_chat_archive_mismatch")


def _entries(
    service: ThreadService, thread_id: str, conversation_id: str
) -> list[WhiteboardEntry]:
    found: list[WhiteboardEntry] = []
    for entry in service.whiteboard(thread_id):
        metadata = entry.metadata
        if metadata.get("kind") != KIND or metadata.get("conversation_id") != conversation_id:
            continue
        if _hash_of(entry) is None:
            raise InvalidState("closed_chat_provenance_conflict")
        found.append(entry)
    return found


def _hash_of(entry: WhiteboardEntry) -> str | None:
    value = entry.metadata.get("content_sha256")
    if isinstance(value, str) and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value
    ):
        return value
    return None


def _provenance_id(conversation_id: str, digest: str, first_hash: str | None) -> str:
    if first_hash is None or first_hash == digest:
        return conversation_id
    return f"{conversation_id}:{digest}"


def _ensure_record(
    service: ThreadService,
    *,
    source_id: str,
    target_id: str,
    digest: str,
    thread_id: str,
    imported_at: str,
) -> None:
    record = SourceRecord(
        source_system=SOURCE_SYSTEM,
        source_id=source_id,
        target_id=target_id,
        source_hash=digest,
        target_hash=digest,
        bundle_id=thread_id,
        imported_at=imported_at,
        mapping_rule=MAPPING_RULE,
    )
    try:
        current = service.store.get_source_record(SOURCE_SYSTEM, source_id)
    except NotFound:
        service.store.save_source_record(record)
        return
    if (
        current.source_hash != digest
        or current.bundle_id != thread_id
        or current.target_id != target_id
    ):
        raise InvalidState("closed_chat_provenance_conflict")


def _reference(
    *,
    conversation_id: str,
    digest: str,
    size: int,
    status: str,
    archive_path: str,
    prior: str | None,
) -> str:
    lines = [
        "Geschlossener Chat, unveränderte Originalkopie.",
        f"Gespräch: {conversation_id}",
        f"SHA-256: {digest}",
        f"Bytes: {size}",
        f"Status: {status}",
        f"Archiv: {archive_path}",
    ]
    if prior:
        lines.append(f"Vorheriger SHA-256: {prior}")
    return "\n".join(lines)


def _metadata(
    *,
    conversation_id: str,
    digest: str,
    size: int,
    archive_path: str,
    source_path: Path,
    status: str,
    prior: str | None,
) -> dict[str, object]:
    metadata: dict[str, object] = {
        "kind": KIND,
        "origin": "local-file",
        "mapping_rule": MAPPING_RULE,
        "conversation_id": conversation_id,
        "content_sha256": digest,
        "byte_size": size,
        "archive_path": archive_path,
        "source_path": str(source_path),
        "status": status,
    }
    if prior:
        metadata["prior_sha256"] = prior
    return metadata


def _result(
    status: str,
    thread_id: str,
    conversation_id: str,
    digest: str,
    size: int,
    archive_path: str,
    source_path: Path,
    whiteboard_id: str,
    duplicate: bool,
) -> ClosedChatImport:
    return ClosedChatImport(
        status=status,
        thread_id=thread_id,
        conversation_id=conversation_id,
        content_sha256=digest,
        byte_size=size,
        archive_path=archive_path,
        source_path=str(source_path),
        whiteboard_id=whiteboard_id,
        duplicate=duplicate,
    )
