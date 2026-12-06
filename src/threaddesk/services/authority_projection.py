"""Project an Authority snapshot into the knowledge-map node/relation shape.

This is the read-side building block that lets Agent Authority (and any other
tool-family source that emits Authority Envelope v1 events) be layered onto the
ThreadDesk map: every AuthNode/AuthEdge becomes a map node/relation with a
stable id, kind, title and status. Purely derived — no persistence, no writes,
no renderer. Existing map behaviour is untouched until a caller merges the
projected nodes/relations into its read model.
"""

from __future__ import annotations

from typing import Any


def _status(node_kind: str) -> str:
    # Incident nodes read as risk; everything else reads as active.
    return "blocked" if node_kind == "incident" else "active"


def _title(node) -> str:
    label = (node.label or "").strip()
    return label or node.id


def project_snapshot(snapshot) -> dict[str, list[dict[str, Any]]]:
    """Return map-shaped {nodes, relations} for a GraphSnapshot.

    Nodes keep the Authority graph id so a caller can trace back to the source
    event; relations keep their semantic kind (invoked, delegated_to,
    belongs_to, result_of, ...) which the map renders with its edge vocabulary.
    """
    nodes = [
        {
            "id": node.id,
            "title": _title(node),
            "kind": node.kind,
            "status": _status(node.kind),
            "metadata": {"source": "authority"},
        }
        for node in snapshot.nodes
    ]
    relations = [
        {
            "id": edge.id,
            "source_id": edge.source_id,
            "target_id": edge.target_id,
            "kind": edge.kind,
        }
        for edge in snapshot.edges
    ]
    return {"nodes": nodes, "relations": relations}