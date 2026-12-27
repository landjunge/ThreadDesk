from __future__ import annotations

import json

from threaddesk.core.errors import GateBlocked, InvalidState, ManagementError, NotFound
from threaddesk.core.events import EventBus
from threaddesk.core.models import (
    NODE_KINDS,
    NODE_STATUSES,
    NODE_TRANSITIONS,
    RELATION_KINDS,
    STATUSES,
    VISIBILITIES,
    GraphEvent,
    KnowledgeNode,
    Relation,
    Snapshot,
    Thread,
    ThreadContext,
    new_id,
    new_thread,
    now_iso,
)
from threaddesk.core.secrets import reject_secrets
from threaddesk.services.dashboard import build as build_dashboard
from threaddesk.services.dashboard import render_html as render_dashboard_html
from threaddesk.services.dashboard import render_text as render_dashboard_text
from threaddesk.services.gnom_bridge import build_packet as build_gnom_packet
from threaddesk.services.gnom_bridge import validate_packet as validate_gnom_packet
from threaddesk.services.gnom_bridge import chat_body as gnom_chat_body
from threaddesk.services.gnom_bridge import command_for as gnom_command
from threaddesk.services.grok_bridge import build_packet as build_grok_packet
from threaddesk.services.grok_bridge import command_for as grok_command
from threaddesk.services.knowledge import KnowledgeReader
from threaddesk.services.prompt_generator import generate as generate_prompt
from threaddesk.services.threads import ThreadReader
from threaddesk.services.tollgate import LocalGate
from threaddesk.services import whiteboard as whiteboard_log
from threaddesk.services.actors import ActorRegistry
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.protocols import Store


class ThreadService:
    def __init__(self, store: Store | None = None, bus: EventBus | None = None) -> None:
        if store is None:
            from threaddesk.storage.portable_backup import base_root, selected_profile
            from threaddesk.storage.sqlite_store import SQLiteStore
            import os
            root, backend = selected_profile(base_root())
            store = SQLiteStore(root) if (backend or os.environ.get("THREADDESK_STORAGE")) == "sqlite" else JsonStore(root)
        self.store = store
        self.bus = bus or EventBus()
        self.threads = ThreadReader(self.store)
        self.knowledge = KnowledgeReader(self.store)

    def create(self, title: str, description: str = "", *, activate: bool = True) -> Thread:
        title = reject_secrets(title).strip()
        description = reject_secrets(description)
        if not title:
            raise InvalidState("Titel fehlt.")
        thread = new_thread(title, description)
        self.store.save_thread(thread)
        if activate:
            self.store.set_current_id(thread.id)
        self.bus.emit("thread.created", {"id": thread.id})
        if activate:
            self.bus.emit("thread.switched", {"id": thread.id})
        return thread

    def create_node(
        self,
        kind: str,
        title: str,
        *,
        status: str = "idea",
        details: str = "",
        source: str = "local",
        visibility: str = "private",
        metadata: dict | None = None,
    ) -> KnowledgeNode:
        kind = kind.strip().lower()
        status = status.strip().lower()
        title = reject_secrets(title).strip()
        details = reject_secrets(details).strip()
        source = reject_secrets(source).strip()
        visibility = visibility.strip().lower()
        metadata = dict(metadata or {})
        reject_secrets(json.dumps(metadata, ensure_ascii=False))
        if kind == "whiteboard":
            raise InvalidState("Whiteboards über whiteboard.create anlegen; Graphknoten sind abgeleitete Ansichten.")
        if kind not in NODE_KINDS:
            raise InvalidState(f"Knotentyp muss einer von {', '.join(NODE_KINDS)} sein.")
        if status not in NODE_STATUSES:
            raise InvalidState(f"Knotenstatus muss einer von {', '.join(NODE_STATUSES)} sein.")
        if not title:
            raise InvalidState("Titel fehlt.")
        if not source:
            raise InvalidState("Herkunft fehlt.")
        if visibility not in VISIBILITIES:
            raise InvalidState(
                f"Sichtbarkeit muss einer von {', '.join(VISIBILITIES)} sein."
            )
        ts = now_iso()
        node = KnowledgeNode(
            id=new_id(),
            kind=kind,
            title=title,
            status=status,
            details=details,
            created_at=ts,
            updated_at=ts,
            revision=1,
            source=source,
            visibility=visibility,
            metadata=metadata,
        )
        self.store.save_node(node)
        self._record_graph_event("node.created", node.id, node.kind, node.revision)
        self.bus.emit("node.created", {"id": node.id, "kind": node.kind})
        return node

    def get_node(self, node_id: str) -> KnowledgeNode:
        try:
            return self.knowledge.get_node(node_id)
        except NotFound:
            if not node_id.startswith("wb-"):
                raise
        from threaddesk.services.whiteboard_lifecycle import WhiteboardService
        return WhiteboardService(self).graph_node(node_id)

    def list_nodes(self) -> list[KnowledgeNode]:
        return self.knowledge.list_nodes()

    def list_graph_events(self) -> list[GraphEvent]:
        return self.knowledge.list_events()

    def allowed_node_transitions(self, node_id: str) -> tuple[str, ...]:
        try:
            node = self.store.get_node(node_id)
        except NotFound:
            self.get_node(node_id)
            return ()
        allowed = NODE_TRANSITIONS.get(node.kind, {}).get(node.status, ())
        return tuple(target for target in allowed if self._order_allows(node, target))

    @staticmethod
    def _order_allows(node: KnowledgeNode, target: str) -> bool:
        if node.kind != "task" or node.metadata.get("order") is None:
            return True
        from threaddesk.services.workflow_actions import allow_transition

        return allow_transition(node, target)

    def _record_graph_event(
        self,
        name: str,
        entity_id: str,
        entity_type: str,
        revision: int,
        payload: dict | None = None,
    ) -> GraphEvent:
        event = GraphEvent(
            id=new_id(),
            name=name,
            entity_id=entity_id,
            entity_type=entity_type,
            revision=revision,
            occurred_at=now_iso(),
            payload=dict(payload or {}),
        )
        self.store.append_graph_event(event)
        return event

    def transition_node(
        self, node_id: str, status: str, *, expected_revision: int
    ) -> KnowledgeNode:
        node = self.store.get_node(node_id)
        status = status.strip().lower()
        transitions = NODE_TRANSITIONS.get(node.kind)
        if transitions is None:
            raise InvalidState(
                f"Statuswechsel für Knotentyp {node.kind} wird noch nicht unterstützt."
            )
        if node.revision != expected_revision:
            raise InvalidState(
                f"Veraltete Revision: erwartet {expected_revision}, aktuell {node.revision}."
            )
        allowed = transitions.get(node.status, ())
        if status not in allowed:
            choices = ", ".join(allowed) if allowed else "keiner"
            raise InvalidState(
                f"Ungültiger Statuswechsel: {node.kind} {node.status} → {status}; "
                f"erlaubt: {choices}."
            )
        if not self._order_allows(node, status):
            raise InvalidState(
                "Auftragsrückmeldung und Abnahme erfordern workflow.apply."
            )
        previous_status = node.status
        node.status = status
        node.revision += 1
        node.updated_at = now_iso()
        self.store.save_node(node)
        self._record_graph_event(
            "node.transitioned",
            node.id,
            node.kind,
            node.revision,
            {"from": previous_status, "to": node.status},
        )
        self.bus.emit(
            "node.transitioned",
            {"id": node.id, "status": node.status, "revision": node.revision},
        )
        return node

    def connect(
        self,
        source_id: str,
        target_id: str,
        kind: str,
        *,
        source: str = "local",
        metadata: dict | None = None,
    ) -> Relation:
        kind = kind.strip().lower()
        source = reject_secrets(source).strip()
        metadata = dict(metadata or {})
        reject_secrets(json.dumps(metadata, ensure_ascii=False))
        if kind not in RELATION_KINDS:
            raise InvalidState(
                f"Verbindungstyp muss einer von {', '.join(RELATION_KINDS)} sein."
            )
        if not source:
            raise InvalidState("Herkunft fehlt.")
        self.store.get_node(source_id)
        self.store.get_node(target_id)
        if kind == "depends_on" and self._creates_dependency_cycle(
            source_id, target_id
        ):
            raise InvalidState("Abhängigkeitszyklus erkannt; Verbindung nicht gespeichert.")
        relation = Relation(
            id=new_id(),
            source_id=source_id,
            target_id=target_id,
            kind=kind,
            created_at=now_iso(),
            revision=1,
            source=source,
            metadata=metadata,
        )
        self.store.save_relation(relation)
        self._record_graph_event(
            "relation.created", relation.id, "relation", relation.revision
        )
        self.bus.emit(
            "relation.created",
            {"id": relation.id, "source_id": source_id, "target_id": target_id},
        )
        return relation

    def _creates_dependency_cycle(self, source_id: str, target_id: str) -> bool:
        if source_id == target_id:
            return True
        outgoing: dict[str, set[str]] = {}
        for relation in self.store.list_relations():
            if relation.kind == "depends_on":
                outgoing.setdefault(relation.source_id, set()).add(
                    relation.target_id
                )
        pending = [target_id]
        visited: set[str] = set()
        while pending:
            current = pending.pop()
            if current == source_id:
                return True
            if current in visited:
                continue
            visited.add(current)
            pending.extend(outgoing.get(current, ()))
        return False

    def list_relations(self) -> list[Relation]:
        return self.knowledge.list_relations()

    def relations_for(self, node_id: str) -> list[Relation]:
        try:
            self.store.get_node(node_id)
        except NotFound:
            self.get_node(node_id)
            graph = self.graph()
            return [Relation.from_dict(row) for row in graph["relations"]
                    if node_id in (row["source_id"], row["target_id"])]
        return [
            relation
            for relation in self.store.list_relations()
            if node_id in (relation.source_id, relation.target_id)
        ]

    def graph(self, *, kind: str | None = None, status: str | None = None) -> dict:
        """Return map data without changing local state."""
        kind = kind.strip().lower() if kind else None
        status = status.strip().lower() if status else None
        if kind and kind not in NODE_KINDS:
            raise InvalidState(f"Unbekannter Knotentyp: {kind}")
        if status and status not in NODE_STATUSES:
            raise InvalidState(f"Unbekannter Knotenstatus: {status}")
        nodes = [
            node
            for node in self.store.list_nodes()
            if (not kind or node.kind == kind) and (not status or node.status == status)
        ]
        from threaddesk.services.whiteboard_lifecycle import WhiteboardService
        boards = WhiteboardService(self)
        nodes.extend(node for node in boards.graph_nodes()
                     if (not kind or node.kind == kind) and (not status or node.status == status))
        from threaddesk.services.library_links import visible_library_nodes, library_relations
        nodes = visible_library_nodes(self.store, nodes)
        node_ids = {node.id for node in nodes}
        relations = [
            relation
            for relation in self.store.list_relations()
            if relation.source_id in node_ids and relation.target_id in node_ids
        ]
        relations.extend(library_relations(self.store, nodes))
        relations.extend(boards.graph_relations(nodes))
        relations.extend(boards.organization_relations(nodes))
        # Tool-family attach: merge the persisted authority projection so
        # agent-authority/other-tool nodes appear in the map read path
        # (/map and /map3d both consume this graph).
        from threaddesk.services.authority_projection import read_stored_projection
        stored = read_stored_projection(self.store)
        final_nodes = [node.to_dict() for node in nodes]
        final_relations = [relation.to_dict() for relation in relations]
        if stored:
            existing_ids = {item["id"] for item in final_nodes}
            for item in stored["nodes"]:
                if item["id"] in existing_ids:
                    continue
                if kind and item.get("kind") != kind:
                    continue
                if status and item.get("status") != status:
                    continue
                final_nodes.append(item)
                existing_ids.add(item["id"])
            present = {item["id"] for item in final_nodes}
            for item in stored["relations"]:
                if item["source_id"] in present and item["target_id"] in present:
                    final_relations.append(item)
        return {
            "schema": "threaddesk.graph.v1",
            "nodes": final_nodes,
            "relations": final_relations,
            "counts": {"nodes": len(final_nodes), "relations": len(final_relations)},
            "filters": {"kind": kind, "status": status},
        }

    def list(self, include_archived: bool = False) -> list[Thread]:
        return self.threads.list(include_archived=include_archived)

    def get(self, key: str) -> Thread:
        return self.store.get_thread(self._resolve(key))

    def current(self) -> Thread | None:
        return self.threads.current()

    def switch(self, key: str) -> Thread:
        thread = self.get(key)
        self.store.set_current_id(thread.id)
        self.bus.emit("thread.switched", {"id": thread.id})
        return thread

    def rename(self, key: str, title: str) -> Thread:
        title = reject_secrets(title).strip()
        if not title:
            raise InvalidState("Titel fehlt.")
        thread = self.get(key)
        thread.title = title
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.renamed", {"id": thread.id})
        return thread

    def _target(self, key: str | None = None) -> Thread:
        thread = self.get(key) if key else self.current()
        if thread is None:
            raise InvalidState("Kein aktiver Thread. td switch <id>")
        return thread

    def set_note(self, text: str, key: str | None = None, append: bool = False) -> Thread:
        reject_secrets(text)
        thread = self._target(key)
        if append and thread.context.notes:
            thread.context.notes = thread.context.notes.rstrip() + "\n" + text
        else:
            thread.context.notes = text
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.updated", {"id": thread.id})
        return thread

    def set_description(self, text: str, key: str | None = None) -> Thread:
        reject_secrets(text)
        thread = self._target(key)
        thread.description = text.strip()
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.updated", {"id": thread.id})
        return thread

    def set_status(self, status: str, key: str | None = None) -> Thread:
        status = status.strip().lower()
        if status == "archived":
            raise InvalidState("Zum Archivieren: td archive")
        if status not in STATUSES:
            raise InvalidState(f"Status muss einer von {', '.join(STATUSES)} sein.")
        thread = self._target(key)
        if thread.status == "archived":
            raise InvalidState("Archivierter Thread: erst td unarchive.")
        thread.status = status
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.updated", {"id": thread.id})
        return thread

    def add_file(self, path: str, key: str | None = None) -> Thread:
        reject_secrets(path)
        path = path.strip()
        if not path:
            raise InvalidState("Pfad fehlt.")
        thread = self._target(key)
        if path not in thread.context.files:
            thread.context.files.append(path)
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.updated", {"id": thread.id})
        return thread

    def remove_file(self, path: str, key: str | None = None) -> Thread:
        thread = self._target(key)
        thread.context.files = [p for p in thread.context.files if p != path]
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.updated", {"id": thread.id})
        return thread

    def archive(self, key: str) -> Thread:
        thread = self.get(key)
        thread.status = "archived"
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        if self.store.get_current_id() == thread.id:
            self.store.set_current_id(None)
        self.bus.emit("thread.archived", {"id": thread.id})
        return thread

    def unarchive(self, key: str) -> Thread:
        thread = self.get(key)
        if thread.status != "archived":
            raise InvalidState("Thread ist nicht archiviert.")
        thread.status = "paused"
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("thread.updated", {"id": thread.id})
        return thread

    def delete(self, key: str) -> None:
        """Retain the legacy entry point without an unguarded purge bypass."""
        raise ManagementError(
            "legacy_delete_requires_purge_contract",
            "Die alte dauerhafte Löschung ist gesperrt. trash.move verwenden; "
            "endgültiges Löschen erfordert trash.purge mit konkreter Vorschau und Bestätigung.",
        )

    def snapshot(self, label: str = "", key: str | None = None) -> Snapshot:
        reject_secrets(label)
        thread = self.get(key) if key else self.current()
        if thread is None:
            raise InvalidState("Kein aktiver Thread.")
        snap = Snapshot(
            id=new_id(),
            thread_id=thread.id,
            created_at=now_iso(),
            label=label.strip(),
            context=ThreadContext.from_dict(thread.context.to_dict()),
        )
        self.store.save_snapshot(snap)
        thread.current_snapshot_id = snap.id
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.bus.emit("snapshot.saved", {"id": snap.id, "thread_id": thread.id})
        return snap

    def snapshots(self, key: str | None = None) -> list[Snapshot]:
        thread = self.get(key) if key else self.current()
        if thread is None:
            raise InvalidState("Kein aktiver Thread.")
        return self.store.list_snapshots(thread.id)

    def prompt(
        self,
        target: str = "grok",
        variant: str = "detailed",
        key: str | None = None,
        save: bool = False,
    ) -> str:
        thread = self._target(key)
        text = generate_prompt(thread, target=target, variant=variant)
        reject_secrets(text)
        if save:
            thread.context.prompts.append(
                {
                    "id": new_id(),
                    "created_at": now_iso(),
                    "target": target,
                    "variant": variant,
                    "text": text,
                }
            )
            thread.updated_at = now_iso()
            self.store.save_thread(thread)
            self.bus.emit("prompt.saved", {"thread_id": thread.id, "target": target})
        return text

    def prompts(self, key: str | None = None) -> list[dict]:
        return list(self._target(key).context.prompts)

    def gate(self) -> dict:
        return self._gate().status()

    def gate_check(self, action: str = "execute", key: str | None = None) -> dict:
        thread = self._target(key)
        return self._gate().check(action, thread.id)

    def gate_set(self, **updates) -> dict:
        status = self._gate().set_policy(**updates)
        self.bus.emit("gate.updated", {"frozen": status["frozen"]})
        return status

    def gate_freeze(self, frozen: bool = True) -> dict:
        status = self._gate().freeze(frozen)
        self.bus.emit("gate.updated", {"frozen": status["frozen"]})
        return status

    def _gate(self) -> LocalGate:
        return LocalGate(self.store.artifact_path("gate.json").parent)

    def _admit(self, action: str, thread_id: str) -> None:
        decision = self._gate().check(action, thread_id)
        if not decision["allow"]:
            raise GateBlocked(decision["reason"])

    def _record(self, action: str, thread_id: str) -> None:
        self._gate().record(action, thread_id)
        self.bus.emit("gate.recorded", {"action": action, "thread_id": thread_id})

    def dashboard(self, include_archived: bool = False) -> dict:
        """Write a read-only board. Does not start a server or any agent."""
        threads = self.list(include_archived=include_archived)
        board = build_dashboard(threads, self.store.get_current_id(), self.gate())
        html_path = self.store.write_text_artifact(
            "dashboard.html", render_dashboard_html(board)
        )
        json_path = self.store.artifact_path("dashboard.json")
        board["html_path"] = str(html_path)
        board["path"] = str(json_path)
        board["text"] = render_dashboard_text(board)
        self.store.write_json_artifact(
            "dashboard.json", {k: v for k, v in board.items() if k != "text"}
        )
        self.bus.emit("dashboard.written", {"path": str(json_path)})
        return board

    def actors(self) -> list[dict]:
        return ActorRegistry(self.store).list()

    def instance_id(self) -> str:
        return ActorRegistry(self.store).instance_id()

    def register_human(self, name: str, color_token: str) -> dict:
        return ActorRegistry(self.store).add_human(name, color_token)

    def register_agent(
        self,
        name: str,
        person_id: str,
        agent_type: str,
        model: str | None = None,
        provider: str | None = None,
    ) -> dict:
        return ActorRegistry(self.store).add_agent(
            name, person_id, agent_type, model=model, provider=provider
        )

    def rename_actor(self, actor_id: str, name: str) -> dict:
        return ActorRegistry(self.store).rename(actor_id, name)

    def recolor_actor(self, actor_id: str, color_token: str) -> dict:
        return ActorRegistry(self.store).recolor(actor_id, color_token)

    def actor_appearance(self, actor_id: str) -> dict:
        return ActorRegistry(self.store).appearance(actor_id)

    def whiteboard(self, key: str) -> list:
        thread = self.get(key)
        removed = whiteboard_log.drop_expired(self.store, thread.id)
        if removed:
            self.bus.emit("thread.updated", {"id": thread.id})
        return whiteboard_log.list_entries(self.store, thread.id)

    def remove_whiteboard_entry(self, key: str, entry_id: str) -> dict:
        """Delete one entry file. A second call succeeds and removes nothing."""
        try:
            thread = self.get(key)
        except NotFound:
            return {
                "removed": False,
                "duplicate": True,
                "thread_id": key if isinstance(key, str) else "",
                "entry_id": entry_id if isinstance(entry_id, str) else "",
            }
        if not self.store.in_transaction:
            with self.bus.defer_until_commit(), self.store.transaction():
                return self.remove_whiteboard_entry(thread.id, entry_id)
        removed = self.store.delete_whiteboard_entry(thread.id, entry_id)
        if removed:
            fresh = self.get(thread.id)
            fresh.updated_at = now_iso()
            self.store.save_thread(fresh)
            self.bus.emit("thread.updated", {"id": fresh.id})
        return {
            "removed": bool(removed),
            "duplicate": not removed,
            "thread_id": thread.id,
            "entry_id": entry_id if isinstance(entry_id, str) else "",
        }

    def append_whiteboard(self, key: str, **fields) -> dict:
        # Direct API calls own persistence and notification together. Existing
        # command/report callers already own both boundaries; never nest BEGIN.
        if not self.store.in_transaction:
            with self.bus.defer_until_commit(), self.store.transaction():
                return self.append_whiteboard(key, **fields)
        thread = self.get(key)
        entry, duplicate = whiteboard_log.append(self.store, thread.id, **fields)
        if not duplicate:
            fresh = self.get(thread.id)
            fresh.updated_at = now_iso()
            self.store.save_thread(fresh)
            self.bus.emit(
                "whiteboard.appended",
                {"thread_id": fresh.id, "id": entry.id, "duplicate": False},
            )
        return {"entry": entry.to_dict(), "duplicate": duplicate}

    def working_stand(self, key: str) -> dict:
        thread = self.get(key)
        return whiteboard_log.stand(self.store, thread)

    def handoff(self, key: str | None = None, target_system: str = "generic") -> dict:
        """Write a local payload for Gnom-Hub. Does not start anything."""
        thread = self._target(key)
        self._admit("handoff", thread.id)
        from threaddesk.services.handoff_contract import build

        payload = build(
            thread,
            target_system=target_system,
            whiteboard=whiteboard_log.history_for_handoff(self.whiteboard(thread.id)),
        )
        from threaddesk.services.issued_handoffs import IssuedHandoffs
        with self.store.transaction():
            payload = IssuedHandoffs(self).register(payload, thread)["handoff"]
        path = self.store.write_json_artifact("handoff.json", payload)
        self._record("handoff", thread.id)
        self.bus.emit("handoff.written", {"thread_id": thread.id, "path": str(path)})
        payload["path"] = str(path)
        return payload

    def issue_handoff(self, arguments: dict) -> dict:
        from threaddesk.services.issued_handoffs import IssuedHandoffs
        return IssuedHandoffs(self).issue(arguments)

    def get_issued_handoff(self, **arguments) -> dict:
        from threaddesk.services.issued_handoffs import IssuedHandoffs
        with self.store.transaction():
            value = IssuedHandoffs(self).get(**arguments)
        return {"found": value is not None, "issued": value}

    def bind_handoff_run(self, arguments: dict, *, authenticated_principal=None) -> dict:
        from threaddesk.services.issued_handoffs import IssuedHandoffs
        return IssuedHandoffs(self).bind(
            arguments, authenticated_principal=authenticated_principal
        )

    def receive_return(self, payload: dict, *, strict_binding: bool = False) -> dict:
        from threaddesk.services.return_inbox import ReturnInbox

        item = ReturnInbox(self.store, service=self).receive(payload, strict_binding=strict_binding)
        board = whiteboard_log.append_from_return(self.store, item["return"])
        if board is not None:
            item = {**item, "whiteboard": board}
        self.bus.emit("return.received", {"return_id": payload.get("return_id"), "duplicate": item["duplicate"]})
        return item

    def returns(self) -> list[dict]:
        from threaddesk.services.return_inbox import ReturnInbox

        return ReturnInbox(self.store).list()

    def get_return(self, return_id: str) -> dict:
        from threaddesk.services.return_inbox import ReturnInbox

        item = ReturnInbox(self.store).get(return_id)
        return {"found": item is not None, "item": item}

    def decide_return(self, return_id: str, choice: str, note: str = "") -> dict:
        from threaddesk.services.return_inbox import ReturnInbox

        item = ReturnInbox(self.store).decide(return_id, choice, note)
        board = whiteboard_log.append_from_decision(self.store, item)
        if board is not None:
            item = {**item, "whiteboard": board}
        self.bus.emit("return.decided", {"return_id": return_id, "choice": choice})
        return item

    def grok(
        self,
        mode: str = "brainstorm",
        variant: str = "detailed",
        key: str | None = None,
    ) -> dict:
        """Write a Grok Build packet. Does not start grok."""
        thread = self._target(key)
        if (mode or "brainstorm").strip().lower() == "execute":
            self._admit("execute", thread.id)
        history = self.whiteboard(thread.id)
        packet = build_grok_packet(
            thread,
            mode=mode,
            variant=variant,
            whiteboard=whiteboard_log.history_for_handoff(history),
        )
        extra = whiteboard_log.prompt_block(history)
        if extra:
            packet["prompt"] = packet["prompt"] + extra
        reject_secrets(packet["prompt"])
        prompt_path = self.store.write_text_artifact(
            "grok-prompt.md", packet["prompt"] + "\n"
        )
        json_path = self.store.artifact_path("grok.json")
        packet["prompt_path"] = str(prompt_path)
        packet["command"] = grok_command(prompt_path, packet["mode"])
        packet["path"] = str(json_path)
        packet["ran"] = False
        self.store.write_json_artifact("grok.json", packet)
        if packet["mode"] == "execute":
            self._record("execute", thread.id)
        self.bus.emit("grok.packet", {"thread_id": thread.id, "mode": packet["mode"], "path": str(json_path)})
        return packet

    def gnom(
        self,
        mode: str = "brainstorm",
        variant: str = "detailed",
        key: str | None = None,
    ) -> dict:
        """Write a gnom-hub-v1 packet. Does not start the hub or POST."""
        thread = self._target(key)
        if (mode or "brainstorm").strip().lower() == "execute":
            self._admit("execute", thread.id)
        history = self.whiteboard(thread.id)
        packet = validate_gnom_packet(
            build_gnom_packet(
                thread,
                mode=mode,
                variant=variant,
                whiteboard=whiteboard_log.history_for_handoff(history),
            )
        )
        extra = whiteboard_log.prompt_block(history)
        if extra:
            packet["prompt"] = packet["prompt"] + extra
            packet["chat"] = {**packet["chat"], "text": packet["prompt"]}
        reject_secrets(packet["prompt"])
        prompt_path = self.store.write_text_artifact(
            "gnom-prompt.md", packet["prompt"] + "\n"
        )
        chat_path = self.store.write_text_artifact(
            "gnom-chat.json", gnom_chat_body(packet)
        )
        json_path = self.store.artifact_path("gnom.json")
        packet["prompt_path"] = str(prompt_path)
        packet["chat_path"] = str(chat_path)
        packet["command"] = gnom_command(chat_path, packet["mode"])
        packet["path"] = str(json_path)
        packet["ran"] = False
        self.store.write_json_artifact("gnom.json", packet)
        if packet["mode"] == "execute":
            self._record("execute", thread.id)
        self.bus.emit("gnom.packet", {"thread_id": thread.id, "mode": packet["mode"], "path": str(json_path)})
        return packet

    def bind_gnom_job(self, job_id: str, packet: dict | None = None) -> dict:
        from threaddesk.services.gnom_jobs import GnomJobRegistry

        if packet is None:
            packet = json.loads(self.store.artifact_path("gnom.json").read_text(encoding="utf-8"))
        return GnomJobRegistry(self.store).bind(job_id, packet)

    def record_gnom_event(self, job_id: str, event_id: str, status: str, details: str = "") -> dict:
        from threaddesk.services.gnom_jobs import GnomJobRegistry

        reject_secrets(details)
        return GnomJobRegistry(self.store).record(job_id, event_id, status, details)

    def gnom_jobs(self) -> list[dict]:
        from threaddesk.services.gnom_jobs import GnomJobRegistry

        return GnomJobRegistry(self.store).list()

    def receive_gnom_callback(self, payload: dict) -> dict:
        from threaddesk.services.gnom_callback import receive

        result = receive(self.store, payload)
        self.bus.emit("gnom.callback", {"job_id": payload.get("job_id"), "status": payload.get("status")})
        return result

    def restore(self, snap_id: str) -> Thread:
        snap = self.store.get_snapshot(snap_id)
        thread = self.store.get_thread(snap.thread_id)
        thread.context = ThreadContext.from_dict(snap.context.to_dict())
        thread.current_snapshot_id = snap.id
        thread.updated_at = now_iso()
        self.store.save_thread(thread)
        self.store.set_current_id(thread.id)
        self.bus.emit("snapshot.loaded", {"id": snap.id, "thread_id": thread.id})
        self.bus.emit("thread.switched", {"id": thread.id})
        return thread

    def _resolve(self, key: str) -> str:
        key = (key or "").strip()
        if not key:
            raise NotFound("Thread-ID fehlt.")
        try:
            self.store.get_thread(key)
            return key
        except NotFound:
            pass
        all_threads = self.store.list_threads(include_archived=True)
        by_id = [t for t in all_threads if t.id.startswith(key)]
        # Short numeric keys are the documented list indexes ("1", "2", ...).
        # Longer numeric prefixes must still resolve UUID-like thread IDs.
        if len(by_id) == 1 and (not key.isdigit() or len(key) >= 4):
            return by_id[0].id
        if key.isdigit() and len(key) < 4:
            rows = self.list(include_archived=False)
            idx = int(key)
            if 1 <= idx <= len(rows):
                return rows[idx - 1].id
            raise NotFound(f"Thread nicht gefunden: {key}")
        needle = key.lower()
        by_title = [t for t in all_threads if needle in t.title.lower()]
        if len(by_title) == 1:
            return by_title[0].id
        if not by_id and not by_title:
            raise NotFound(f"Thread nicht gefunden: {key}")
        hits = by_id or by_title
        raise InvalidState(
            "Mehrdeutig: " + ", ".join(f"{t.id} ({t.title})" for t in hits)
        )
