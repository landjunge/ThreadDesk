"""Thread head: every line is bound to original entries or says it is not."""

from __future__ import annotations

from threaddesk.core.models import WhiteboardEntry, new_thread
from threaddesk.services import thread_head


def _e(n: int, kind: str, content: str = "x", day: int = 1, task: str | None = None, **meta) -> WhiteboardEntry:
    return WhiteboardEntry(
        id=f"e{n}", thread_id="t1", actor="Claude", actor_type="claude",
        created_at=f"2026-{(day - 1) // 28 + 1:02d}-{(day - 1) % 28 + 1:02d}T10:00:00+00:00",
        entry_type=kind, content=content, ordinal=n, task_id=task, metadata=meta,
    )


def _head(entries, anchor=None):
    return thread_head.build(new_thread("T"), entries, anchor_task=anchor)["lines"]


def test_each_line_links_to_its_own_entry_and_real_date() -> None:
    lines = _head([_e(1, "decision", "CoreMIDI gilt", 3), _e(2, "result", "Port läuft", 4),
                   _e(3, "note", "Plan", 5, next_step="Test am Gerät")])
    assert (lines["applies"]["state"], lines["applies"]["source"]["entry_id"]) == ("changed", "e1")
    assert lines["done"]["source"]["entry_id"] == "e2" and lines["done"]["newer"]["count"] == 1
    assert lines["next"]["text"] == "Test am Gerät" and lines["next"]["source"]["href"].endswith("#wb-e3")
    assert lines["applies"]["source"]["date"] == "2026-01-03"


def test_no_age_limit_old_evidence_without_newer_entries_stays_confirmed_with_its_date() -> None:
    head = thread_head.build(new_thread("T"), [_e(1, "decision", "alt", 1)])
    assert head["lines"]["applies"]["state"] == "confirmed"
    assert head["last_confirmed"]["date"] == "2026-01-01"


def test_younger_unrelated_decision_does_not_replace_older_valid_one() -> None:
    entries = [_e(1, "decision", "Gilt für A", 1, task="A"), _e(2, "decision", "Gilt für B", 9, task="B"),
               _e(3, "note", "Schritt A", 10, task="A", next_step="A prüfen")]
    applies = _head(entries, anchor="A")["applies"]
    assert applies["source"]["entry_id"] == "e1" and applies["text"] == "Gilt für A"
    assert applies["newer"]["count"] == 1 and applies["newer"]["latest"]["entry_id"] == "e3"  # e2 is unrelated


def test_explicitly_replaced_decision_is_not_shown_as_applying() -> None:
    for meta in ({"supersedes_entry_id": "e1"}, {"supersedes": ["e1"]}, {"corrects": "e1"}, {"supersedes_ordinals": [1]}):
        lines = _head([_e(1, "decision", "alt", 1), _e(2, "decision", "neu", 2, **meta)])
        assert lines["applies"]["text"] == "neu" and lines["applies"]["source"]["entry_id"] == "e2", meta
    lines = _head([_e(1, "decision", "alt", 1, superseded_by_ordinal=2), _e(2, "decision", "neu", 2)])
    assert lines["applies"]["source"]["entry_id"] == "e2"


def test_only_replaced_decisions_show_replaced_with_links_to_the_replacements() -> None:
    lines = _head([_e(1, "decision", "alt", 1), _e(2, "problem", "ungültig", 2, supersedes_entry_id="e1")])
    applies = lines["applies"]
    assert applies["state"] == "replaced" and applies["text"] is None
    assert [s["entry_id"] for s in applies["sources"]] == ["e2"]


def test_several_unreplaced_decisions_are_ambiguous_and_never_pick_the_newest() -> None:
    applies = _head([_e(1, "decision", "eins", 1), _e(2, "decision", "zwei", 2)])["applies"]
    assert applies["state"] == "ambiguous" and applies["text"] is None and applies["count"] == 2
    assert {s["entry_id"] for s in applies["sources"]} == {"e1", "e2"}


def test_last_result_is_not_done_when_a_problem_followed_or_status_is_open() -> None:
    after = _head([_e(1, "result", "fertig", 1), _e(2, "problem", "kaputt", 2)])["done"]
    assert after["state"] == "contradicted" and after["reason"] == "problem"
    assert [s["entry_id"] for s in after["sources"]] == ["e1", "e2"]
    status = _head([_e(1, "result", "teilweise", 1, status="unknown")])["done"]
    assert status["state"] == "contradicted" and status["reason"] == "status"


def test_next_step_with_later_entry_is_changed_until_confirmed() -> None:
    base = [_e(1, "note", "Plan", 1, next_step="Gerät anschließen"), _e(2, "result", "Gerät angeschlossen", 2)]
    nxt = _head(base)["next"]
    assert nxt["state"] == "changed" and nxt["newer"]["count"] == 1 and nxt["newer"]["latest"]["entry_id"] == "e2"
    confirmed = _head(base + [_e(3, "note", "bleibt offen", 3, confirms_entry="e1")])["next"]
    assert confirmed["state"] == "confirmed" and confirmed["confirmed_by"]["entry_id"] == "e3"


def test_missing_evidence_is_stated_and_no_last_entry_is_used_as_substitute() -> None:
    head = thread_head.build(new_thread("T"), [_e(1, "note", "irgendwas", 1), _e(2, "progress", "weiter", 2)])
    assert {line["state"] for line in head["lines"].values()} == {"missing"}
    assert head["last_confirmed"] is None
    assert thread_head.build(new_thread("T"), [])["last_confirmed"] is None


def test_newer_note_only_hints_at_activity_and_changes_nothing_else() -> None:
    base = [_e(1, "decision", "CoreMIDI-Reihenfolge", 1), _e(2, "result", "Ui24R läuft", 2, status="done"),
            _e(3, "note", "Plan", 3, next_step="Gerät anschließen")]
    notes = [_e(4, "note", "CoreMIDI neu bewertet", 5), _e(5, "note", "Core Audio daneben", 6)]
    before, after = _head(base), _head(base + notes)
    for key in ("applies", "done", "next"):
        assert after[key]["text"] == before[key]["text"]
        assert after[key]["source"]["entry_id"] == before[key]["source"]["entry_id"]
        assert after[key]["state"] == "changed" and after[key]["newer"]["latest"]["entry_id"] == "e5"
    assert after["applies"]["newer"]["count"] == 4 and after["next"]["newer"]["count"] == 2
    assert after["next"]["newer"]["latest"]["href"].endswith("#wb-e5")


def test_result_is_only_called_done_with_an_explicit_completion_status() -> None:
    assert _head([_e(1, "result", "Fehler offen, Prüfung steht aus", 1)])["done"]["completed"] is False
    assert _head([_e(1, "result", "fertig", 1, status="done")])["done"]["completed"] is True
    assert _head([_e(1, "result", "fertig", 1, status="whatever")])["done"]["completed"] is False


def test_open_issues_or_open_status_never_show_a_result_as_finished() -> None:
    for meta in ({"open_issues": ["Pult-Wiedergabe"]}, {"status": "partial"}):
        done = _head([_e(1, "result", "fast", 1, **meta)])["done"]
        assert done["state"] == "contradicted" and done["completed"] is False, meta


def test_last_confirmed_keeps_the_real_evidence_date_when_lines_changed_since() -> None:
    head = thread_head.build(new_thread("T"), [_e(1, "decision", "gilt", 3), _e(2, "note", "später", 9)])
    assert head["lines"]["applies"]["state"] == "changed"
    assert head["last_confirmed"]["date"] == "2026-01-03" and head["last_confirmed"]["entry_id"] == "e1"


def test_accepted_or_delivered_alone_never_count_as_done() -> None:
    for status in ("accepted", "delivered"):
        done = _head([_e(1, "result", "übergeben", 1, status=status)])["done"]
        assert done["completed"] is False and done["state"] == "confirmed", status


def test_explicitly_evidenced_completion_is_still_shown_as_done() -> None:
    for status in ("done", "completed", "verified"):
        done = _head([_e(1, "result", "abgeschlossen", 1, status=status)])["done"]
        assert done["completed"] is True and done["state"] == "confirmed", status
