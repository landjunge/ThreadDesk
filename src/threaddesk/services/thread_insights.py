"""Read-only thread evidence and compact re-entry. No inference starts work."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from hashlib import sha512
import json
import re
import unicodedata
from collections import defaultdict
from itertools import islice

from threaddesk.core.errors import ManagementError, NotFound, SecretRejected
from threaddesk.core.models import now_iso
from threaddesk.core.secrets import reject_secrets
from threaddesk.services.thread_management import ID, organization

_ACTOR = ContextVar("thread_change_origin", default=("Unbekannt", "lokal"))
_HISTORY = "threaddesk.change-log.v1"
_MAX_HISTORY = 64
_MAX_ITEMS = 80
_MAX_BYTES = 4096


def _text(value, limit=320):
    if value is None:
        return ""
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    try:
        if re.search(r"://[^/@\s]+@", value):
            return "[geschützt]"
        reject_secrets(value)
    except SecretRejected:
        return "[geschützt]"
    return value if len(value) <= limit else value[:limit - 1] + "…"


@contextmanager
def insight_actor(transport, principal=None):
    """Only callers that have authenticated a name may supply a principal."""
    token = _ACTOR.set((_text(principal, 100) if principal else _ACTOR.get()[0],
                        "Transport · " + _text(transport, 50)))
    try:
        yield
    finally:
        _ACTOR.reset(token)


def _key(identity):
    # Period is outside the public operation alphabet. Keep USTAR names short. The owned result
    # shape permits the existing trash receipt reducer to purge old text.
    return "thread-history." + sha512(identity.encode()).hexdigest()[:64]


def _changes(store, thread):
    record = store.get_management_operation(_key(thread.id))
    if not record or record.get("kind") != _HISTORY:
        return [], False
    result = record.get("result") or {}
    if result.get("id") != thread.id or result.get("created_at") != thread.created_at:
        return [], False
    context = result.get("context", {})
    return context.get("changes", []), bool(context.get("truncated"))


def _fields(thread):
    extra = thread.context.extra
    return {"title": thread.title, "description": thread.description, "status": thread.status,
            "notes": thread.context.notes, "files": thread.context.files,
            "family_slots": thread.family_slots, "snapshot_id": thread.current_snapshot_id,
            **{name: extra.get(name) for name in
               ("organization", "decisions", "reentry", "task", "next_step", "whiteboard")}}


def _excerpt(text, offset):
    if re.search(r"://[^/@\s]+@", text):
        return "[geschützt]"
    try:
        reject_secrets(text)
    except SecretRejected:
        return "[geschützt]"
    return "…" + text[offset:]


def record_changes(store, previous, thread):
    """Called within save_thread's transaction. No side log for unchanged metadata."""
    if previous is None:
        return
    before, after = _fields(previous), _fields(thread)
    fields = [key for key, value in after.items() if value != before[key]]
    if not fields:
        return
    if not store.in_transaction:
        raise RuntimeError("Thread history requires the owning write transaction")
    actor, source = _ACTOR.get()
    stamp = now_iso()
    changes, truncated = _changes(store, thread)
    for field in fields:
        old, new = before[field], after[field]
        if isinstance(old, str) and isinstance(new, str) and max(len(old), len(new)) > 320:
            # Show the changed location even when both values share a long prefix.
            start = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
            if start > 100:
                old, new = (_excerpt(value, start - 80) for value in (old, new))
        changes.append({"actor": actor, "source": source, "at": stamp,
                        "revision": thread.revision, "field": field, "old": _text(old), "new": _text(new)})
    key = _key(thread.id)
    result = {"id": thread.id, "created_at": thread.created_at, "revision": thread.revision,
              "context": {"changes": changes[-_MAX_HISTORY:], "truncated": truncated or len(changes) > _MAX_HISTORY}}
    store.save_management_operation(key, {"storage_operation_id": key, "kind": _HISTORY,
                                          "request_hash": sha512(key.encode()).hexdigest(),
                                          "result": result}, replace=True)


_LABELS = {
    "decision": r"entscheidung(?:en)?|beschluss|beschlüsse|entschieden|decision(?:s)?|wir haben entschieden",
    "task": r"aufgaben?|todo|to-do|task(?:s)?|offene punkte|verbesserung(?:en)?",
    "next_step": r"nächste[rns]? schritt(?:e)?|als nächstes|next steps?|danach",
    "question": r"offene fragen?|frage|question",
    "source": r"quellen?|belege?|nachweis|sources?",
    "finding": r"befunde?|ergebnis(?:se)?|result(?:s)?",
}
_LABEL = re.compile("^(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _LABELS.items())
                    + r")(?:\s*[:–—-]\s*|\s*(?=$)|\s+(?=ist\b|wird\b))", re.I)
_PROSE = re.compile(
    r"^(?:(?P<decision>wir haben (?:entschieden|beschlossen)|es wurde beschlossen|we decided)"
    r"|(?P<next_step>als nächstes|im nächsten schritt|next we)"
    r"|(?P<task>wir müssen|noch zu erledigen|we need to))\b[,\s]+", re.I)
_REF = re.compile(r"(?<![a-zA-Z0-9])([a-f0-9]{12})(?![a-zA-Z0-9])")
_URL = re.compile(r"https?://[^\s<>]+", re.I)
_BULLET = re.compile(r"^(?:[-*•]|[A-Z0-9]{1,3}[.)])\s+", re.I)


def _item(kind, text, ref, revision, state="unconfirmed", **fields):
    return {"kind": kind, "text": _text(text, 420), "state": state,
            "source_ref": _text(ref, 180), "source_revision": _text(str(revision), 100), **fields}


def _extract(thread):
    # Only the thread's own prose, never documents, URLs or attached prompts.
    for field, raw in (("description", thread.description), ("notes", thread.context.notes)):
        heading = ""
        for number, line in enumerate(raw[:65536].splitlines(), 1):
            line = line.strip().lstrip("# ").strip()
            if not line:
                continue
            listed = bool(_BULLET.match(line))
            line = _BULLET.sub("", line).replace("**", "")
            ref = f"thread:{thread.id}:{field}:L{number}"
            if not listed and (head := _LABEL.fullmatch(line.split(" (")[0])):
                heading = head.lastgroup
                continue
            for url in _URL.findall(line):
                if "@" not in url.split("://", 1)[1].split("/", 1)[0]:
                    yield _item("source", url.rstrip(".,;)"), ref, thread.revision)
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", line):
                match = _LABEL.match(sentence) or _PROSE.match(sentence)
                if match:
                    kind, content = match.lastgroup, sentence[match.end():].strip()
                    if not content:
                        heading = kind
                        continue
                elif listed and heading:
                    kind, content = heading, sentence
                else:
                    if not listed:
                        heading = ""
                    continue
                if kind != "source" or not _URL.fullmatch(content):
                    yield _item(kind, content, ref, thread.revision)
                listed = False


def _node_item(node):
    from threaddesk.services.knowledge_memory import knowledge_kind
    kind = knowledge_kind(node)
    if node.status in {"done", "accepted", "superseded", "rejected", "archived"}:
        state = "historical"
    elif node.status == "confirmed" or kind == "task" and node.status in {
        "ready", "assigned", "active", "in_progress", "blocked", "waiting"
    }:
        state = "current"
    else:
        state = "unconfirmed"
    return _item(kind, node.title, f"node:{node.id}", node.revision, state,
                 status=node.status, evidence_ref=_text(node.source, 160),
                 evidence_revision=_text(node.metadata.get("source_revision"), 100))


def _normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def _comparison(text):
    words = _normalize(text).split()
    negative = {"nicht", "kein", "keine", "keinen", "nie", "no", "not", "never"}
    return set(words) - negative, bool(set(words) & negative)


def _disagrees(a, b):
    wa, na = _comparison(a)
    wb, nb = _comparison(b)
    if wa == wb and wa and na != nb:
        return True
    # A specific subject with two different assigned values, not simply two
    # confirmed decisions on unrelated topics.
    def assignment(value):
        parts = re.split(r"\s*(?:[:=]|\bist\b|\bis\b|\bbeträgt\b)\s*", value, maxsplit=1, flags=re.I)
        return tuple(_normalize(x) for x in parts) if len(parts) == 2 else ("", "")
    ka, va = assignment(a)
    kb, vb = assignment(b)
    return bool(ka and ka == kb and va and vb and va != vb)


def _pair(left, right, identity, reason):
    return {"left": left["text"], "right": right["text"], "thread_id": identity,
            "source_ref": left["source_ref"], "other_ref": right["source_ref"],
            "source_revision": left["source_revision"], "other_revision": right["source_revision"],
            "reason": reason}


def _conflicts(items, identity):
    active = [x for x in items if x["kind"] == "decision" and x["state"] != "historical"]
    conflicts = []
    for i, left in enumerate(active):
        for right in active[:i]:
            if _disagrees(left["text"], right["text"]):
                left["state"] = right["state"] = "conflicting"
                if len(conflicts) < 33:
                    conflicts.append(_pair(left, right, identity, "Abweichende Aussagen zum selben Thema prüfen"))
    return conflicts


def _compact(thread, items, partial):
    labels = {"next_step": "Nächster Schritt", "task": "Aufgabe", "decision": "Beschluss",
              "question": "Frage", "summary": "Stand", "source": "Quelle", "finding": "Befund"}
    lines = [f"{_text(thread.title, 160)} · {thread.id} · r{thread.revision} · {thread.status}",
             "Gespeicherte Hinweise, keine Ausführungsfreigabe. Quellen ungeprüft."]
    seen, included = set(), 0
    active = [x for x in items if x["state"] != "historical" and x["kind"] in labels]
    priority = {"conflicting": 0, "current": 1, "unconfirmed": 2}
    for item in sorted(active, key=lambda x: (priority[x["state"]], list(labels).index(x["kind"]))):
        text = " ".join(item["text"].split())
        key = (item["kind"], text.casefold(), item["state"])
        if key in seen:
            continue
        seen.add(key)
        prefix = {"conflicting": "Widerspruch prüfen", "unconfirmed": "Unbestätigt", "current": "Aktuell"}[item["state"]]
        source = f'{item["source_ref"]}@{item["source_revision"]}'
        if item.get("evidence_ref"):
            source += " · " + item["evidence_ref"] + "@" + (item.get("evidence_revision") or "?")
        line = f'{prefix} · {labels[item["kind"]]} · {text} [{source}]'
        if len("\n".join(lines + [line]).encode()) > _MAX_BYTES:
            partial = True
            continue
        lines.append(line)
        included += 1
        partial |= text.endswith("…")
    text = "\n".join(lines)
    return {"text": text, "bytes": len(text.encode()), "max_bytes": _MAX_BYTES,
            "included": included, "considered": len(items), "truncated": partial}


def local_context(thread, nodes, board=()):
    """Bound to one thread. Never transfer other threads' suggestions into a handoff."""
    extracted = list(islice(_extract(thread), _MAX_ITEMS + 1))
    items = [_node_item(node) for node in nodes[:_MAX_ITEMS]]
    saved = thread.context.extra.get("reentry")
    if isinstance(saved, dict):
        for key in ("next_step", "summary"):
            if isinstance(saved.get(key), str) and saved[key].strip():
                items.append(_item(key, saved[key], f"thread:{thread.id}:reentry:{key}", thread.revision,
                                   evidence_ref=_text(saved.get("source_ref"), 120),
                                   evidence_revision=_text(saved.get("source_revision"), 80)))
    legacy = thread.context.extra.get("decisions")
    if isinstance(legacy, list):
        for i, value in enumerate(legacy[:_MAX_ITEMS]):
            if isinstance(value, str) and value.strip():
                items.append(_item("decision", value, f"thread:{thread.id}:decisions:{i}", thread.revision))
    for entry in board[:_MAX_ITEMS]:
        if entry.entry_type in {"decision", "task", "question", "result"}:
            ref = entry.metadata.get("whiteboard_edited", {}).get("correction_id", entry.id)
            kind = "finding" if entry.entry_type == "result" else entry.entry_type
            items.append(_item(kind, entry.content, f"whiteboard:{ref}", thread.revision, actor=_text(entry.metadata.get("whiteboard_edited", {}).get("actor", entry.actor), 100)))
    partial = len(nodes) > _MAX_ITEMS or len(board) > _MAX_ITEMS or len(extracted) > _MAX_ITEMS or any(
        len(raw) > 65536 for raw in (thread.description, thread.context.notes))
    partial |= isinstance(legacy, list) and len(legacy) > _MAX_ITEMS
    extracted = extracted[:_MAX_ITEMS]
    rows = items + extracted
    conflicts = _conflicts(rows, thread.id)
    return {"relevance": items, "extracted": extracted, "conflicts": conflicts[:32],
            "handoff": _compact(thread, rows, partial), "truncated": partial or len(conflicts) > 32}


def _references(thread):
    org = organization(thread) if isinstance(thread.context.extra.get("organization"), dict) else {"related_thread_ids": [], "parent_thread_id": None}
    refs = {value: "related" for value in org["related_thread_ids"] if isinstance(value, str)}
    if isinstance(org["parent_thread_id"], str):
        refs[org["parent_thread_id"]] = "parent"
    for field in (thread.description, thread.context.notes):
        for identity in _REF.findall(field):
            refs.setdefault(identity, "mention")
    refs.pop(thread.id, None)
    return refs


def _duplicates(thread, rows, others, nodes):

    # Compare only records with shared vocabulary. A different amount, date,
    # negation or claimed assignment is not evidence that a merge is safe.
    seen = defaultdict(list)
    result = []
    local = [_item("thread", thread.title, "thread:" + thread.id, thread.revision)]
    local.extend(x for x in rows if x["kind"] in {"task", "decision", "finding", "question"}
                 and x["state"] not in {"historical", "conflicting"})

    def candidates():
        for item in local:
            yield thread.id, item
        for other in others.values():
            if other.id != thread.id:
                yield other.id, _item("thread", other.title, "thread:" + other.id, other.revision)
        for node in nodes:
            owner = node.metadata.get("thread_id")
            if isinstance(owner, str) and owner != thread.id and owner in others:
                item = _node_item(node)
                if item["state"] != "historical":
                    yield owner, item

    keys = [_comparison(x["text"]) for x in local]
    for index, (owner, item) in enumerate(candidates()):
        if item["text"].endswith("…") or item["text"] == "[geschützt]":
            continue
        words, negative = _comparison(item["text"])
        if not words:
            continue
        matched = set()
        for word in sorted(words):
            for i in seen.get((item["kind"], word), ()):
                if i in matched:
                    continue
                matched.add(i)
                other = local[i]
                wa, na = keys[i]
                if negative != na or len(wa & words) < 0.8 * len(wa | words):
                    continue
                exact = _normalize(item["text"]) == _normalize(other["text"])
                if not exact and (len(wa & words) < 3 or _disagrees(item["text"], other["text"])
                                  or any(any(c.isdigit() for c in w) for w in wa ^ words)):
                    continue
                reason = "Gleicher Wortlaut" if exact else "Sehr ähnliche Begriffe"
                result.append(_pair(other, item, owner, reason + " · Zusammenführung prüfen"))
                if len(result) > 32:
                    return result
        if owner == thread.id:
            for word in words:
                seen[item["kind"], word].append(index)
    return result


def _board(store, thread):
    from threaddesk.core.whiteboard_versions import correction_chains
    from threaddesk.services.whiteboard import scoped_entries
    from threaddesk.services.whiteboard_lifecycle import effective_entries

    entries = [e for e in scoped_entries(thread, store.list_whiteboard(thread.id))
               if not e.expires_at]
    originals = {e.id: e for e in entries}
    history = []
    for identity, edits in correction_chains(entries).items():
        old = originals[identity]
        for edit in edits:
            history.append({"actor": _text(edit.actor, 100), "at": edit.created_at, "field": "whiteboard",
                            "old": _text(old.content), "new": _text(edit.content), "revision": None,
                            "source": f"whiteboard:{old.id} → {edit.id}"})
            old = edit
    return list(reversed(effective_entries(entries))), history


def thread_insights(service, thread_id):
    """Read the local evidence, plus explicitly separate workspace suggestions."""
    from threaddesk.services.knowledge_memory import INSTRUCTION
    if not isinstance(thread_id, str) or not ID.fullmatch(thread_id):
        raise ManagementError("validation_error", "Exakte Thread-ID erforderlich.")
    store = service.store
    try:
        with nullcontext() if store.in_transaction else store.transaction():
            thread = store.get_thread(thread_id)
            history, partial = _changes(store, thread)
            board, corrections = _board(store, thread)
            threads = {t.id: t for t in store.list_threads(include_archived=True)}
            nodes = service.list_nodes()
    except NotFound as exc:
        raise ManagementError("not_found", "Thread wurde nicht gefunden.") from exc

    own = [n for n in nodes if n.metadata.get("thread_id") == thread_id]
    own.sort(key=lambda n: (n.updated_at, n.id), reverse=True)
    by_id = {n.id: n for n in own}
    for node in own:
        replaces = node.metadata.get("supersedes")
        old_id = replaces.get("node_id") if isinstance(replaces, dict) else None
        old = by_id.get(old_id) if isinstance(old_id, str) else None
        if old and old.status == "superseded" and node.kind == old.kind == "decision":
            history.append({"actor": "Unbekannt", "at": node.created_at, "field": "decision",
                            "old": _text(old.title), "new": _text(node.title), "revision": None,
                            "source": f"node:{old.id}@{old.revision} → {node.id}@{node.revision}"})
    history.extend(corrections)
    history.sort(key=lambda x: (x["at"], x["revision"] or 0), reverse=True)
    summary = local_context(thread, own, board)
    links, backlinks = [], []
    outgoing = _references(thread)
    for other in threads.values():
        if other.id == thread_id:
            continue
        target = {"thread_id": other.id, "title": _text(other.title, 180), "revision": other.revision}
        if other.id in outgoing:
            links.append({**target, "kind": outgoing[other.id]})
        incoming = _references(other)
        if thread_id in incoming:
            backlinks.append({**target, "kind": incoming[thread_id]})

    duplicates = _duplicates(thread, summary["relevance"] + summary["extracted"], threads, nodes)
    result = {"format": "threaddesk.thread-insights.v1", "thread_id": thread_id,
              "title": _text(thread.title), "revision": thread.revision, "instruction": INSTRUCTION,
              "history": history[:_MAX_HISTORY], "links": links[:_MAX_ITEMS], "backlinks": backlinks[:_MAX_ITEMS],
              "duplicates": duplicates[:32], **summary}
    result["truncated"] |= (partial or len(history) > _MAX_HISTORY or len(duplicates) > 32
                            or max(len(links), len(backlinks)) > _MAX_ITEMS)
    reject_secrets(json.dumps(result, ensure_ascii=False))
    return result
