"""Evidence-bound working state for the thread head.

Three lines answer: what applies, what is verifiably done, what is next. Every
line names the original whiteboard entries it rests on, with their real date.
Nothing is guessed and no age limit is invented:

* A decision is replaced only by an explicit reference (``REPLACE_KEYS``) that
  resolves to another entry of the same thread. A newer decision on another
  subject does not replace it.
* Related means: the entry carries no task, or the task of the shown working
  state. Several related, unreplaced decisions are shown as ambiguous with all
  their links; the newest is never chosen in their place.
* A result is the "last result evidence". It counts as done only with an
  explicit completion status (``COMPLETE``); a later related problem, an open
  status or listed open issues stand against it. Free text is never read.
* Any later related entry, notes included, marks a line as changed since. Such
  an entry is only a hint of newer activity: it replaces no decision, is no
  completion evidence and sets no next step. An explicit later confirmation
  (``CONFIRM_KEYS``) resets the date.
"""

from __future__ import annotations

from typing import Any

from threaddesk.core.models import Thread, WhiteboardEntry
from threaddesk.services.whiteboard_lifecycle import effective_entries

REPLACE_KEYS = frozenset({
    "supersedes", "supersedes_entry", "supersedes_entry_id", "supersedes_ordinals",
    "supersedes_conclusion_of", "supersedes_external_key", "corrects", "corrects_entry",
    "replaces",
})
REPLACED_BY_KEYS = frozenset({"superseded_by", "superseded_by_ordinal"})
CONFIRM_KEYS = frozenset({"confirms", "confirms_entry", "confirms_entry_id"})
NOT_FINISHED = frozenset({"unknown", "failed", "error", "blocked", "partial", "pending", "open"})
# "accepted" and "delivered" alone are no completion evidence.
COMPLETE = frozenset({"done", "completed", "verified"})
MAX_LINKS = 5


def _values(value: Any) -> list[Any]:
    items = value if isinstance(value, (list, tuple)) else [value]
    return [v for v in items if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip()]


def _resolve(entries: list[WhiteboardEntry], value: Any) -> list[WhiteboardEntry]:
    key = str(value).strip()
    ordinal = int(key) if key.isdigit() and len(key) < 9 else None
    return [
        e for e in entries
        if e.id == key or (e.external_key and e.external_key == key)
        or (ordinal is not None and e.ordinal == ordinal)
    ]


def _links(entries: list[WhiteboardEntry], keys: frozenset[str]) -> dict[str, set[str]]:
    """Map target entry id -> ids of entries that point at it with ``keys``."""
    found: dict[str, set[str]] = {}
    for entry in entries:
        for key, raw in entry.metadata.items():
            if key not in keys:
                continue
            for value in _values(raw):
                for target in _resolve(entries, value):
                    if target.id != entry.id:
                        found.setdefault(target.id, set()).add(entry.id)
    return found


def _replaced_map(entries: list[WhiteboardEntry]) -> dict[str, set[str]]:
    replaced = _links(entries, REPLACE_KEYS)
    for entry in entries:  # "X was superseded by Y": the pointer sits on X
        for key, raw in entry.metadata.items():
            if key in REPLACED_BY_KEYS:
                for value in _values(raw):
                    for by in _resolve(entries, value):
                        if by.id != entry.id:
                            replaced.setdefault(entry.id, set()).add(by.id)
    return replaced


def _source(thread: Thread, entry: WhiteboardEntry) -> dict[str, Any]:
    return {
        "entry_id": entry.id,
        "ordinal": entry.ordinal,
        "created_at": entry.created_at,
        "date": entry.created_at[:10],
        "actor": entry.actor,
        "entry_type": entry.entry_type,
        "href": f"/?thread={thread.id}#wb-{entry.id}",
    }


def build(thread: Thread, raw_entries: list[WhiteboardEntry], anchor_task: str | None = None) -> dict[str, Any]:
    entries = sorted(effective_entries(raw_entries), key=lambda e: (e.ordinal, e.created_at, e.id))
    by_id = {e.id: e for e in entries}
    replaced = _replaced_map(entries)
    confirmations = _links(entries, CONFIRM_KEYS)

    def related(e: WhiteboardEntry) -> bool:
        return anchor_task is None or e.task_id in (None, anchor_task)

    def valid(e: WhiteboardEntry) -> bool:
        return e.id not in replaced

    def src(items: list[WhiteboardEntry]) -> list[dict[str, Any]]:
        return [_source(thread, e) for e in items[:MAX_LINKS]]

    def line(state: str, evidence: list[WhiteboardEntry], text: str | None = None, **extra: Any) -> dict[str, Any]:
        return {"state": state, "text": text, "sources": src(evidence),
                "source": src(evidence)[0] if evidence else None, **extra}

    def confirmed_on(evidence: WhiteboardEntry) -> WhiteboardEntry:
        later = [by_id[i] for i in confirmations.get(evidence.id, ()) if i in by_id and by_id[i].ordinal >= evidence.ordinal]
        return max(later, key=lambda e: (e.ordinal, e.created_at), default=evidence)

    def checked(evidence: WhiteboardEntry, text: str, **extra: Any) -> dict[str, Any]:
        """Valid evidence: confirmed, or changed since with the newer entries named."""
        last = confirmed_on(evidence)
        newer = [e for e in entries if e.ordinal > last.ordinal and related(e)
                 and e.id not in confirmations.get(evidence.id, ())]
        out = line("changed" if newer else "confirmed", [evidence], text, **extra)
        out["confirmed_by"] = _source(thread, last)
        out["newer"] = {"count": len(newer), "latest": _source(thread, newer[-1])} if newer else None
        return out

    scoped = [e for e in entries if related(e)]

    # What applies: decisions only, never a guess among several.
    decisions = [e for e in scoped if e.entry_type == "decision" and e.content.strip()]
    standing = [e for e in decisions if valid(e)]
    if len(standing) == 1:
        applies = checked(standing[0], standing[0].content.strip()[:400])
    elif standing:
        applies = line("ambiguous", standing[::-1], count=len(standing))
    elif decisions:
        by = [by_id[i] for e in decisions for i in sorted(replaced.get(e.id, ())) if i in by_id]
        applies = line("replaced", (by or decisions)[::-1])
    else:
        applies = line("missing", [])

    # Verifiably done: the newest valid, related result, unless something stands against it.
    results = [e for e in scoped if e.entry_type == "result" and e.content.strip() and valid(e)]
    if results:
        top = results[-1]
        status = str(top.metadata.get("status", "")).strip().lower()
        issues = top.metadata.get("open_issues")
        open_issues = isinstance(issues, (list, tuple)) and any(str(i).strip() for i in issues)
        against = [e for e in scoped if e.ordinal > top.ordinal and e.entry_type == "problem" and valid(e)]
        if status in NOT_FINISHED or open_issues or against:
            done = line("contradicted", [top] + against[:MAX_LINKS - 1], top.content.strip()[:400],
                        reason="problem" if against else "status", completed=False)
        else:
            done = checked(top, top.content.strip()[:400], completed=status in COMPLETE)
    else:
        done = line("missing", [])

    # Next step: the newest valid, related next_step; later entries mark it as changed.
    steps = [e for e in scoped if valid(e) and isinstance(e.metadata.get("next_step"), str) and e.metadata["next_step"].strip()]
    nxt = checked(steps[-1], steps[-1].metadata["next_step"].strip()[:400]) if steps else line("missing", [])

    lines = {"applies": applies, "done": done, "next": nxt}
    proven = [line_["confirmed_by"] for line_ in lines.values() if line_["state"] in ("confirmed", "changed")]
    last = max(proven, key=lambda s: (s["created_at"], s["ordinal"]), default=None)
    return {"lines": lines, "last_confirmed": last}
