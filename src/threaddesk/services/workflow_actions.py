"""Thread-scoped workflow planning, draft handoffs and evidence-based review.

The data command owns the transaction, operation receipt and thread revision CAS.
A candidate list supplied by a caller is not proof of an active KirOS session.
"""

from __future__ import annotations

import re
from collections import defaultdict
from contextlib import nullcontext
from contextvars import ContextVar
from dataclasses import replace

from threaddesk.core.errors import InvalidState, ManagementError
from threaddesk.core.models import NODE_TRANSITIONS, ThreadContext, now_iso
from threaddesk.core.secrets import reject_secrets
from threaddesk.services import handoff_contract, project_plan
from threaddesk.services.commands.schemas import BOOL, ID, array, choice, obj
from threaddesk.services.commands.validation import encode, invalid, validate
from threaddesk.services.knowledge_memory import record_node
from threaddesk.services.thread_management import organization

FORMAT = "threaddesk.workflow.v1"
REV = {"type": "integer", "minimum": 1}
INDEX = {"type": "integer", "minimum": 0, "maximum": 100000}
TITLE = {"type": "string", "maxLength": 240, "pattern": r"\S"}
TEXT = {"type": "string", "maxLength": 2000, "pattern": r"\S"}
SKILLS = {**array(TITLE, 16), "uniqueItems": True}
CRITERIA = {**array(TITLE, 16), "uniqueItems": True}
IDS = {**array(ID, 32), "uniqueItems": True}
AGENT = obj(
    {"id": ID, "skills": SKILLS, "available": BOOL}, ("id", "skills", "available")
)
AGENTS = array(AGENT, 64)
SPEC = {"criteria": CRITERIA, "skills": SKILLS}
STEP = obj(
    {
        "title": TITLE,
        "details": TEXT,
        "depends_on": {**array(INDEX, 32), "uniqueItems": True},
        **SPEC,
    },
    ("title",),
)
CHANGE = obj(
    {
        "id": ID,
        "revision": REV,
        "status": choice("ready", "assigned", "in_progress", "blocked"),
        "position": INDEX,
        "depends_on": IDS,
        **SPEC,
    },
    ("id", "revision"),
)
PROOF = obj({"criterion": TITLE, "proof": TEXT}, ("criterion", "proof"))
TASK = {"task_id": ID, "task_revision": REV}
TEMPLATE = {"template_id": ID, "template_revision": REV}
DRAFT = {**TASK, "agents": AGENTS, "agent_id": ID}
READ_SCHEMA = obj(
    {"thread_id": ID, "source_ids": IDS, "agents": AGENTS}, ("thread_id",)
)


def _command(action, fields, optional=()):
    return obj(
        {"thread_id": ID, "action": {"const": action}, **fields},
        ["thread_id", "action", *(key for key in fields if key not in optional)],
    )


WRITE_SCHEMA = {
    "type": "object",
    "oneOf": [
        _command(
            "create",
            {
                "steps": {**array(STEP, 32), "minItems": 1},
                "source_ids": IDS,
                "topic": TITLE,
            },
            ("source_ids", "topic"),
        ),
        _command("batch", {"changes": {**array(CHANGE, 32), "minItems": 1}}),
        _command("template", {"title": TITLE, "task_ids": {**IDS, "minItems": 1}}),
        _command("instantiate", TEMPLATE),
        _command(
            "learn",
            {
                **TEMPLATE,
                **TASK,
                "kind": choice("success", "error", "redundant"),
                "lesson": TEXT,
            },
        ),
        _command("prepare", DRAFT, ("agents", "agent_id")),
        _command("replace", {**DRAFT, "reason": TEXT}, ("agents", "agent_id")),
        _command(
            "deliver",
            {
                **TASK,
                "order_id": ID,
                "agent_id": ID,
                "result": TEXT,
                "evidence": array(PROOF, 16),
            },
        ),
        _command("review", {**TASK, "order_id": ID, "accept": BOOL, "reason": TEXT}),
    ],
}


def _require(condition, message, **details):
    if not condition:
        raise ManagementError("invalid_state", message, **details)


def _check(node, revision):
    if node.revision != revision:
        raise ManagementError(
            "revision_conflict",
            "Aufgabe oder Vorlage wurde geändert.",
            id=node.id,
            expected_revision=revision,
            actual_revision=node.revision,
        )


def _owned(tasks, identity, revision=None):
    if identity not in tasks:
        raise ManagementError(
            "scope_conflict", "Aufgabe gehört nicht zum aktiven Thread.", id=identity
        )
    task = tasks[identity]
    if revision is not None:
        _check(task, revision)
    return task


def _sources(svc, ids):
    """Keep provenance even when several conversations share a topic or project."""
    rows = []
    for identity in ids:
        thread = svc.store.get_thread(identity)
        entries = svc.store.list_whiteboard(identity)
        # Never turn a self-cleaning entry into durable task metadata.
        latest = [e for e in entries if not e.expires_at][-3:]
        excerpt = "\n".join(
            filter(
                None,
                [
                    thread.description[:180],
                    thread.context.notes[:180],
                    *(e.content[:120] for e in latest),
                ],
            )
        )
        rows.append(
            {
                "thread_id": identity,
                "title": thread.title,
                "revision": thread.revision,
                "project_id": organization(thread)["project_id"],
                "excerpt": excerpt,
                "entry_ids": [e.id for e in latest],
            }
        )
    return rows


def _groups(rows):
    ignored = {
        "eine",
        "einen",
        "einem",
        "einer",
        "durch",
        "soll",
        "hier",
        "diese",
        "dieser",
        "noch",
        "sind",
        "wird",
        "über",
        "auch",
        "nicht",
        "dann",
        "with",
        "that",
        "this",
        "from",
    }
    shared = defaultdict(list)
    for row in rows:
        words = re.findall(
            r"[^\W\d_]{4,}", (row["title"] + " " + row["excerpt"]).casefold()
        )
        for token in dict.fromkeys(words):
            if token not in ignored:
                shared[token].append(row)
    groups, covered = [], set()
    for topic, matches in sorted(shared.items(), key=lambda item: -len(item[1])):
        members = {r["thread_id"] for r in matches}
        if len(members) < 2 or not (members - covered):
            continue
        groups.append({"topic": topic, "sources": matches, "basis": "shared_keyword"})
        covered.update(members)
    for row in rows:
        if row["thread_id"] not in covered:
            groups.append({"topic": row["title"], "sources": [row], "basis": "thread"})
    return groups


def _strings(value):
    return (
        [s for s in value if isinstance(s, str) and s.strip()]
        if isinstance(value, list)
        else []
    )


def _template_valid(meta):
    try:
        validate({**array(STEP, 32), "minItems": 1}, meta.get("steps"))
        validate(IDS, meta.get("task_ids"))
        validate(ID, meta.get("thread_id"))
    except ManagementError:
        return False
    return (
        len(meta["task_ids"]) == len(meta["steps"])
        and isinstance(meta.get("lessons"), list)
        and all(
            isinstance(item, dict) and isinstance(item.get("step_index"), int)
            for item in meta["lessons"]
        )
    )


_authorized_transition = ContextVar("workflow_transition", default=None)


def allow_transition(node, target):
    """Only _report may advance an existing order through delivery and review."""
    if target not in {"delivered", "review", "accepted", "rejected"}:
        return True
    return _authorized_transition.get() == (node.id, node.revision, target)


def _transition(svc, node, target):
    token = _authorized_transition.set((node.id, node.revision, target))
    try:
        return svc.transition_node(node.id, target, expected_revision=node.revision)
    finally:
        _authorized_transition.reset(token)


def _proven(meta):
    order, result = meta.get("order"), meta.get("result")
    if not isinstance(order, dict) or not isinstance(result, dict):
        return False
    criteria = _strings(order.get("criteria"))
    evidence = result.get("evidence")
    if (
        not criteria
        or criteria != meta.get("criteria")
        or not isinstance(evidence, list)
    ):
        return False
    proofs = [
        item["criterion"]
        for item in evidence
        if isinstance(item, dict)
        and isinstance(item.get("criterion"), str)
        and isinstance(item.get("proof"), str)
        and item["proof"].strip()
    ]
    return bool(
        order.get("id")
        and result.get("order_id") == order["id"]
        and result.get("missing") == []
        and result.get("agent_id")
        and (not order.get("agent_id") or order["agent_id"] == result["agent_id"])
        and len(evidence) == len(proofs) == len(criteria)
        and set(proofs) == set(criteria)
    )


def _complete(node):
    if node.status not in {"done", "accepted"}:
        return False
    meta = node.metadata
    if meta.get("order") is None:
        return True
    review = meta.get("review")
    return (
        _proven(meta)
        and meta["order"].get("task_id") == node.id
        and isinstance(review, dict)
        and review.get("accepted") is True
        and review.get("order_id") == meta["order"]["id"]
    )


def _inventory(svc, thread):
    tasks, templates = {}, {}
    for node in svc.store.list_nodes():
        if (
            node.kind == "task"
            and node.metadata.get("thread_id") == thread.id
            and node.status not in {"archived", "superseded"}
        ):
            tasks[node.id] = node
        if (
            node.kind == "workflow"
            and node.metadata.get("format") == FORMAT
            and node.status == "active"
            and _template_valid(node.metadata)
        ):
            templates[node.id] = node
    extra = thread.context.extra
    preferred = extra.get("workflow_order")
    if (
        preferred is None
        and "project_plan" in extra
        and organization(thread)["project_id"]
    ):
        current = project_plan.get(
            svc,
            {"thread_id": thread.id, "project_id": organization(thread)["project_id"]},
        )
        preferred = [step["node_id"] for step in current["live_plan"]["next_steps"]]
    order = (
        [key for key in preferred if isinstance(key, str) and key in tasks]
        if isinstance(preferred, list)
        else []
    )
    order = list(dict.fromkeys(order))
    order.extend(
        sorted(tasks.keys() - set(order), key=lambda k: (tasks[k].created_at, k))
    )
    dependencies = defaultdict(set)
    for edge in svc.store.list_relations():
        if edge.kind == "depends_on" and edge.source_id in tasks:
            dependencies[edge.source_id].add(edge.target_id)
        elif edge.kind == "blocks" and edge.target_id in tasks:
            dependencies[edge.target_id].add(edge.source_id)
    return tasks, templates, order, dependencies


def _waves(tasks, order, dependencies):
    """Project possible parallel waves without claiming that anyone has started."""
    complete = {key for key, task in tasks.items() if _complete(task)}
    waiting = [key for key in order if key not in complete]
    waves = []
    while waiting:
        wave = [
            key
            for key in waiting
            if dependencies[key] <= complete
            and tasks[key].status not in {"done", "accepted"}
        ]
        if not wave:
            break
        waves.append(wave)
        complete.update(wave)
        waiting = [key for key in waiting if key not in complete]
    return waves, waiting


def _options(task, agents, excluded=None):
    clean = _strings(task.metadata.get("skills", []))
    if clean != task.metadata.get("skills", []):
        return []
    skills = {s.casefold() for s in clean}
    if len({a["id"] for a in agents}) != len(agents):
        invalid("Doppelte Agenten-ID.")
    matches = [
        a["id"]
        for a in agents
        if a["available"]
        and a["id"] != excluded
        and skills <= {skill.casefold() for skill in a["skills"]}
    ]
    return sorted(matches)


def _allowed(task):
    return [
        s
        for s in NODE_TRANSITIONS["task"].get(task.status, ())
        if s in CHANGE["properties"]["status"]["enum"]
    ]


def _snapshot(node):
    return {"id": node.id, "revision": node.revision, "status": node.status}


def read(svc, arguments):
    validate(READ_SCHEMA, arguments)
    with nullcontext() if svc.store.in_transaction else svc.store.transaction():
        thread = svc.store.get_thread(arguments["thread_id"])
        tasks, templates, order, deps = _inventory(svc, thread)
        waves, unresolved = _waves(tasks, order, deps)
        first = set(waves[0]) if waves else set()
        agents = arguments.get("agents", [])
        items = []
        for position, identity in enumerate(order):
            node = tasks[identity]
            meta = node.metadata
            items.append(
                {
                    **_snapshot(node),
                    "title": node.title,
                    "details": node.details,
                    "position": position,
                    "depends_on": sorted(deps[identity]),
                    "skills": _strings(meta.get("skills", [])),
                    "criteria": _strings(meta.get("criteria", [])),
                    "assignee": meta["order"].get("agent_id")
                    if isinstance(meta.get("order"), dict)
                    else None,
                    "complete": _complete(node),
                    "order": meta.get("order"),
                    "result": meta.get("result"),
                    "review": meta.get("review"),
                    "allowed": _allowed(node),
                    "ready": identity in first and node.status == "ready",
                    "sources": meta.get("sources", []),
                    "topic": meta.get("topic"),
                    "candidates": _options(node, agents),
                    "template_id": meta.get("template_id"),
                }
            )
        return {
            "format": FORMAT,
            "thread_id": thread.id,
            "thread_revision": thread.revision,
            "project_id": organization(thread)["project_id"],
            "tasks": items,
            "groups": _groups(
                _sources(svc, arguments.get("source_ids") or [thread.id])
            ),
            "templates": [
                {
                    **_snapshot(t),
                    "title": t.title,
                    "thread_id": t.metadata["thread_id"],
                    "steps": t.metadata["steps"],
                    "task_ids": t.metadata["task_ids"],
                    "lessons": t.metadata.get("lessons", []),
                }
                for t in sorted(templates.values(), key=lambda t: (t.title, t.id))
            ],
            "waves": waves,
            "unresolved": unresolved,
            "agent_source": "reported_unverified" if agents else "unavailable",
            "execution_started": False,
        }


def _save(svc, node, event, **details):
    """CAS was checked before entry; keep an event per individual edit."""
    node.revision += 1
    node.updated_at = now_iso()
    reject_secrets(encode(node.metadata))
    svc.store.save_node(node)
    svc._record_graph_event(
        "workflow." + event, node.id, node.kind, node.revision, details
    )


def _dependency(svc, node, target):
    try:
        svc.connect(node.id, target, "depends_on", source="workflow")
    except InvalidState as error:
        raise ManagementError(
            "dependency_cycle", str(error), id=node.id, target=target
        ) from error


def _create(svc, thread, steps, order, *, sources, topic, template=None):
    rows = []
    for i, step in enumerate(steps):
        if any(
            index >= len(steps) or index == i for index in step.get("depends_on", [])
        ):
            invalid("Ungültige Abhängigkeit.", position=i)
        task = record_node(
            svc,
            thread,
            {
                "kind": "task",
                "title": step["title"],
                "details": step.get("details", ""),
                "status": "ready",
                "source_ref": "thread:" + thread.id,
                "source_revision": str(thread.revision),
            },
        )
        task.metadata.update(
            {
                "skills": step.get("skills", []),
                "criteria": step.get("criteria", []),
                "sources": sources,
                "topic": topic,
            }
        )
        if template:
            task.metadata.update(
                {
                    "template_id": template.id,
                    "template_revision": template.revision,
                    "step_index": i,
                }
            )
        reject_secrets(encode(task.metadata))
        svc.store.save_node(task)
        order.append(task.id)
        rows.append(task)
    for position, task in enumerate(rows):
        step = steps[position]
        for index in step.get("depends_on", []):
            _dependency(svc, task, rows[int(index)].id)
    return [{**_snapshot(node), "position": order.index(node.id)} for node in rows]


def _batch(svc, tasks, order, deps, changes):
    """Explicit slots are simultaneous. Remaining tasks retain relative order."""
    by_slot, changed = {}, set()
    for data in changes:
        node = _owned(tasks, data["id"], data["revision"])
        if node.id in changed or len(data) == 2:
            invalid("Jede Aufgabe genau einmal mit einer Änderung angeben.", id=node.id)
        changed.add(node.id)
        if "position" in data:
            index = data["position"]
            if index >= len(order) or index in by_slot:
                invalid("Doppelte oder ungültige Position.", id=node.id)
            by_slot[index] = node.id
        if "status" in data:
            _require(
                data["status"] in _allowed(node),
                "Statuswechsel nicht möglich.",
                id=node.id,
            )
        if any(k in data for k in ("criteria", "skills", "depends_on")):
            _require(
                node.status in {"idea", "ready", "blocked", "rejected"}
                and not node.metadata.get("order"),
                "Auftragsgrundlage nach der Vorbereitung nicht ändern.",
                id=node.id,
            )
        for target in data.get("depends_on", []):
            _owned(tasks, target)
            if target not in deps[node.id]:
                # The generic graph guard only knows depends_on, not inverse blocks.
                pending, visited = [target], set()
                while pending:
                    current = pending.pop()
                    if current == node.id:
                        raise ManagementError(
                            "dependency_cycle",
                            "Abhängigkeitszyklus.",
                            id=node.id,
                            target=target,
                        )
                    if current not in visited:
                        visited.add(current)
                        pending.extend(deps.get(current, ()))
                _dependency(svc, node, target)
                deps[node.id].add(target)
    others = iter(k for k in order if k not in by_slot.values())
    original = order[:]
    order[:] = [by_slot[i] if i in by_slot else next(others) for i in range(len(order))]
    results = []
    for change in changes:
        node = tasks[change["id"]]
        before = {**_snapshot(node), "position": original.index(node.id)}
        if "status" in change:
            if change["status"] in {"assigned", "in_progress"}:
                _ready(tasks, node, deps)
            node = svc.transition_node(
                node.id, change["status"], expected_revision=node.revision
            )
            tasks[node.id] = node
        for key in SPEC:
            if key in change:
                node.metadata[key] = change[key]
        position = order.index(node.id)
        if set(change) - {"id", "revision", "status"}:
            _save(
                svc, node, "edited", previous=before, position=position, changes=change
            )
        results.append(
            {
                **_snapshot(node),
                "before": before,
                "position": position,
                "depends_on": sorted(deps[node.id]),
            }
        )
    return results


def _template(svc, thread, args, tasks, deps):
    ids = args["task_ids"]
    steps = []
    for identity in ids:
        node = _owned(tasks, identity)
        _require(
            deps[identity] <= set(ids),
            "Vorlage benötigt alle abhängigen Schritte.",
            id=identity,
        )
        step = {
            "title": node.title,
            "skills": node.metadata.get("skills", []),
            "criteria": node.metadata.get("criteria", []),
            "depends_on": sorted(ids.index(key) for key in deps[identity]),
        }
        if node.details:
            step["details"] = node.details
        validate(STEP, step)
        steps.append(step)
    node = svc.create_node(
        "workflow",
        args["title"],
        status="active",
        source="workflow",
        metadata={
            "thread_id": thread.id,
            "format": FORMAT,
            "steps": steps,
            "task_ids": ids,
            "lessons": [],
        },
    )
    return [_snapshot(node)]


def _learn(svc, thread, template, node, args):
    result = node.metadata.get("result")
    review = node.metadata.get("review")
    _require(
        isinstance(result, dict)
        and isinstance(review, dict)
        and isinstance(node.metadata.get("order"), dict)
        and review.get("order_id")
        == result.get("order_id")
        == node.metadata["order"].get("id")
        and (
            _complete(node)
            or (node.status == "rejected" and review.get("accepted") is False)
        ),
        "Nur aus geprüften Rückmeldungen lernen.",
    )
    _require(
        node.id in template.metadata["task_ids"]
        or node.metadata.get("template_id") == template.id,
        "Aufgabe gehört nicht zur Vorlage.",
    )
    _require(
        args["kind"] != "success" or review["accepted"],
        "Eine abgelehnte Rückmeldung ist kein Erfolg.",
    )
    index = node.metadata.get("step_index")
    if node.id in template.metadata["task_ids"]:
        index = template.metadata["task_ids"].index(node.id)
    lesson = {
        "kind": args["kind"],
        "lesson": args["lesson"],
        "step_index": index,
        "task_id": node.id,
        "task_revision": node.revision,
        "order_id": result["order_id"],
        "thread_id": thread.id,
        "accepted": review["accepted"],
        "recorded_at": now_iso(),
    }
    template.metadata["lessons"].append(lesson)
    _save(svc, template, "lesson", **lesson)
    return [{**_snapshot(template), "lesson": lesson}]


def _ready(tasks, node, deps):
    unresolved = [
        key
        for key in sorted(deps[node.id])
        if key not in tasks or not _complete(tasks[key])
    ]
    _require(
        not unresolved,
        "Abhängigkeiten noch nicht abgenommen.",
        id=node.id,
        depends_on=unresolved,
    )


def _prepare(svc, thread, tasks, node, deps, args, templates):
    meta = node.metadata
    old = meta.get("order")
    _require(
        old is None
        or (isinstance(old, dict) and old.get("id") and old.get("task_id") == node.id),
        "Ungültiger Auftragsbezug.",
    )
    replacing = args["action"] == "replace"
    _require(
        node.status in {"ready", "assigned", "in_progress", "blocked", "rejected"},
        "Aufgabe ist nicht bereit für einen Auftrag.",
    )
    _ready(tasks, node, deps)
    _require(
        not old
        or replacing
        or (
            node.status == "rejected"
            and isinstance(meta.get("review"), dict)
            and meta["review"].get("accepted") is False
            and meta["review"].get("order_id") == old.get("id")
        ),
        "Auftrag ist bereits vorbereitet.",
    )
    _require(not replacing or old, "Kein früherer Auftrag für einen Ersatz vorhanden.")
    criteria = meta.get("criteria", [])
    validate(CRITERIA, criteria)
    validate(SKILLS, meta.get("skills", []))
    _require(criteria, "Vor dem Auftrag Abnahmekriterien festlegen.")
    prior = (
        (old.get("agent_id") or meta.get("result", {}).get("agent_id"))
        if old and replacing
        else None
    )
    agents = args.get("agents", [])
    candidates = _options(node, agents, prior)
    requested = args.get("agent_id")
    if requested:
        _require(requested != prior, "Ersatz muss ein anderer Agent sein.")
        _require(
            not agents or requested in candidates,
            "Agent passt nicht zu Fähigkeiten oder Verfügbarkeit.",
        )
    agent = requested or next(iter(candidates), None)
    _require(not agents or agent, "Kein passender gemeldeter Agent verfügbar.")
    context = {
        "thread_id": thread.id,
        "thread_revision": thread.revision,
        "project_id": organization(thread)["project_id"],
        "details": node.details,
        "sources": meta.get("sources", []),
        "dependencies": [
            {
                "id": key,
                "title": tasks[key].title,
                "revision": tasks[key].revision,
                "result": tasks[key].metadata.get("result", {}).get("text", "")[:400],
            }
            for key in sorted(deps[node.id])
        ],
    }
    template = templates.get(meta.get("template_id"))
    if template:
        context["lessons"] = [
            lesson
            for lesson in template.metadata["lessons"]
            if lesson["step_index"] == meta["step_index"]
        ][-5:]
    if old:
        context["previous"] = {
            "order_id": old["id"],
            "agent_id": prior or old.get("agent_id"),
            "reason": args.get("reason", meta.get("review", {}).get("reason", "")),
            "result": meta.get("result", {}).get("text", "")[:1000],
        }
    summary = thread.context.extra.get("reentry", {}).get("summary", "")
    context["summary"] = summary[:1000] or thread.description[:1000]
    # Build the existing portable handoff from a narrow, detached context.
    scoped = replace(
        thread,
        description=node.details,
        context=ThreadContext(
            notes=context["summary"],
            extra={
                "task_id": node.id,
                "task": node.title,
                "acceptance_criteria": criteria,
            },
        ),
    )
    contract = handoff_contract.build(scoped)
    contract["context"]["workflow"] = {
        key: context[key]
        for key in ("dependencies", "lessons", "previous")
        if key in context
    }
    contract["context"]["workflow"]["source_threads"] = [
        s["thread_id"] for s in context["sources"]
    ]
    order = {
        "id": contract["handoff_id"],
        "agent_id": agent,
        "task_id": node.id,
        "task_revision": node.revision,
        "task": node.title,
        "criteria": criteria,
        "skills": meta.get("skills", []),
        "context": context,
        "contract": contract,
        "confirmation_required": True,
        "agent_source": "reported_unverified"
        if agents
        else ("manual_unverified" if requested else "unavailable"),
        "candidates": candidates,
        "excluded_agent_id": prior,
        "sent": False,
        "ran": False,
    }
    if old:
        meta.setdefault("previous_orders", []).append(
            {k: meta.pop(k) for k in ("order", "result", "review") if k in meta}
        )
    meta["order"] = order
    _save(
        svc,
        node,
        args["action"],
        order_id=order["id"],
        previous_id=old["id"] if old else None,
    )
    return order


def _report(svc, tasks, node, deps, args):
    meta = node.metadata
    order = meta.get("order")
    _require(
        order and order["id"] == args["order_id"] and order["task_id"] == node.id,
        "Rückmeldung gehört nicht zum aktuellen Auftrag.",
    )
    _ready(tasks, node, deps)
    _require(
        order["task"] == node.title
        and order["criteria"] == meta.get("criteria")
        and order["context"]["details"] == node.details
        and [(d["id"], d["revision"]) for d in order["context"]["dependencies"]]
        == [(key, tasks[key].revision) for key in sorted(deps[node.id])],
        "Die Auftragsgrundlage hat sich geändert.",
    )
    if args["action"] == "deliver":
        _require(
            node.status in {"ready", "assigned", "in_progress", "blocked", "rejected"}
            and "result" not in meta,
            "Dieser Auftrag kann keine weitere Rückmeldung erhalten.",
        )
        _require(
            args["agent_id"] != order.get("excluded_agent_id")
            and order.get("agent_id") in {None, args["agent_id"]},
            "Falscher Agent für diesen Auftrag.",
        )
        evidence = {item["criterion"]: item["proof"] for item in args["evidence"]}
        if len(evidence) != len(args["evidence"]) or not evidence.keys() <= set(
            order["criteria"]
        ):
            invalid("Doppelte oder unbekannte Abnahmekriterien.")
        missing = [c for c in order["criteria"] if c not in evidence]
        # An explicit reported delivery, unlike preparation, advances the existing task state.
        while node.status != "delivered":
            target = {
                "ready": "assigned",
                "assigned": "in_progress",
                "in_progress": "delivered",
                "blocked": "in_progress",
                "rejected": "in_progress",
            }[node.status]
            node = _transition(svc, node, target)
        node.metadata["result"] = {
            "text": args["result"],
            "order_id": order["id"],
            "agent_id": args["agent_id"],
            "evidence": args["evidence"],
            "missing": missing,
            "recorded_at": now_iso(),
            "verified": False,
        }
    else:
        result = meta.get("result")
        _require(
            node.status == "delivered" and result and result["order_id"] == order["id"],
            "Keine passende Rückmeldung zur Abnahme vorhanden.",
        )
        if args["accept"]:
            _require(
                _proven(meta),
                "Abnahmenachweise fehlen.",
                missing=result.get("missing"),
            )
        for target in ("review", "accepted" if args["accept"] else "rejected"):
            node = _transition(svc, node, target)
        node.metadata["review"] = {
            "order_id": order["id"],
            "accepted": args["accept"],
            "reason": args["reason"],
            "reviewed_at": now_iso(),
        }
    _save(svc, node, args["action"], order_id=order["id"])
    return [
        {
            **_snapshot(node),
            "result": node.metadata["result"],
            "review": node.metadata.get("review"),
        }
    ]


def apply(svc, arguments):
    validate(WRITE_SCHEMA, arguments)
    reject_secrets(encode(arguments))
    _require(
        svc.store.in_transaction,
        "Bitte workflow.apply als transaktionalen Befehl verwenden.",
    )
    thread = svc.store.get_thread(arguments["thread_id"])
    _require(thread.status != "archived", "Archivierten Thread zuerst zurückholen.")
    tasks, templates, order, deps = _inventory(svc, thread)
    action = arguments["action"]
    extra = {}
    if action == "create":
        sources = _sources(svc, arguments.get("source_ids") or [thread.id])
        results = _create(
            svc,
            thread,
            arguments["steps"],
            order,
            sources=sources,
            topic=arguments.get("topic", thread.title),
        )
    elif action == "batch":
        results = _batch(svc, tasks, order, deps, arguments["changes"])
    elif action == "template":
        results = _template(svc, thread, arguments, tasks, deps)
    elif action in {"instantiate", "learn"}:
        template = templates.get(arguments["template_id"])
        _require(template is not None, "Vorlage nicht verfügbar.")
        _check(template, arguments["template_revision"])
        if action == "instantiate":
            results = _create(
                svc,
                thread,
                template.metadata["steps"],
                order,
                sources=[],
                topic=template.title,
                template=template,
            )
            extra["lessons"] = template.metadata["lessons"]
        else:
            task = _owned(tasks, arguments["task_id"], arguments["task_revision"])
            results = _learn(svc, thread, template, task, arguments)
    else:
        task = _owned(tasks, arguments["task_id"], arguments["task_revision"])
        if action in {"prepare", "replace"}:
            extra["order"] = _prepare(
                svc, thread, tasks, task, deps, arguments, templates
            )
            results = [_snapshot(task)]
        else:
            results = _report(svc, tasks, task, deps, arguments)
    thread.context.extra["workflow_order"] = order
    thread.updated_at = now_iso()
    svc.store.save_thread(thread)
    svc.bus.emit(
        "workflow.updated",
        {"thread_id": thread.id, "action": action, "revision": thread.revision},
    )
    return {
        "format": FORMAT,
        "thread_id": thread.id,
        "thread_revision": thread.revision,
        "action": action,
        "execution_started": False,
        "results": results,
        **extra,
    }
