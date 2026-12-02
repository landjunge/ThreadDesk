"""Metadata-only reads for ThreadDesk's marked Family collections."""

import json
from hashlib import sha256
from urllib.parse import quote

from threaddesk.core.errors import ManagementError, NotFound
from threaddesk.core.models import FAMILY_SLOTS
from threaddesk.services.commands.model import CommandSpec
from threaddesk.services.commands.schemas import ID, PAGE, choice, obj, page
from threaddesk.services.library_import import LibraryImporter
from threaddesk.services.thread_management import organization
from threaddesk.services.whiteboard_lifecycle import PREFIX, WhiteboardService

_SNAPSHOT = {"type": "string", "pattern": "^[a-f0-9]{64}$"}


def specifications():
    yield CommandSpec(
        "family.workspace.list", "family", "List marked ThreadDesk threads and boards in one collection.",
        obj({"slot": choice(*FAMILY_SLOTS), "snapshot": _SNAPSHOT, **PAGE}, ("slot",)), marked_threads,
        scope="workspace.read",
    )
    yield CommandSpec(
        "family.links.list", "family", "List one exact ThreadDesk object's readable dependencies and links.",
        obj({"kind": choice("thread", "node", "file"), "id": ID, "snapshot": _SNAPSHOT, **PAGE},
            ("kind", "id")), links,
        scope="workspace.read",
    )


def _thread_row(thread, boards, *, board=None):
    if board is None:
        board = boards.exists(thread)
    thread_id = quote(thread.id, safe="")
    return {
        "id": thread.id,
        "kind": "thread",
        "title": thread.title,
        "status": thread.status,
        "revision": thread.revision,
        "slots": list(thread.family_slots),
        "board": board,
        "source_path": "/?thread=" + thread_id + ("#notes" if board else ""),
    }


def marked_threads(service, arguments):
    boards = WhiteboardService(service)
    threads = sorted(
        (thread for thread in service.list() if arguments["slot"] in thread.family_slots),
        key=lambda thread: (thread.title.casefold(), thread.id),
    )
    return _snapshot_page([_thread_row(thread, boards) for thread in threads], arguments)


def _snapshot_page(rows, arguments):
    fingerprint = sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if arguments.get("snapshot", fingerprint) != fingerprint:
        raise ManagementError("revision_conflict", "Family view changed. Reload the first page.")
    return {**page(rows, arguments), "snapshot": fingerprint}


def links(service, arguments):
    # Read the same non-archived threads and admitted graph used by ThreadDesk.
    # Existing permissions are checked before this projection runs.
    threads = {thread.id: thread for thread in service.list()}
    if arguments["kind"] == "thread" and arguments["id"] not in threads:
        raise NotFound("Thread not found")
    boards = WhiteboardService(service)
    graph = service.graph()
    nodes = {}
    identities = {}
    board_ids = set()
    for node in graph["nodes"]:
        metadata = node["metadata"]
        thread_id = metadata.get("thread_id")
        if node["kind"] == "whiteboard" and node["source"] == "threaddesk.whiteboard":
            if isinstance(thread_id, str) and node["id"] == PREFIX + thread_id and thread_id in threads:
                identities[node["id"]] = ("thread", thread_id)
                board_ids.add(thread_id)
            continue
        # A known thread's inactive or missing lifecycle hides its attachments.
        if isinstance(thread_id, str) and thread_id not in threads:
            continue
        record = metadata.get("library_record_id")
        is_file = isinstance(record, str) and record == node["id"]
        key = ("file" if is_file else "node", node["id"])
        identities[node["id"]] = key
        nodes[key] = node

    # File originals belong to the library. Include confirmed records even when
    # their optional graph projection has not been materialized yet.
    attachments = {}
    for record in LibraryImporter(service.store)._read_records():
        if record.get("status") != "stored" or record.get("trashed") or record.get("thread_id") not in threads:
            continue
        key = ("file", record["id"])
        attachments[key] = record
        nodes[key] = {
            "kind": "document", "title": record["filename"], "status": "stored",
            "revision": record.get("revision"), "metadata": {"thread_id": record["thread_id"]},
        }
    nodes = {key: value for key, value in nodes.items() if key[0] != "file" or key in attachments}
    identities = {
        identity: key for identity, key in identities.items() if key[0] != "file" or key in attachments
    }

    source = (arguments["kind"], arguments["id"])
    if source[0] in {"node", "file"} and source not in nodes:
        raise NotFound("Graph node not found")

    connected = set()

    def add_edge(kind, left, right):
        if not left or not right or left == right:
            return
        if source == left:
            connected.add((kind, "outgoing", right))
        if source == right:
            connected.add((kind, "incoming", left))

    for relation in graph["relations"]:
        if relation["source"] == "threaddesk.organization":
            # The typed owning-thread links below already cover the declared
            # organization. Do not equate guessed IDs from prose with links.
            continue
        add_edge(relation["kind"], identities.get(relation["source_id"]), identities.get(relation["target_id"]))

    for thread in threads.values():
        key = ("thread", thread.id)
        org = organization(thread)
        parent = org["parent_thread_id"]
        if isinstance(parent, str) and parent in threads:
            add_edge("contains", ("thread", parent), key)
        for related in org["related_thread_ids"]:
            if isinstance(related, str) and related in threads:
                add_edge("related_to", key, ("thread", related))
        project = org["project_id"]
        if isinstance(project, str) and ("node", project) in nodes:
            add_edge("contains", ("node", project), key)

    for key, node in nodes.items():
        thread_id = node["metadata"].get("thread_id")
        if isinstance(thread_id, str) and thread_id in threads:
            add_edge("contains", ("thread", thread_id), key)

    for key, record in attachments.items():
        node_ids = set(record.get("node_ids") or ())
        if record.get("node_id"):
            node_ids.add(record["node_id"])
        for node_id in node_ids:
            add_edge("contains", identities.get(node_id), key)

    def target(key):
        kind, identity = key
        if kind == "thread":
            return _thread_row(threads[identity], boards, board=identity in board_ids)
        node = nodes[key]
        result = {
            "id": identity, "kind": kind, "node_kind": node["kind"],
            "title": node["title"], "status": node["status"], "revision": node["revision"],
        }
        if kind == "file":
            result["source_path"] = "/library/files/" + quote(identity, safe="")
        return result

    rows = [{"relation": kind, "direction": direction, "target": target(key)}
            for kind, direction, key in connected]
    rows.sort(key=lambda row: (row["target"]["title"].casefold(), row["target"]["kind"],
                               row["target"]["id"], row["relation"], row["direction"]))
    return _snapshot_page(rows, arguments)
