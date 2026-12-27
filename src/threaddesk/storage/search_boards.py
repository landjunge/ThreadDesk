"""Bounded current-board projection for SQLite workspaces, without a JSON mirror."""
from __future__ import annotations

import json
from time import monotonic

from threaddesk.core.models import WhiteboardEntry
from threaddesk.core.search import CALL_BYTES, CANDIDATES, RECORD_BYTES, SearchError
from threaddesk.storage.entry_index import EntryIndex


def sqlite_entries(adapter, query, limit, cursor, thread_id, include_archived):
    db = adapter._reader()
    try:
        index, skip = json.loads(cursor) if cursor else (0, 0)
        if any(type(n) is not int or not 0 <= n <= 2**31 for n in (index, skip)):
            raise ValueError
    except (ValueError, TypeError):
        raise SearchError("cursor_expired") from None
    where = " WHERE thread_id=?" if thread_id else ""
    params = (thread_id,) if thread_id else ()
    table = " FROM whiteboard_entries" + where
    total = db.execute("SELECT COUNT(DISTINCT thread_id)" + table, params).fetchone()[0]
    boards = db.execute("SELECT DISTINCT thread_id" + table + " ORDER BY thread_id LIMIT ? OFFSET ?",
                        (*params, CANDIDATES, index)).fetchall()
    terms = [term.casefold() for term in query.split()]
    deadline = monotonic() + 0.75
    used, rows, reasons = 0, [], set()
    for (board,) in boards:
        if len(rows) == limit or monotonic() > deadline:
            break
        count, size, largest = db.execute(
            "SELECT count(*),sum(length(CAST(payload AS BLOB))),max(length(CAST(payload AS BLOB)))"
            " FROM whiteboard_entries WHERE thread_id=?", (board,)).fetchone()
        if size > CALL_BYTES or largest > RECORD_BYTES:
            reasons.add("source_unreadable_or_over_limit")
            index, skip = index + 1, 0
            continue
        if used + size > CALL_BYTES:
            break
        used += size
        if board in adapter.hidden:
            index, skip = index + 1, 0
            continue
        doc = adapter.read(board)
        if not include_archived and doc.status == "archived":
            index, skip = index + 1, 0
            continue
        entries = {}
        for key, raw in db.execute(
                "SELECT id,payload FROM whiteboard_entries WHERE thread_id=? ORDER BY created_at DESC,id DESC",
                (board,)):
            entry = WhiteboardEntry.from_dict(json.loads(raw))
            if key != entry.id or board != entry.thread_id:
                raise SearchError("source_identity_mismatch")
            entries[key] = entry
        versions = EntryIndex._versions(entries)
        for pos, entry in enumerate(entries.values()):
            if pos < skip:
                continue
            if len(rows) == limit:
                break
            skip += 1
            version = versions.get(entry.id)
            if version and version[-1] != "current":
                continue
            folded = entry.content.casefold()
            if not all(term in folded for term in terms):
                continue
            original = entries[version[0]] if version else entry
            start = max(0, folded.index(terms[0]) - 60)
            rows.append(dict(thread_id=board, entry_id=original.id, ordinal=original.ordinal,
                             field="content", actor=original.actor, entry_type=original.entry_type,
                             created_at=original.created_at, title=doc.title[:240],
                             snippet=entry.content[start:start + 240]))
        if skip == count:
            index, skip = index + 1, 0
    more = index < total
    return dict(hits=rows, mode="sqlite_scan", complete=not more and not reasons,
                reasons=sorted(reasons), next_cursor=json.dumps([index, skip]) if more else None,
                coverage=dict(scanned_boards=index, total_boards=total,
                              may_be_incomplete=more or bool(reasons)))
