"""Thread head: every line is bound to an original entry or says it is not."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from threaddesk.core.models import WhiteboardEntry, new_thread
from threaddesk.services import thread_head

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def _entry(n: int, kind: str, days_ago: int, content: str = "x", **meta) -> WhiteboardEntry:
    return WhiteboardEntry(
        id=f"e{n}", thread_id="t1", actor="Claude", actor_type="claude",
        created_at=(NOW - timedelta(days=days_ago)).isoformat(), entry_type=kind,
        content=content, ordinal=n, metadata=meta,
    )


def test_three_lines_link_to_their_own_entries() -> None:
    thread = new_thread("Hardware")
    entries = [
        _entry(1, "decision", 3, "alt"), _entry(2, "decision", 2, "CoreMIDI gilt"),
        _entry(3, "result", 1, "Port läuft"), _entry(4, "note", 0, "Plan", next_step="Test am Gerät"),
    ]
    head = thread_head.build(thread, entries, NOW)
    lines = head["lines"]
    assert (lines["applies"]["text"], lines["applies"]["source"]["entry_id"]) == ("CoreMIDI gilt", "e2")
    assert lines["done"]["source"]["entry_id"] == "e3"
    assert (lines["next"]["text"], lines["next"]["source"]["entry_id"]) == ("Test am Gerät", "e4")
    assert lines["next"]["source"]["href"].endswith("#wb-e4")
    assert all(line["state"] == "confirmed" for line in lines.values())
    assert head["last_confirmed"]["source"]["entry_id"] == "e4"
    assert head["last_confirmed"]["date"] == "2026-12-19"


def test_old_or_absent_evidence_is_never_shown_as_fresh() -> None:
    thread = new_thread("Alt")
    head = thread_head.build(thread, [_entry(1, "decision", 40, "alte Regel")], NOW)
    assert head["lines"]["applies"]["state"] == "stale"
    assert head["lines"]["done"] == {"state": "missing", "text": None, "source": None}
    assert head["lines"]["next"]["state"] == "missing"
    assert head["last_confirmed"]["state"] == "stale"
    empty = thread_head.build(thread, [], NOW)
    assert empty["last_confirmed"] is None
    assert {l["state"] for l in empty["lines"].values()} == {"missing"}
