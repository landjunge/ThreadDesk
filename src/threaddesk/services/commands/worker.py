"""KirOS records facts on one owning board. No launch, retry or message transport."""
from __future__ import annotations

from hashlib import sha256

from threaddesk.core.errors import ManagementError
from threaddesk.core.models import now_iso
from threaddesk.server_sync.desktop import BindingBook
from threaddesk.services.commands.model import CommandSpec, workspace_identity
from threaddesk.services.commands.schemas import ID, PAGE, REV, choice, obj, page
from threaddesk.services.commands.validation import ID as VALID_ID
from threaddesk.services.commands.validation import encode
from threaddesk.services.sync_conflicts import open_conflicts

SESSION = {"type": "string", "pattern": "^[A-Za-z0-9_.:-]{1,128}$"}
IDENTITY = {"id": ID, "work_id": ID}
BINDING = {**IDENTITY, "worker_id": ID, "session_id": SESSION,
           "generation": {"type": "integer", "minimum": 1}, "source_revision": REV}
EVENTS = ("assigned", "reassigned", "delivered", "accepted", "active", "progress",
          "checkpoint", "change", "received", "applied", "question", "answer",
          "waiting", "blocked", "paused", "resumed", "result", "verified",
          "stopped", "failed", "unknown")
REPLIES = {"received": ("change", "answer"), "applied": ("received", "change", "answer"),
           "answer": ("question",), "verified": ("result",)}


def specifications():
    yield CommandSpec("worker.context", "whiteboard", "Read exact local identity and outgoing sync binding.",
                      obj({"id": ID}, ("id",)), context)
    yield CommandSpec("worker.status", "whiteboard", "Read one work history in generation and event order.",
                      obj({**IDENTITY, **PAGE}, IDENTITY), status)
    yield CommandSpec("worker.event", "whiteboard", "Record one revision-bound KirOS event without dispatch.",
                      obj({**BINDING, "event": choice(*EVENTS), "cli_session_id": {"type": "string", "pattern": "^[A-Za-z0-9_.:#-]{1,128}$"},
                           "content": {"type": "string", "minLength": 1, "maxLength": 8000},
                           "reply_to": ID, "evidence_ref": {"type": "string", "minLength": 1, "maxLength": 500},
                           "tokens": REV, "cost_micros": REV, "currency": {"type": "string", "pattern": "^[A-Z]{3}$"}},
                          (*BINDING, "event", "content")), append, effect="data",
                      scope="workspace.write", revision_target="id", affects_index=True)


def _digest(data):
    return sha256(encode(data).encode()).hexdigest()


def _require(condition, code="worker_conflict"):
    if not condition:
        raise ManagementError(code, "Worker identity, history or transition does not match the owning thread")


def context(svc, args):
    with svc.store.whiteboard_read_snapshot():
        return _context(svc, args)


def _context(svc, args):
    t = svc.store.whiteboard_snapshot_thread(args["id"])
    config = BindingBook(svc).load(t.id) or {}
    mirror = config.get("project_id") or None
    _require(mirror is None or isinstance(mirror, str) and VALID_ID.fullmatch(mirror), "worker_binding_invalid")
    extra = t.context.extra or {}
    organization = extra.get("organization") or {}
    return {"id": t.id, "workspace_id": workspace_identity(svc.store), "revision": t.revision,
            "project_id": organization.get("project_id") or extra.get("project_id"),
            "mirror_id": mirror, "metadata_conflict_count": len(open_conflicts(svc.store, t.id)),
            "context_sha256": _digest([t.title, t.description, t.context.notes])}


def _key(work, sequence):
    # Immutable hash receipts in the same store transaction detect removed rows,
    # including a missing tail, and prohibit assigning this work on a second board.
    return "worker-" + _digest([work, sequence])


def _history(store, args):
    entries = []
    for row in store.list_whiteboard(args["id"]):
        meta = row.metadata.get("kiros_event")
        if isinstance(meta, dict) and meta.get("work_id") == args["work_id"]:
            _require(type(meta.get("sequence")) is int, "worker_history_invalid")
            entries.append({**meta, "content": row.content})
    entries.sort(key=lambda e: e["sequence"])
    owner = workspace_identity(store)
    local = not entries or entries[0].get("workspace_id") == owner
    previous = None
    for seq, entry in enumerate(entries, 1):
        digest = _digest({k: v for k, v in entry.items() if k != "event_id"})
        _require(entry["sequence"] == seq and entry.get("previous") == previous
                 and entry.get("event_id") == digest and entry.get("workspace_id") == entries[0]["workspace_id"]
                 and entry.get("id") == entries[0]["id"], "worker_history_invalid")
        if local:
            receipt = store.get_management_operation(_key(args["work_id"], seq))
            _require(receipt and receipt.get("event_id") == digest and entry["id"] == args["id"],
                     "worker_history_invalid")
        previous = digest
    if local:
        _require(not store.get_management_operation(_key(args["work_id"], len(entries) + 1)),
                 "worker_history_invalid")
    return entries, local


def status(svc, args):
    with svc.store.whiteboard_read_snapshot():
        thread = svc.store.whiteboard_snapshot_thread(args["id"])
        entries, local = _history(svc.store, args)
    assignment = next((e for e in reversed(entries) if e["event"] in ("assigned", "reassigned")), None)
    return {"id": thread.id, "revision": thread.revision, "found": bool(entries), "owner": local,
            "assignment": assignment, "last": entries[-1] if entries else None,
            **page(entries, args, name="events")}


def _transition(events, args, revision):
    kind = args["event"]
    reply = args.get("reply_to")
    if not events:
        _require(kind == "assigned" and args["generation"] == 1 and args["source_revision"] == revision and not reply)
        return
    last = events[-1]
    _require(kind != "assigned" and args["source_revision"] == last["source_revision"])
    if kind == "reassigned":
        checkpoint = next((e for e in reversed(events) if e["event"] == "checkpoint"), last)
        _require(last["event"] in ("stopped", "failed") and reply == checkpoint["event_id"]
                 and args["generation"] == last["generation"] + 1
                 and all(args["session_id"] != e["session_id"] for e in events))
        return
    _require(all(args[k] == last[k] for k in ("generation", "worker_id", "session_id")))
    current = [e for e in events if e["generation"] == args["generation"]]
    if "cli_session_id" in args:
        _require(all(e.get("cli_session_id", args["cli_session_id"]) == args["cli_session_id"] for e in current))
    before = last["event"]
    _require(before not in ("stopped", "failed", "verified"))
    if before == "unknown":
        _require(kind in ("stopped", "failed", "result") and args.get("evidence_ref"))
    if before == "result":
        _require(kind == "verified")
    handoff = ("delivered", "accepted", "active")
    completed = tuple(e["event"] for e in current if e["event"] in handoff)
    if kind in handoff:
        _require(completed == handoff[:handoff.index(kind)])
    if kind in ("progress", "checkpoint", "question", "waiting", "paused", "resumed", "result", "change"):
        _require(completed == handoff)
    pause = next((e["event"] for e in reversed(current) if e["event"] in ("paused", "resumed")), None)
    if kind == "resumed":
        _require(pause == "paused")
    if kind in ("paused", "progress", "checkpoint", "question", "waiting", "result"):
        _require(pause != "paused")
    if kind in REPLIES or reply:
        target = next((e for e in current if e["event_id"] == reply), None)
        _require(target and target["event"] in REPLIES.get(kind, EVENTS), "worker_reply_invalid")
        if kind in REPLIES:
            change = reply if target["event"] in ("change", "answer") else target.get("reply_to")
            if kind == "applied":
                received = [e["event_id"] for e in current if e["event"] == "received" and e.get("reply_to") == change]
                _require(received and not any(e["event"] == kind and e.get("reply_to") in [change, *received]
                                              for e in current), "worker_reply_invalid")
            _require(not any(e["event"] == kind and e.get("reply_to") == reply for e in current),
                     "worker_reply_invalid")
    if kind == "verified":
        _require(before == "result" and args.get("evidence_ref", "").strip())


def append(svc, args):
    store = svc.store
    thread = store.get_thread(args["id"])
    entries, local = _history(store, args)
    _require(local, "worker_owner_mismatch")
    args = {**args, "content": args["content"].strip()}
    if args["event"] == "assigned" and entries:
        previous = {k: v for k, v in entries[0].items() if k not in
                    ("event_id", "sequence", "previous", "workspace_id", "recorded_at")}
        _require(previous == args)
        return {"id": thread.id, "revision": thread.revision, "entry": entries[0], "duplicate": True}
    _transition(entries, args, thread.revision)
    _require(("cost_micros" in args) == ("currency" in args))
    entry = {**args, "workspace_id": workspace_identity(store), "sequence": len(entries) + 1,
             "previous": entries[-1]["event_id"] if entries else None, "recorded_at": now_iso()}
    entry["event_id"] = _digest(entry)
    types = {"assigned": "task", "reassigned": "task", "accepted": "claimed", "result": "result",
             "question": "question", "answer": "decision", "failed": "problem", "blocked": "problem"}
    svc.append_whiteboard(thread.id, actor="KirOS", actor_type="local-assistant",
                          entry_type=types.get(args["event"], "progress"), content=args["content"],
                          task_id=args["work_id"], run_id=args["session_id"],
                          metadata={"kiros_event": {k: v for k, v in entry.items() if k != "content"}})
    key = _key(args["work_id"], entry["sequence"])
    store.save_management_operation(key, {"kind": "worker_event", "storage_operation_id": key,
                                          "event_id": entry["event_id"], "recorded_at": entry["recorded_at"]})
    return {"id": thread.id, "revision": store.get_thread(thread.id).revision, "entry": entry, "duplicate": False}
