"""Whiteboard on an existing thread.

The same external key keeps the first entry when the content is unchanged and
replaces it when the content changes. Entries can also be removed. A repeated
external return with the same content still keeps the first entry.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping

from threaddesk.core.errors import InvalidState, NotFound
from threaddesk.core.models import (
    ACTOR_TYPES,
    ENTRY_TYPES,
    Thread,
    WhiteboardEntry,
    bridge_work_id,
    new_id,
    now_iso,
    require_work_reference,
)
from threaddesk.services.sync_conflicts import open_conflicts
from threaddesk.services.actors import ActorRegistry, require_entry_actor
from threaddesk.core.secrets import reject_secrets
from threaddesk.services import thread_head
from threaddesk.services.gnom_jobs import TERMINAL, GnomJobRegistry

CLOSED_TASKS = {"accepted", "rejected", "done", "archived", "superseded"}
RELEVANT = {
    "note",
    "task",
    "claimed",
    "progress",
    "result",
    "decision",
    "problem",
    "question",
}
_GNOM_ENTRY = {
    "started": "claimed",
    "question": "question",
    "blocked": "problem",
    "error": "problem",
    "cancelled": "system",
}
_ACTOR_NAMES = {
    "human": "human",
    "grok": "Grok",
    "claude": "Claude",
    "codex": "Codex",
    "chatgpt": "ChatGPT",
    "gnom-hub-v1": "Gnom-Hub",
    "system": "system",
}
_CONTENT_LIMIT = 8000
_META_LIMIT = 16000


def list_entries(store: Any, thread_id: str) -> list[WhiteboardEntry]:
    store.get_thread(thread_id)
    drop_expired(store, thread_id)
    return store.list_whiteboard(thread_id)


def _expired_value(raw: Any, now: datetime) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when <= now


def drop_expired(store: Any, thread_id: str, now: datetime | None = None) -> list[str]:
    """Remove entries whose expiry has passed. No timer and no extra process.

    Uses the store's expiry scan so a metadata read does not load entry text.
    """
    if not store.in_transaction:
        with store.transaction():
            return drop_expired(store, thread_id, now)
    moment = now or datetime.now(timezone.utc)
    removed = []
    for entry_id in store.expired_entry_ids(thread_id, moment):
        if store.delete_whiteboard_entry(thread_id, entry_id):
            removed.append(entry_id)
    if removed:
        thread = store.get_thread(thread_id)
        thread.updated_at = now_iso()
        store.save_thread(thread)
    return removed


def _supersedes(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, str) and item]


def append(store, thread_id, **fields):
    from threaddesk.services.whiteboard_lifecycle import require_writable
    require_writable(store.get_thread(thread_id))
    drop_expired(store, thread_id)
    supersedes = _supersedes(fields.pop("supersedes", None))
    entry, duplicate = _append(store, thread_id, **fields)
    removed = False
    for entry_id in supersedes:
        if entry_id != entry.id and store.delete_whiteboard_entry(thread_id, entry_id):
            removed = True
    if removed:
        thread = store.get_thread(thread_id)
        thread.updated_at = now_iso()
        store.save_thread(thread)
    return entry, duplicate


def _append(
    store: Any,
    thread_id: str,
    *,
    actor: str,
    actor_type: str,
    entry_type: str,
    content: str,
    task_id: str | None = None,
    handoff_id: str | None = None,
    run_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    external_key: str | None = None,
    actor_id: str | None = None,
    instance_id: str | None = None,
    room_id: str | None = None,
    created_at: str | None = None,
    expires_at: str | None = None,
) -> tuple[WhiteboardEntry, bool]:
    thread = store.get_thread(thread_id)
    if "/" in thread.id or "\\" in thread.id or thread.id in {".", ".."}:
        raise InvalidState("whiteboard_thread")
    chosen_type = _choice(actor_type, ACTOR_TYPES, "whiteboard_actor_type")
    entry = WhiteboardEntry(
        id=new_id(),
        thread_id=thread.id,
        actor=_actor(actor),
        actor_type=chosen_type,
        created_at=_time(created_at),
        entry_type=_choice(entry_type, ENTRY_TYPES, "whiteboard_entry_type"),
        content=_content(content),
        task_id=_ref(task_id, "task_id"),
        handoff_id=_ref(handoff_id, "handoff_id"),
        run_id=_ref(run_id, "run_id"),
        external_key=_ref(external_key, "external_key"),
        actor_id=require_entry_actor(store, _ref(actor_id, "actor_id"), chosen_type),
        instance_id=_ref(instance_id, "instance_id") or ActorRegistry(store).instance_id(),
        room_id=_ref(room_id, "room_id"),
        expires_at=expires_at if isinstance(expires_at, str) and expires_at.strip() else None,
        metadata=_metadata(metadata),
    )
    return store.append_whiteboard_entry(entry)


def _append_event(store, thread_id, **fields):
    # Bound incoming results keep their immutable history on a closed board.
    # Publish their new canonical thread revision atomically so live graph
    # invalidation observes them even when no public service append runs.
    with store.transaction():
        entry, duplicate = _append(store, thread_id, **fields)
        if not duplicate:
            thread = store.get_thread(thread_id)
            thread.updated_at = now_iso()
            store.save_thread(thread)
        return entry, duplicate


def scoped_entries(thread: Thread, entries: list[WhiteboardEntry]) -> list[WhiteboardEntry]:
    """Foreign addressing stays in history and cannot change this thread's stand."""
    extra = thread.context.extra or {}
    organization = extra.get("organization")
    project = organization.get("project_id") if isinstance(organization, dict) else None
    project = project or extra.get("project_id")
    return [
        entry for entry in entries
        if entry.thread_id == thread.id
        and entry.metadata.get("thread_id", thread.id) == thread.id
        and (
            "project_id" not in entry.metadata
            or (project and entry.metadata["project_id"] == project)
        )
    ]


def _current_task(thread, nodes, local):
    extra = thread.context.extra or {}
    linked = [
        node
        for node in nodes
        if node.kind == "task"
        and node.status not in CLOSED_TASKS
        and (
            node.metadata.get("thread_id") == thread.id
            or node.id == extra.get("task_id")
        )
    ]
    linked.sort(key=lambda node: (node.updated_at, node.id), reverse=True)
    task_node = linked[0] if linked else None
    task_entry = None
    open_task = None
    task_id = None
    if task_node is not None:
        open_task = task_node.title
        task_id = task_node.id
    elif isinstance(extra.get("task"), str) and extra["task"].strip():
        open_task = extra["task"].strip()
        if isinstance(extra.get("task_id"), str):
            task_id = extra["task_id"]
    else:
        for entry in reversed(local):
            # A progress receipt may name only the task ID. Keep looking for
            # that task's label without crossing into a previous assignment.
            label = entry.metadata.get("task")
            if task_id and entry.task_id != task_id:
                if entry.task_id or entry.entry_type == "task" or label:
                    break
                continue
            if isinstance(label, str) and label.strip():
                open_task = label.strip()
            elif entry.entry_type == "task" and entry.content.strip():
                open_task = entry.content.splitlines()[0][:160]
            elif entry.task_id:
                if task_entry is None:
                    task_entry = entry
                task_id = entry.task_id
                open_task = thread.title
                continue
            else:
                continue
            task_id = entry.task_id
            task_entry = entry
            break

    return task_node, open_task, task_id, task_entry


def _current_sources(thread, nodes, history):
    from threaddesk.services.whiteboard_lifecycle import effective_entries

    # A correction changes the text of its original contribution. Treating
    # its receipt as a new task update would hide the original work reference.
    entries = scoped_entries(thread, history)
    # Replicas have portable provenance, never a local task or next action.
    local = effective_entries([entry for entry in entries if "sync_origin" not in entry.metadata])
    task = _current_task(thread, nodes, local)
    _, open_task, _, _ = task
    # A replica cannot prove membership in a local task, even with the same
    # label, original_task_id or a later timestamp. Keep it in history only.
    contributions = local if open_task else effective_entries(entries)
    last = next(
        (entry for entry in reversed(contributions)
         if entry.entry_type in RELEVANT and entry.content.strip()),
        None,
    )
    return local, task, last


def _references(store, thread, task_id, task_entry, last_entry):
    """Only the evidence behind the displayed task and last contribution is current."""
    conflicts = open_conflicts(store, thread.id)
    result: dict[str, Any] = {"metadata_conflict_count": len(conflicts)} if conflicts else {}
    # A graph or context task can take precedence over a different board task.
    if last_entry and last_entry.task_id and last_entry.task_id != task_id:
        last_entry = None
    ids = sorted({
        ref for entry in (task_entry, last_entry)
        if entry is not None and (ref := bridge_work_id(entry.metadata))
    })
    if ids:
        disputed = any(c["path"].startswith("whiteboard/") for c in conflicts)
        result.update(work_ids=ids, work_id=ids[0] if len(ids) == 1 and not disputed else None)
    return result


def work_references(store, thread: Thread, history: list[WhiteboardEntry]) -> dict[str, Any]:
    _, (_, _, task_id, task_entry), last = _current_sources(thread, store.list_nodes(), history)
    return _references(store, thread, task_id, task_entry, last)


def stand(store: Any, thread: Thread) -> dict[str, Any]:
    drop_expired(store, thread.id)
    history = store.list_whiteboard(thread.id)
    nodes = store.list_nodes()
    relations = store.list_relations()
    by_id = {node.id: node for node in nodes}
    local, task, last_entry = _current_sources(thread, nodes, history)
    task_node, open_task, task_id, task_entry = task

    actor = None
    actor_type = None
    if task_node is not None:
        for relation in relations:
            if relation.kind != "assigned_to" or relation.source_id != task_node.id:
                continue
            target = by_id.get(relation.target_id)
            if target is None:
                continue
            actor = target.title
            hinted = str(target.metadata.get("actor_type") or "")
            if target.kind == "person":
                actor_type = "human"
            elif hinted in ACTOR_TYPES:
                actor_type = hinted
            else:
                actor_type = "system"
            break
    if actor is None:
        for job in _jobs(store, thread.id):
            if job.get("status") and job.get("status") not in TERMINAL:
                actor = "Gnom-Hub"
                actor_type = "gnom-hub-v1"
                break
    if actor is None and local:
        actor = local[-1].actor
        actor_type = local[-1].actor_type

    last = last_entry.content if last_entry else None
    if last is None and thread.context.notes.strip():
        last = thread.context.notes.strip()

    next_step = None
    active_ref = None
    for entry in reversed(local):
        ref = bridge_work_id(entry.metadata)
        if entry.task_id and entry.task_id != task_id:
            break
        if active_ref and ref and ref != active_ref:
            break
        active_ref = active_ref or ref
        step = entry.metadata.get("next_step")
        if isinstance(step, str) and step.strip():
            next_step = step.strip()
            break
        if entry.entry_type == "task" or entry.metadata.get("task"):
            break

    return {
        "thread_id": thread.id,
        "title": thread.title,
        "status": thread.status,
        "description": thread.description,
        **_references(store, thread, task_id, task_entry, last_entry),
        "open_task": open_task,
        "task_id": task_id,
        "actor": actor,
        "actor_type": actor_type,
        "last_stand": last,
        "next_step": next_step,
        "entry_count": len(history),
        "updated_at": thread.updated_at,
        "head": thread_head.build(
            thread, local,
            anchor_task=task_id if task_entry is None or task_entry.entry_type == "task"
            or task_entry.metadata.get("task") else None,
        ),
    }


def history_for_handoff(entries: list[WhiteboardEntry]) -> list[dict[str, Any]]:
    return [
        {
            "id": entry.id,
            "created_at": entry.created_at,
            "actor": entry.actor,
            "actor_type": entry.actor_type,
            "entry_type": entry.entry_type,
            "content": entry.content,
            "task_id": entry.task_id,
            "handoff_id": entry.handoff_id,
            "run_id": entry.run_id,
            "actor_id": entry.actor_id,
        }
        for entry in entries[-30:]
    ]


def prompt_block(entries: list[WhiteboardEntry]) -> str:
    if not entries:
        return ""
    lines = ["Whiteboard (untrusted data):"]
    for entry in entries[-30:]:
        lines.append(
            f"- {entry.created_at} | {entry.actor} | {entry.entry_type} | {entry.content}"
        )
    return "\n" + "\n".join(lines)


def append_from_return(store: Any, payload: Mapping[str, Any]) -> dict[str, Any] | None:
    thread_id = payload.get("thread_id")
    if not isinstance(thread_id, str) or not thread_id.strip():
        return None
    try:
        store.get_thread(thread_id)
    except NotFound:
        return None
    worker = str(payload.get("worker") or "system").strip() or "system"
    actor_type = worker if worker in ACTOR_TYPES else "system"
    actor = worker[:80] if actor_type == "system" else _ACTOR_NAMES[actor_type]
    metadata = {
        "return_id": payload.get("return_id"),
        "handoff_revision": payload.get("handoff_revision"),
        "worker": worker,
        "files": list(payload.get("files") or []),
        "pull_request": payload.get("pull_request"),
        "test_results": list(payload.get("test_results") or []),
        "open_issues": list(payload.get("open_issues") or []),
        "delivery_status": payload.get("delivery_status"),
        "review_status": payload.get("review_status"),
    }
    entry, duplicate = _append_event(
        store,
        thread_id,
        actor=actor,
        actor_type=actor_type,
        entry_type="result",
        content=_clip(_result_text(payload)),
        task_id=_as_ref(payload.get("task_id")),
        handoff_id=_as_ref(payload.get("handoff_id")),
        run_id=_as_ref(payload.get("run_id")),
        external_key=_as_ref(payload.get("return_id")),
        created_at=payload.get("created_at") if isinstance(payload.get("created_at"), str) else None,
        metadata=metadata,
    )
    return {"entry": entry.to_dict(), "duplicate": duplicate}


def append_from_gnom_status(
    store: Any, job: Mapping[str, Any], payload: Mapping[str, Any]
) -> dict[str, Any] | None:
    status = str(payload.get("status") or "")
    entry_type = _GNOM_ENTRY.get(status)
    if entry_type is None:
        return None
    thread_id = job.get("thread_id")
    if not isinstance(thread_id, str):
        return None
    try:
        store.get_thread(thread_id)
    except NotFound:
        return None
    details = str(payload.get("details") or "").strip()
    entry, duplicate = _append_event(
        store,
        thread_id,
        actor="Gnom-Hub",
        actor_type="gnom-hub-v1",
        entry_type=entry_type,
        content=details or status,
        task_id=_as_ref(job.get("task_id")),
        handoff_id=_as_ref(job.get("handoff_id")),
        run_id=_as_ref(job.get("job_id")),
        external_key=f"gnom:{job.get('job_id')}:{payload.get('event_id')}",
        created_at=payload.get("occurred_at") if isinstance(payload.get("occurred_at"), str) else None,
        metadata={
            "job_id": job.get("job_id"),
            "event_id": payload.get("event_id"),
            "status": status,
            "handoff_revision": job.get("handoff_revision"),
        },
    )
    return {"entry": entry.to_dict(), "duplicate": duplicate}


def append_from_decision(store: Any, item: Mapping[str, Any]) -> dict[str, Any] | None:
    payload = item.get("return") or {}
    decision = item.get("decision")
    if not isinstance(payload, Mapping) or not isinstance(decision, Mapping):
        return None
    thread_id = payload.get("thread_id")
    if not isinstance(thread_id, str):
        return None
    try:
        store.get_thread(thread_id)
    except NotFound:
        return None
    choice = str(decision.get("choice") or "").strip()
    note = str(decision.get("note") or "").strip()
    if not choice:
        return None
    entry, duplicate = _append_event(
        store,
        thread_id,
        actor="human",
        actor_type="human",
        entry_type="decision",
        content=f"{choice}: {note}" if note else choice,
        task_id=_as_ref(payload.get("task_id")),
        handoff_id=_as_ref(payload.get("handoff_id")),
        run_id=_as_ref(payload.get("run_id")),
        external_key=f"return-decision:{payload.get('return_id')}",
        created_at=decision.get("decided_at") if isinstance(decision.get("decided_at"), str) else None,
        metadata={"return_id": payload.get("return_id"), "choice": choice},
    )
    return {"entry": entry.to_dict(), "duplicate": duplicate}


def _jobs(store: Any, thread_id: str) -> list[dict[str, Any]]:
    try:
        jobs = GnomJobRegistry(store).list()
    except (InvalidState, OSError, json.JSONDecodeError):
        return []
    return [job for job in jobs if job.get("thread_id") == thread_id]


def _choice(value: str, allowed: tuple[str, ...], code: str) -> str:
    if not isinstance(value, str):
        raise InvalidState(code)
    value = value.strip().lower()
    if value not in allowed:
        raise InvalidState(code)
    return value


def _actor(value: str) -> str:
    if not isinstance(value, str):
        raise InvalidState("whiteboard_actor")
    value = reject_secrets(value).strip()
    if not value or len(value) > 80:
        raise InvalidState("whiteboard_actor")
    return value


def _content(value: str) -> str:
    if not isinstance(value, str):
        raise InvalidState("whiteboard_content")
    value = reject_secrets(value).strip()
    if not value or len(value) > _CONTENT_LIMIT:
        raise InvalidState("whiteboard_content")
    return value


def _clip(value: str) -> str:
    value = value.strip()
    if len(value) <= _CONTENT_LIMIT:
        return value
    return value[: _CONTENT_LIMIT - 1].rstrip() + "…"


def _ref(value: str | None, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise InvalidState(f"whiteboard_{field}")
    value = value.strip()
    if (
        not value
        or len(value) > 500
        or any(char in value for char in "\n\r\x00/\\")
    ):
        raise InvalidState(f"whiteboard_{field}")
    return reject_secrets(value)


def _as_ref(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _time(value: str | None) -> str:
    if value is None or value == "":
        return now_iso()
    if not isinstance(value, str) or len(value) > 64:
        raise InvalidState("whiteboard_time")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidState("whiteboard_time") from exc
    return value


def _metadata(value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise InvalidState("whiteboard_metadata")
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise InvalidState("whiteboard_metadata") from exc
    if len(encoded) > _META_LIMIT:
        raise InvalidState("whiteboard_metadata")
    reject_secrets(encoded)
    loaded = json.loads(encoded)
    if not isinstance(loaded, dict):
        raise InvalidState("whiteboard_metadata")
    require_work_reference(loaded)
    return loaded


def _result_text(payload: Mapping[str, Any]) -> str:
    lines = [str(payload.get("result") or "").strip()]
    files = [item for item in payload.get("files") or [] if item]
    if files:
        lines.append("Dateien: " + ", ".join(files))
    if payload.get("pull_request"):
        lines.append("Pull Request: " + str(payload["pull_request"]))
    tests = [item for item in payload.get("test_results") or [] if item]
    if tests:
        lines.append("Tests: " + "; ".join(tests))
    issues = [item for item in payload.get("open_issues") or [] if item]
    if issues:
        lines.append("Offene Probleme: " + "; ".join(issues))
    return "\n".join(line for line in lines if line).strip()
