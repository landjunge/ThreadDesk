from test_project_start import svc as project_fixture

from threaddesk.services.project_map import project_map
from threaddesk.services.project_start import start

svc = project_fixture


def test_project_map_records_no_activity_and_shows_dependencies(svc):
    with svc.store.transaction():
        result = start(svc, dict(idea="Nordlicht", source_ref="spec", source_revision="4",
                                 plan={"goals":["Keine Dubletten"], "next_steps":["Sichten","Umsetzen"]}))
    tasks = [n for n in svc.list_nodes() if n.kind == "task"]
    svc.connect(tasks[1].id, tasks[0].id, "depends_on", source="workflow")
    events = svc.list_graph_events()
    view = project_map(svc, project_id=result["project_id"])
    assert {"project","thread","task","decision"} <= {n["kind"] for n in view["nodes"]}
    assert dict(kind="depends_on",source_id=tasks[1].id,target_id=tasks[0].id) in view["relations"]
    assert svc.list_graph_events() == events
    assert len(project_map(svc, query="Umsetzen", kind="task")["nodes"]) == 1
    assert project_map(svc, focus="unknown")["nodes"] == []


def test_evidence_keeps_source_without_accepting_prose(svc):
    t = svc.create("Inbox", "Aufgabe: Licht prüfen\nEntscheidung: Blau verwenden")
    svc.create("Other", "Aufgabe: TestSecret")
    rows = project_map(svc, focus=t.id)["nodes"]
    assert len(rows) == 3
    for row in rows:
        assert row["metadata"]["thread_id"] == t.id
        if row["kind"] != "thread":
            assert row["status"] == "unverified"
            assert t.id in row["details"]
    assert not svc.list_nodes()
