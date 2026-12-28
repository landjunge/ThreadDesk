"""Synthetic workflows use no KirOS connection, process, account or live workspace."""

from uuid import uuid4

import pytest
from test_project_start import create
from test_project_start import svc as project_fixture

from threaddesk.core.errors import InvalidState, ManagementError
from threaddesk.services.commands import CommandApplication
from threaddesk.services.mcp import McpBridge
from threaddesk.services.mcp_commands import tool_name

svc = project_fixture
STEPS = [
    {"title": "Inputs", "criteria": ["Source", "Date"], "skills": ["swift"]},
    {"title": "Draft", "criteria": ["Cites inputs"], "depends_on": [0]},
    {"title": "Tests", "criteria": ["Fixture"]},
]
AGENTS = [
    {"id": "offline", "available": False, "skills": ["swift"]},
    {"id": "other", "available": True, "skills": ["python"]},
    {"id": "a", "available": True, "skills": ["Swift"]},
    {"id": "b", "available": True, "skills": ["swift", "js"]},
]


def command(svc, thread, action=None, *, operation=None, expected=None, **arguments):
    app = CommandApplication(svc, result_budget=500000)
    req = {
        "version": 1,
        "workspace_id": app.workspace_id,
        "command": "workflow.read",
        "arguments": {"thread_id": thread, **arguments},
    }
    if action:
        req.update(
            command="workflow.apply",
            operation_id=operation or uuid4().hex,
            expected_revision=svc.get(thread).revision
            if expected is None
            else expected,
        )
        req["arguments"]["action"] = action
    return app.call(req)["result"]


def start(svc):
    thread = svc.create("Synthetic")
    command(svc, thread.id, "create", steps=STEPS)
    return thread.id


def current(svc, key, position=0):
    return command(svc, key)["tasks"][position]


def edit(svc, key, action, position=0, **args):
    task = current(svc, key, position)
    return command(
        svc, key, action, task_id=task["id"], task_revision=task["revision"], **args
    )


def test_batches_use_project_tasks_and_command_receipts(svc):
    seed = create(
        svc,
        plan={"goals": ["Goal"], "next_steps": ["A", "B", "C"], "open_questions": []},
    )["result"]
    key = seed["thread_id"]
    a, b, c = seed["node_ids"]["next_steps"]
    before = command(svc, key)
    assert [row["id"] for row in before["tasks"]] == [a, b, c]
    request = {
        "changes": [
            {
                "id": a,
                "revision": 1,
                "position": 1,
                "status": "ready",
                "criteria": ["Tested"],
            },
            {
                "id": b,
                "revision": 1,
                "position": 2,
                "status": "ready",
                "depends_on": [a],
            },
            {"id": c, "revision": 1, "position": 0, "status": "ready"},
        ],
        "operation": "batch-1",
        "expected": before["thread_revision"],
    }
    receipt = command(svc, key, "batch", **request)
    assert receipt == command(svc, key, "batch", **request)
    assert [x["position"] for x in receipt["results"]] == [1, 2, 0]
    assert all(
        x["before"]["status"] == "idea" and x["status"] == "ready"
        for x in receipt["results"]
    )
    after = command(svc, key)
    assert after["thread_revision"] == before["thread_revision"] + 1
    assert [row["id"] for row in after["tasks"]] == [c, a, b]
    assert after["waves"] == [[c, a], [b]]
    assert after["tasks"][-1]["ready"] is False
    assert after["tasks"][1]["criteria"] == ["Tested"]
    assert not after["execution_started"]
    with pytest.raises(ManagementError) as error:
        command(svc, key, "batch", **{**request, "operation": "batch-stale"})
    assert error.value.code == "revision_conflict"


def test_invalid_or_stale_batches_have_no_partial_effect(svc):
    key = start(svc)
    other = start(svc)
    before = command(svc, key)
    a, b, c = [t["id"] for t in before["tasks"]]
    original = [{"id": c, "revision": 1, "depends_on": [b], "position": 0}]
    for bad in [
        {"id": a, "revision": 1, "depends_on": [c]},
        {"id": a, "revision": 2, "status": "assigned"},
        {"id": a, "revision": 1, "position": 0},
        {"id": a, "revision": 1, "status": "accepted"},
        {"id": b, "revision": 1, "status": "assigned"},
        {"id": c, "revision": 1, "position": 1},
        {"id": a, "revision": 1, "depends_on": [current(svc, other)["id"]]},
    ]:
        with pytest.raises(ManagementError):
            command(svc, key, "batch", changes=original + [bad])
        assert command(svc, key) == before
    with pytest.raises(ManagementError):
        command(
            svc,
            key,
            "create",
            steps=[
                {"title": "X", "depends_on": [1]},
                {"title": "Y", "depends_on": [0]},
            ],
        )
    assert command(svc, key) == before


def test_brainstorm_consolidates_selected_sources_without_switching(svc):
    a = svc.create("Lichtplanung Halle", "Messungen auf der Bühne")
    b = svc.create("Lichtplanung Bühne", "Messungen im Saal")
    c = svc.create("Musikprobe")
    svc.append_whiteboard(
        a.id,
        actor="Synthetic",
        actor_type="human",
        entry_type="note",
        content="Ephemeral",
        expires_at="2999-01-01T00:00:00+00:00",
    )
    ids = [a.id, b.id, c.id]
    first = command(svc, a.id, source_ids=ids)
    group = first["groups"][0]
    assert "Ephemeral" not in str(group)
    assert [row["thread_id"] for row in group["sources"]] == ids[:2]
    assert first["groups"][1]["sources"][0]["thread_id"] == c.id
    command(svc, a.id, "create", source_ids=ids[:2], topic=group["topic"], steps=STEPS)
    assert current(svc, a.id)["sources"] == group["sources"]
    assert svc.current().id == c.id


def test_preparation_depends_on_actual_acceptance_and_never_dispatches(svc):
    key = start(svc)
    with pytest.raises(ManagementError):
        edit(svc, key, "prepare", 1, agents=AGENTS)
    order = edit(svc, key, "prepare")["order"]
    assert order["agent_id"] is None and order["agent_source"] == "unavailable"
    assert order["confirmation_required"] and not order["sent"] and not order["ran"]
    assert order["contract"]["format"] == "threaddesk.handoff.v1"
    assert order["contract"]["acceptance_criteria"] == STEPS[0]["criteria"]
    assert current(svc, key)["status"] == "ready"
    assert svc.store.list_issued_handoffs() == []
    with pytest.raises(ManagementError):
        edit(
            svc, key, "replace", agents=AGENTS, agent_id="offline", reason="No response"
        )
    replacement = edit(svc, key, "replace", agents=AGENTS, reason="No response")[
        "order"
    ]
    assert replacement["candidates"] == ["a", "b"]
    assert replacement["context"]["previous"]["order_id"] == order["id"]
    second = edit(svc, key, "replace", agents=AGENTS, reason="No response")["order"]
    assert second["agent_id"] == "b"
    for wrong, agent in [(order["id"], "a"), (second["id"], "a")]:
        with pytest.raises(ManagementError):
            edit(
                svc,
                key,
                "deliver",
                order_id=wrong,
                agent_id=agent,
                result="Done",
                evidence=[],
            )
    delivery = {
        "order_id": second["id"],
        "agent_id": "b",
        "result": "Draft",
        "evidence": [{"criterion": "Source", "proof": "Example"}],
    }
    edit(svc, key, "deliver", **delivery)
    assert current(svc, key)["result"]["missing"] == ["Date"]
    with pytest.raises(ManagementError):
        edit(
            svc, key, "review", order_id=second["id"], accept=True, reason="Incomplete"
        )
    edit(svc, key, "review", order_id=second["id"], accept=False, reason="Missing date")
    assert current(svc, key)["status"] == "rejected"
    revision = edit(svc, key, "prepare", agents=AGENTS)["order"]
    assert revision["context"]["previous"]["reason"] == "Missing date"
    with pytest.raises(ManagementError):
        edit(svc, key, "prepare", agents=AGENTS)
    delivery.update(
        order_id=revision["id"],
        agent_id=revision["agent_id"],
        result="Evidence with date",
    )
    delivery["evidence"].append({"criterion": "Date", "proof": "2026-12-27"})
    edit(svc, key, "deliver", **delivery)
    assert current(svc, key)["status"] == "delivered"
    assert not current(svc, key, 1)["ready"]
    edit(
        svc,
        key,
        "review",
        order_id=revision["id"],
        accept=True,
        reason="Checked manually",
    )
    assert current(svc, key)["status"] == "accepted" and current(svc, key, 1)["ready"]
    draft = edit(svc, key, "prepare", 1)["order"]
    assert draft["context"]["dependencies"][0]["result"] == "Evidence with date"


def test_template_reuses_topology_and_lessons_without_old_assignments(svc):
    source = start(svc)
    items = command(svc, source)["tasks"]
    with pytest.raises(ManagementError):
        command(svc, source, "template", title="Incomplete", task_ids=[items[1]["id"]])
    template = command(
        svc, source, "template", title="Reusable", task_ids=[t["id"] for t in items]
    )["results"][0]
    ref = {"template_id": template["id"], "template_revision": template["revision"]}
    draft = edit(svc, source, "prepare", agents=AGENTS)["order"]
    with pytest.raises(ManagementError):
        edit(svc, source, "learn", **ref, kind="success", lesson="Test")
    edit(
        svc,
        source,
        "deliver",
        order_id=draft["id"],
        agent_id="a",
        result="Missing date",
        evidence=[],
    )
    edit(svc, source, "review", order_id=draft["id"], accept=False, reason="Missing")
    edit(svc, source, "learn", **ref, kind="error", lesson="Check date first")
    other = svc.create("New").id
    with pytest.raises(ManagementError):
        command(svc, other, "instantiate", **ref)
    ref["template_revision"] += 1
    command(svc, other, "instantiate", **ref)
    a, b, c = command(svc, other)["tasks"]
    assert a["id"] != items[0]["id"] and a["order"] is None and a["result"] is None
    assert b["depends_on"] == [a["id"]] and c["ready"]
    fresh = edit(svc, other, "prepare")["order"]
    assert fresh["context"]["lessons"][0]["lesson"] == "Check date first"


def test_mcp_permissions_cas_command_replay_and_readback(svc):
    thread = svc.create("MCP synthetic")
    restricted = McpBridge(svc, allowed_scopes={"workspace.read"})
    read, write = tool_name("workflow.read"), tool_name("workflow.apply")
    names = {tool["name"] for tool in restricted.list_tools()}
    assert read in names and write not in names
    base = {
        "workspace_id": restricted.commands.application.workspace_id,
        "arguments": {"thread_id": thread.id},
    }
    req = {
        **base,
        "arguments": {**base["arguments"], "action": "create", "steps": STEPS},
        "operation_id": "synthetic",
        "expected_revision": thread.revision,
    }
    assert restricted.call(write, req)["code"] == "permission_required"
    assert restricted.call(read, base)["result"]["result"]["tasks"] == []
    bridge = McpBridge(svc)
    receipt = bridge.call(write, req)["result"]
    assert not receipt["duplicate"]
    assert bridge.call(write, req)["result"]["duplicate"]
    assert (
        command(
            svc,
            thread.id,
            "create",
            operation="synthetic",
            expected=req["expected_revision"],
            steps=STEPS,
        )
        == receipt["result"]
    )
    assert (
        bridge.call(write, {**req, "operation_id": "stale"})["code"]
        == "revision_conflict"
    )
    assert (
        bridge.call(
            write, {**req, "arguments": {**req["arguments"], "topic": "Changed"}}
        )["code"]
        == "operation_conflict"
    )
    after = restricted.call(read, base)["result"]["result"]
    assert [t["id"] for t in after["tasks"]] == [
        t["id"] for t in receipt["result"]["results"]
    ]
    assert after == command(svc, thread.id)


def test_mixed_dependency_cycle_and_unverified_replacement(svc):
    key = start(svc)
    a, b, c = command(svc, key)["tasks"]
    svc.connect(b["id"], c["id"], "blocks")
    with pytest.raises(ManagementError) as error:
        command(
            svc,
            key,
            "batch",
            changes=[
                {"id": a["id"], "revision": a["revision"], "depends_on": [c["id"]]}
            ],
        )
    assert error.value.code == "dependency_cycle"
    assert command(svc, key)["waves"] == [[a["id"]], [b["id"]], [c["id"]]]
    with pytest.raises(ManagementError):
        edit(svc, key, "prepare", agents=AGENTS[:2])
    old = edit(svc, key, "prepare", agent_id="a")["order"]
    assert old["agent_source"] == "manual_unverified"
    proposal = edit(svc, key, "replace", reason="No answer")["order"]
    assert proposal["agent_id"] is None and proposal["excluded_agent_id"] == "a"
    with pytest.raises(ManagementError):
        edit(
            svc,
            key,
            "deliver",
            order_id=proposal["id"],
            agent_id="a",
            result="Old",
            evidence=[],
        )
    assert current(svc, key)["result"] is None


def test_invalid_legacy_metadata_never_supplies_a_candidate_or_template(svc):
    key = start(svc)
    task = svc.get_node(current(svc, key)["id"])
    task.metadata.update(order=None, skills=[42])
    svc.store.save_node(task)
    svc.create_node(
        "workflow",
        "Invalid",
        status="active",
        metadata={"format": "threaddesk.workflow.v1"},
    )
    read = command(svc, key, agents=AGENTS)
    row = read["tasks"][0]
    assert row["order"] is None and row["assignee"] is None
    assert row["skills"] == [] and row["candidates"] == []
    assert read["templates"] == []
    with pytest.raises(ManagementError):
        edit(svc, key, "prepare", agents=AGENTS)


def test_generic_accepted_status_does_not_unlock_an_unreviewed_order(svc):
    key = start(svc)
    draft = edit(svc, key, "prepare", agent_id="alice")["order"]
    edit(
        svc,
        key,
        "deliver",
        order_id=draft["id"],
        agent_id="alice",
        result="Unproven",
        evidence=[],
    )
    task = svc.get_node(draft["task_id"])
    task.metadata["result"]["missing"] = []
    svc.store.save_node(task)
    with pytest.raises(ManagementError):
        edit(svc, key, "review", order_id=draft["id"], accept=True, reason="Incomplete")
    task.metadata["review"] = {"order_id": draft["id"], "accepted": True}
    task.status = "accepted"
    svc.store.save_node(task)
    for field in ("evidence", "wrong_review", "wrong_result", "declined"):
        task.metadata["review"] = {"order_id": draft["id"], "accepted": True}
        task.metadata["result"]["order_id"] = draft["id"]
        task.metadata["result"]["evidence"] = [
            {"criterion": c, "proof": "fixture"} for c in draft["criteria"]
        ]
        if field == "evidence":
            task.metadata["result"]["evidence"].pop()
        elif field == "wrong_review":
            task.metadata["review"]["order_id"] = "other"
        elif field == "wrong_result":
            task.metadata["result"]["order_id"] = "other"
        else:
            task.metadata["review"]["accepted"] = False
        svc.store.save_node(task)
        board = command(svc, key)
        assert not board["tasks"][0]["complete"]
        assert not board["tasks"][1]["ready"]
        assert board["tasks"][1]["id"] in board["unresolved"]
        with pytest.raises(ManagementError):
            edit(svc, key, "prepare", 1)


def test_orders_require_the_workflow_transition_path(svc):
    key = start(svc)
    draft = edit(svc, key, "prepare", agent_id="alice")["order"]
    task = svc.get_node(draft["task_id"])
    for status in ("assigned", "in_progress"):
        task = svc.transition_node(task.id, status, expected_revision=task.revision)
    assert "delivered" not in svc.allowed_node_transitions(task.id)
    with pytest.raises(InvalidState, match="workflow.apply"):
        svc.transition_node(task.id, "delivered", expected_revision=task.revision)
    edit(
        svc,
        key,
        "deliver",
        order_id=draft["id"],
        agent_id="alice",
        result="Unproven",
        evidence=[],
    )
    task = svc.get_node(task.id)
    with pytest.raises(InvalidState, match="workflow.apply"):
        svc.transition_node(task.id, "review", expected_revision=task.revision)
    task.status = "review"
    svc.store.save_node(task)
    for target in ("accepted", "rejected"):
        with pytest.raises(InvalidState, match="workflow.apply"):
            svc.transition_node(task.id, target, expected_revision=task.revision)
