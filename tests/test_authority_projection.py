"""Map-shaped projection of an Authority snapshot (tool-family attach building block)."""

from __future__ import annotations

import json
from pathlib import Path

from threaddesk.core.authority_event import compute_event_hash
from threaddesk.graph import AuthorityGraph
from threaddesk.services.authority_projection import project_snapshot

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "docs" / "authority" / "fixtures" / "example-trace.json"


def _snapshot():
    graph = AuthorityGraph()
    graph.ingest_payload(json.loads(FIXTURE.read_text(encoding="utf-8")))
    return graph.snapshot()


def test_projection_returns_map_shaped_nodes_and_relations():
    result = project_snapshot(_snapshot())
    assert set(result) == {"nodes", "relations"}
    assert isinstance(result["nodes"], list) and result["nodes"]
    assert isinstance(result["relations"], list)
    # Every node carries the fields the map renderer reads.
    for node in result["nodes"]:
        assert set(node) >= {"id", "title", "kind", "status", "metadata"}
        assert isinstance(node["title"], str) and node["title"].strip()
        assert node["metadata"].get("source") == "authority"
    for relation in result["relations"]:
        assert set(relation) == {"id", "source_id", "target_id", "kind"}


def test_projection_preserves_semantic_edge_kinds():
    relations = project_snapshot(_snapshot())["relations"]
    kinds = {r["kind"] for r in relations}
    assert "belongs_to" in kinds  # workflow -> project
    assert "invoked" in kinds  # workflow -> agent
    # Delegation edge appears when the fixture contains a delegation.
    assert any(r["kind"] == "belongs_to" for r in relations)


def test_projection_marks_incident_nodes_as_blocked():
    graph = AuthorityGraph()
    graph.ingest_payload(json.loads(FIXTURE.read_text(encoding="utf-8")))
    freeze = {
        "schema_version": "1",
        "event_id": "ev-inc",
        "timestamp": "2026-09-21T12:00:00Z",
        "trace_id": "tr-x",
        "span_id": "s1",
        "source_tool": "agent-authority-lab",
        "event_type": "authority.freeze",
        "actor": {"agent_id": "planer"},
    }
    freeze["event_hash"] = compute_event_hash(freeze)
    graph.ingest([freeze])
    nodes = project_snapshot(graph.snapshot())["nodes"]
    incidents = [n for n in nodes if n["kind"] == "incident"]
    assert incidents
    assert all(n["status"] == "blocked" for n in incidents)


def test_projection_is_deterministic_and_traceable():
    a = project_snapshot(_snapshot())
    b = project_snapshot(_snapshot())
    assert a == b
    # Authority ids carry over so a caller can trace back to the source event.
    node_ids = {n["id"] for n in a["nodes"]}
    assert any(nid.startswith("agent:") for nid in node_ids)
    assert any(nid.startswith("project:") for nid in node_ids)