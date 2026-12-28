"""Only synthetic local stores. No dispatch of extracted text, no source lookups."""
import json

import pytest

from test_knowledge_memory import record
from threaddesk.api.service import ThreadService
from threaddesk.core.errors import ManagementError
from threaddesk.services.knowledge_memory import reentry
from threaddesk.services.thread_insights import insight_actor, thread_insights
from threaddesk.services.thread_management import manage
from threaddesk.services.trash import TrashService
from threaddesk.services.whiteboard_lifecycle import WhiteboardService
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.sqlite_store import SQLiteStore


@pytest.fixture(params=[JsonStore, SQLiteStore], ids=["json", "sqlite"])
def svc(request, tmp_path):
    service = ThreadService(request.param(tmp_path))
    yield service
    if isinstance(service.store, SQLiteStore):
        service.store.connection.close()


def test_history_multi_write_replay_revision_and_rollback(svc, monkeypatch):
    t = svc.create("Zuvor", "Alter Stand")
    args = {"id": t.id, "expected_revision": t.revision, "action": "update", "operation_id": "edit",
            "data": {"title": "Jetzt", "description": "Neuer Stand", "status": "active"}}
    with insight_actor("http", "Alice"):
        manage(svc, args)
        assert manage(svc, args)["duplicate"]
    with pytest.raises(ManagementError):
        manage(svc, {**args, "operation_id": "stale"})
    result = thread_insights(svc, t.id)
    assert [(r["field"], r["old"], r["new"]) for r in result["history"]] == [
        ("status", "idea", "active"), ("description", "Alter Stand", "Neuer Stand"), ("title", "Zuvor", "Jetzt")]
    assert all(r["actor"] == "Alice" and r["source"] == "Transport · http" and r["at"] for r in result["history"])
    with insight_actor("mcp"):
        svc.set_note("Jetzt", t.id)
    last = thread_insights(svc, t.id)["history"][0]
    assert last["actor"] == "Unbekannt" and last["source"] == "Transport · mcp"
    before = svc.get(t.id).to_dict()
    def fail(*args, **kwargs):
        raise OSError("history write")
    with monkeypatch.context() as patch:
        patch.setattr(svc.store, "save_management_operation", fail)
        with pytest.raises(OSError):
            svc.set_note("Muss zurückrollen", t.id)
    assert svc.get(t.id).to_dict() == before
    assert thread_insights(svc, t.id)["history"][0] == last


def test_history_purge_and_long_diff(svc):
    t = svc.create("Purgetest")
    svc.set_note("gleich " * 120 + "Alter Text", t.id)
    svc.set_note("gleich " * 120 + "Neuer Text", t.id)
    last = thread_insights(svc, t.id)["history"][0]
    assert "Alter Text" in last["old"] and "Neuer Text" in last["new"]
    trash = TrashService(svc.store)
    entry = trash.move(kind="thread", object_id=t.id, operation_id="move",
                       expected_revision=svc.get(t.id).revision)["entry"]
    with pytest.raises(ManagementError):
        thread_insights(svc, t.id)
    plan = trash.purge_preview(entry["trash_id"])
    assert not plan["receipt_reduction"]["blockers"]
    trash.purge(trash_id=entry["trash_id"], generation=1, expected_revision=1,
                reference_digest=plan["reference_digest"], confirmation=plan["confirmation"], operation_id="purge")
    assert "Alter Text" not in json.dumps(svc.store.list_management_operations())


def test_extraction_never_promotes_or_executes_and_keeps_source(svc):
    t = svc.create("Plan", "Entscheidung: Blau wählen. Aufgabe: Test prüfen.\nQuelle: https://example.invalid/a")
    svc.set_note("Nächster Schritt: Nicht automatisch ausführen.\nBefunde\n1. Suche zu langsam", t.id)
    svc.create("Geheim", "Aufgabe: Andere Kundendaten")
    before = svc.get(t.id)
    data = reentry(svc, {"id": t.id})
    assert not data["decisions"] and not data["open_tasks"] and not data["saved"]
    rows = data["extracted"]
    assert {r["kind"] for r in rows} == {"decision", "task", "next_step", "source", "finding"}
    assert all(r["state"] == "unconfirmed" and r["source_revision"] == str(before.revision) for r in rows)
    assert any(r["source_ref"].endswith("notes:L1") for r in rows)
    assert "Andere Kundendaten" not in json.dumps(data)
    assert svc.get(t.id).to_dict() == before.to_dict() and not svc.list_nodes()
    assert not svc.store.list_issued_handoffs()
    packet = svc.issue_handoff({"id": t.id, "target": "codex", "operation_id": "handoff",
                                "expected_revision": before.revision})
    assert packet["context"]["compact_handoff"] == data["compact_handoff"]
    assert not packet["ran"] and not packet["sent"]


def test_duplicates_conflicts_historical_and_scope(svc):
    t = svc.create("Vergleich ohne Ausführung")
    sibling = svc.create("Vergleich ohne Ausführung")
    a = record(svc, t.id, "a", kind="decision", title="Budget: 10 Euro", status="confirmed")
    record(svc, t.id, "b", "supersede", title="Budget: 15 Euro", node_id=a["node_id"],
           expected_node_revision=a["node"]["revision"])
    record(svc, t.id, "c", kind="decision", title="Budget: 20 Euro", status="confirmed")
    record(svc, t.id, "d", kind="task", title="Lokale Suche und Treffer prüfen")
    record(svc, sibling.id, "e", kind="task", title="Lokale Suche und Treffer morgen prüfen")
    record(svc, sibling.id, "f", kind="task", title="Lokale Suche und Treffer nicht prüfen")
    value = thread_insights(svc, t.id)
    states = {r["text"]: r["state"] for r in value["relevance"]}
    assert states["Budget: 10 Euro"] == "historical"
    assert states["Budget: 15 Euro"] == states["Budget: 20 Euro"] == "conflicting"
    assert states["Lokale Suche und Treffer prüfen"] == "current"
    assert len(value["conflicts"]) == 1
    assert len(value["duplicates"]) == 2
    assert all(row["thread_id"] == sibling.id for row in value["duplicates"])
    assert all(row["source_ref"] and row["other_ref"] for row in value["duplicates"])
    assert "10 Euro" not in value["handoff"]["text"] and "morgen" not in value["handoff"]["text"]
    assert "Widerspruch" in value["handoff"]["text"]
    assert any(r["field"] == "decision" and "10 Euro" in r["old"] for r in value["history"])


def test_backlinks_explicit_mentions_and_visibility(svc):
    t = svc.create("Ziel")
    related = svc.create("Quelle", f"Siehe {t.id} und {t.id}")
    other = svc.create("Drittes", f"ID x{t.id}y ist kein Verweis")
    manage(svc, {"id": related.id, "action": "organize", "expected_revision": related.revision,
                 "operation_id": "org", "data": {"parent_thread_id": t.id, "related_thread_ids": [other.id]}})
    svc.set_note(f"Thread {other.id}", t.id)
    result = thread_insights(svc, t.id)
    assert [(r["thread_id"], r["kind"]) for r in result["backlinks"]] == [(related.id, "parent")]
    assert [(r["thread_id"], r["kind"]) for r in result["links"]] == [(other.id, "mention")]
    assert any(r["kind"] == "related" for r in thread_insights(svc, other.id)["backlinks"])
    TrashService(svc.store).move(kind="thread", object_id=related.id,
                                 operation_id="trash", expected_revision=svc.get(related.id).revision)
    assert not thread_insights(svc, t.id)["backlinks"]


def test_whiteboard_edit_keeps_actor_and_excludes_expired_without_write(svc):
    t = svc.create("Belege")
    old = svc.append_whiteboard(t.id, actor="Alice", actor_type="human", entry_type="task", content="Alt")
    WhiteboardService(svc).edit(t.id, entry_id=old["entry"]["id"], content="Jetzt korrekt", actor="Bob")
    svc.append_whiteboard(t.id, actor="Alice", actor_type="human", entry_type="decision", content="Abgelaufen",
                          expires_at="2000-01-01T00:00:00Z")
    before = svc.get(t.id).revision
    result = thread_insights(svc, t.id)
    change = result["history"][0]
    assert (change["actor"], change["old"], change["new"]) == ("Bob", "Alt", "Jetzt korrekt")
    assert "Abgelaufen" not in json.dumps(result)
    assert "Jetzt korrekt" in result["handoff"]["text"] and "Alt" not in result["handoff"]["text"]
    assert svc.get(t.id).revision == before


def test_budget_utf8_and_validation(svc):
    t = svc.create("Übernahme")
    svc.set_note("\n".join(f"Aufgabe: Test {i} " + "🧭" * 100 for i in range(90)), t.id)
    value = thread_insights(svc, t.id)
    compact = value["handoff"]
    assert compact["bytes"] == len(compact["text"].encode()) <= compact["max_bytes"]
    assert compact["truncated"] and value["truncated"] and compact["included"] > 0
    with pytest.raises(ManagementError):
        thread_insights(svc, "../other")


def test_command_prose_and_original_sources(svc):
    from threaddesk.services.commands import CommandApplication
    t = svc.create("Entwurf", "Wir haben entschieden, die Daten lokal zu halten. Als Nächstes folgt der Test."
                   "\nVERBESSERUNGEN (Vorschläge)\nA. Suche prüfen\nB. Navigation prüfen")
    app = CommandApplication(svc, transport="http")
    response = app.call({"version": 1, "workspace_id": app.workspace_id, "command": "thread.insights",
                         "arguments": {"thread_id": t.id}}, read_only=True)
    data = response["result"]
    assert [row["kind"] for row in data["extracted"]] == ["decision", "next_step", "task", "task"]
    assert data == thread_insights(svc, t.id)
    assert svc.get(t.id).revision == t.revision


def test_private_history_is_not_an_operation(svc):
    from threaddesk.services.thread_management import operation_status
    from threaddesk.services.thread_insights import _key
    from threaddesk.core.errors import ManagementError
    t = svc.create("private")
    with pytest.raises(ManagementError):
        operation_status(svc, {"operation_id": _key(t.id)})


def test_userinfo_not_retained_in_history():
    from threaddesk.services.thread_insights import _excerpt, _text
    text = "Aufgabe: https://alice:private@example.invalid"
    assert _text(text) == _excerpt(text, 20) == "[geschützt]"
