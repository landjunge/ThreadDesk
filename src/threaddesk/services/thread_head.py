"""Evidence-bound working state for the thread head.

Three lines answer: what applies, what is verifiably done, what is next. Every
line names the original whiteboard entries it rests on, with their real date.
Nothing is guessed and no age limit is invented:

* A decision is replaced only by an explicit reference (``REPLACE_KEYS``) that
  resolves to exactly one entry of the same thread. A newer decision on another
  subject does not replace it. A bare ordinal can belong to another board, so it
  resolves locally only with a stated ``reference_thread_id`` of this thread (or
  a ``{"thread_id": ..., "ordinal"|"entry_id": ...}`` reference). Anything not
  safely resolvable is never linked locally; the lines it could concern show it
  as unconfirmed.
* "Newer" follows the order of store and display: created_at, then ordinal. A
  later captured but older dated entry is not newer; with equal dates a missing
  or zero ordinal proves nothing.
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

from datetime import datetime, timezone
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


_EPOCH = datetime.min.replace(tzinfo=timezone.utc)


def _stamp(entry: WhiteboardEntry) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(entry.created_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _order(entry: WhiteboardEntry) -> tuple[datetime, int, str]:
    """Same order as store and display: created_at, then ordinal, then id."""
    return (_stamp(entry) or _EPOCH, entry.ordinal or 0, entry.id)


def _newer(a: WhiteboardEntry, b: WhiteboardEntry) -> bool:
    """True only when ``a`` is provably newer than ``b``.

    The capture order (ordinal) never overrides an older creation date. With
    equal dates the ordinals decide, but only when both are set (> 0).
    """
    sa, sb = _stamp(a), _stamp(b)
    if sa is None or sb is None:
        return False
    if sa != sb:
        return sa > sb
    return bool(a.ordinal and b.ordinal and a.ordinal > b.ordinal)


def _values(value: Any) -> list[Any]:
    items = value if isinstance(value, (list, tuple)) else [value]
    return [v for v in items if (isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip())
            or (isinstance(v, dict) and v)]


class _Index:
    """Resolve references to exactly one entry of this thread, or to none."""

    def __init__(self, thread: Thread, entries: list[WhiteboardEntry]) -> None:
        self.thread_id = thread.id
        self.by_id = {e.id: e for e in entries}
        self.by_key: dict[str, list[WhiteboardEntry]] = {}
        self.by_ordinal: dict[int, list[WhiteboardEntry]] = {}
        for e in entries:
            if e.external_key:
                self.by_key.setdefault(e.external_key, []).append(e)
            if e.ordinal:
                self.by_ordinal.setdefault(e.ordinal, []).append(e)

    def resolve(self, holder: WhiteboardEntry, raw: Any) -> WhiteboardEntry | None:
        scoped = holder.metadata.get("reference_thread_id") == self.thread_id
        if isinstance(raw, dict):
            if raw.get("thread_id") != self.thread_id:
                return None  # another board, or no board stated
            scoped = True
            raw = raw.get("entry_id") or raw.get("external_key") or raw.get("ordinal")
            if isinstance(raw, bool) or not isinstance(raw, (str, int)):
                return None
        key = str(raw).strip()
        if key in self.by_id:
            return self.by_id[key]
        if len(self.by_key.get(key, ())) == 1:
            return self.by_key[key][0]
        # A bare ordinal names an entry of *some* board: only a stated board of
        # this thread makes it safe to link locally.
        if scoped and key.isdigit() and len(key) < 9 and len(self.by_ordinal.get(int(key), ())) == 1:
            return self.by_ordinal[int(key)][0]
        return None


def _references(thread: Thread, entries: list[WhiteboardEntry]):
    """-> (replaced: target id -> replacer ids, confirmations: target id -> ids,
    unresolved: [(referencing entry, key)] for replacement references)."""
    index = _Index(thread, entries)
    replaced: dict[str, set[str]] = {}
    confirmations: dict[str, set[str]] = {}
    unresolved: list[tuple[WhiteboardEntry, str]] = []
    for entry in entries:
        for key, raw in entry.metadata.items():
            if key not in REPLACE_KEYS | REPLACED_BY_KEYS | CONFIRM_KEYS:
                continue
            for value in _values(raw):
                target = index.resolve(entry, value)
                if target is None:
                    if key not in CONFIRM_KEYS:
                        unresolved.append((entry, key))
                    continue
                if target.id == entry.id:
                    continue
                if key in CONFIRM_KEYS:
                    confirmations.setdefault(target.id, set()).add(entry.id)
                elif key in REPLACED_BY_KEYS:  # "X was superseded by Y": pointer sits on X
                    replaced.setdefault(entry.id, set()).add(target.id)
                else:
                    replaced.setdefault(target.id, set()).add(entry.id)
    return replaced, confirmations, unresolved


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
    entries = sorted(effective_entries(raw_entries), key=_order)
    by_id = {e.id: e for e in entries}
    replaced, confirmations, unresolved = _references(thread, entries)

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
        later = [by_id[i] for i in confirmations.get(evidence.id, ()) if i in by_id and not _newer(evidence, by_id[i])]
        return max(later, key=_order, default=evidence)

    def unverified(evidence: WhiteboardEntry) -> list[dict[str, Any]]:
        """Entries whose replacement reference is unresolvable and not older than the evidence."""
        holders = {e.id: e for e, _ in unresolved
                   if e.id != evidence.id and related(e) and not _newer(evidence, e)}
        return [_source(thread, e) for e in sorted(holders.values(), key=_order, reverse=True)[:MAX_LINKS]]

    def checked(evidence: WhiteboardEntry, text: str, **extra: Any) -> dict[str, Any]:
        """Valid evidence: confirmed, or changed since with the newer entries named."""
        last = confirmed_on(evidence)
        newer = [e for e in entries if _newer(e, last) and related(e)
                 and e.id not in confirmations.get(evidence.id, ())]
        out = line("changed" if newer else "confirmed", [evidence], text, unverified=unverified(evidence), **extra)
        out["confirmed_by"] = _source(thread, last)
        out["newer"] = {"count": len(newer), "latest": _source(thread, max(newer, key=_order))} if newer else None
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
        against = [e for e in scoped if _newer(e, top) and e.entry_type == "problem" and valid(e)]
        if status in NOT_FINISHED or open_issues or against:
            done = line("contradicted", [top] + against[:MAX_LINKS - 1], top.content.strip()[:400],
                        reason="problem" if against else "status", completed=False, unverified=unverified(top))
        else:
            done = checked(top, top.content.strip()[:400], completed=status in COMPLETE)
    else:
        done = line("missing", [])

    # Next step: the newest valid, related next_step; later entries mark it as changed.
    steps = [e for e in scoped if valid(e) and isinstance(e.metadata.get("next_step"), str) and e.metadata["next_step"].strip()]
    nxt = checked(steps[-1], steps[-1].metadata["next_step"].strip()[:400]) if steps else line("missing", [])

    lines = {"applies": applies, "done": done, "next": nxt}
    proven = [line_["confirmed_by"] for line_ in lines.values() if line_["state"] in ("confirmed", "changed")]
    last = max(proven, key=lambda s: _order(by_id[s["entry_id"]]), default=None)
    return {"lines": lines, "last_confirmed": last}
