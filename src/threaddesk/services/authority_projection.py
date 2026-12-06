"""Project an Authority snapshot into the knowledge-map node/relation shape.

This is the read-side building block that lets Agent Authority (and any other
tool-family source that emits Authority Envelope v1 events) be layered onto the
ThreadDesk map: every AuthNode/AuthEdge becomes a map node/relation with a
stable id, kind, title and status. The projection can optionally be persisted
as a bounded workspace document (authority-projection.json) and merged into the
map read path (service.graph), so tool-family activity is visible in /map and
/map3d. No renderer, no event execution, no authority grants.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import tempfile
from typing import Any

from threaddesk.services.library_files.state import check_path

PROJECTION_FILENAME = "authority-projection.json"
MAX_PROJECTION_BYTES = 2 * 1024 * 1024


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


def _path(store) -> Path:
    return Path(store.workspace_path) / PROJECTION_FILENAME


def read_stored_projection(store) -> dict[str, list[dict[str, Any]]] | None:
    """Return the persisted projection, or None when absent/invalid."""
    path = _path(store)
    try:
        check_path(path)
        if path.stat().st_size > MAX_PROJECTION_BYTES:
            return None
        with open(path, "r", encoding="utf-8") as incoming:
            data = json.load(incoming)
    except (FileNotFoundError, OSError, ValueError):
        return None
    if (not isinstance(data, dict) or not isinstance(data.get("nodes"), list)
            or not isinstance(data.get("relations"), list)):
        return None
    return {"nodes": data["nodes"], "relations": data["relations"]}


def write_stored_projection(store, projection: dict[str, list[dict[str, Any]]]) -> int:
    """Persist the projection atomically (0600, fsynced replacement)."""
    payload = (json.dumps(projection, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()
    if len(payload) > MAX_PROJECTION_BYTES:
        raise ValueError("authority_projection_limit")
    root = Path(store.workspace_path)
    check_path(root, directory=True)
    path = _path(store)
    descriptor, temporary = tempfile.mkstemp(prefix="." + PROJECTION_FILENAME + "-", dir=root)
    try:
        with os.fdopen(descriptor, "wb") as outgoing:
            os.fchmod(outgoing.fileno(), 0o600)
            outgoing.write(payload)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        check_path(path)
        os.replace(temporary, path)
        if hasattr(os, "O_DIRECTORY"):
            directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return len(projection.get("nodes", [])), len(projection.get("relations", []))