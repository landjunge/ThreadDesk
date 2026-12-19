"""Evidence-bound working state for the thread head.

Three lines answer: what applies, what is verifiably done, what is next. Each
line points at one original whiteboard entry. Nothing is inferred: a line
without a matching entry is ``missing``; one whose evidence is older than
``STALE_DAYS`` is ``stale``. "Last confirmed" is the newest evidence date.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from threaddesk.core.models import Thread, WhiteboardEntry
from threaddesk.services.whiteboard_lifecycle import effective_entries

STALE_DAYS = 14
_LINES = (
    ("applies", "decision"),
    ("done", "result"),
    ("next", None),
)


def _parse(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _source(thread: Thread, entry: WhiteboardEntry) -> dict[str, Any]:
    return {
        "entry_id": entry.id,
        "ordinal": entry.ordinal,
        "created_at": entry.created_at,
        "actor": entry.actor,
        "entry_type": entry.entry_type,
        "href": f"/?thread={thread.id}#wb-{entry.id}",
    }


def _pick(entries: list[WhiteboardEntry], key: str, kind: str | None):
    for entry in reversed(entries):
        if key == "next":
            step = entry.metadata.get("next_step")
            if isinstance(step, str) and step.strip():
                return entry, step.strip()
        elif entry.entry_type == kind and entry.content.strip():
            return entry, entry.content.strip()
    return None, None


def build(thread: Thread, raw_entries: list[WhiteboardEntry], now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    entries = sorted(effective_entries(raw_entries), key=lambda e: (e.ordinal, e.created_at, e.id))
    limit = now - timedelta(days=STALE_DAYS)
    lines: dict[str, dict[str, Any]] = {}
    newest: tuple[datetime, WhiteboardEntry] | None = None
    for key, kind in _LINES:
        entry, text = _pick(entries, key, kind)
        if entry is None:
            lines[key] = {"state": "missing", "text": None, "source": None}
            continue
        stamp = _parse(entry.created_at)
        state = "stale" if stamp is None or stamp < limit else "confirmed"
        lines[key] = {"state": state, "text": text[:400], "source": _source(thread, entry)}
        if stamp is not None and (newest is None or stamp > newest[0]):
            newest = (stamp, entry)
    last = None
    if newest is not None:
        last = {
            "date": newest[0].date().isoformat(),
            "state": "stale" if newest[0] < limit else "confirmed",
            "source": _source(thread, newest[1]),
        }
    return {"lines": lines, "last_confirmed": last, "stale_days": STALE_DAYS}
