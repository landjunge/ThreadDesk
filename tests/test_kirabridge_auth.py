import hashlib
import hmac
import json
import time

import pytest

from threaddesk.core.errors import ManagementError
from threaddesk.services.kirabridge_auth import KiraBridgeAuthVerifier, digest


def _meta(*, key, connection, workspace, tool, arguments, issued_at=None):
    issued_at = int(time.time()) if issued_at is None else issued_at
    envelope = {
        "version": 1,
        "issuer": "kirabridge",
        "principal": "local",
        "workspace_ref": digest(str(workspace)),
        "operator_scope": digest(str(workspace)),
        "tool": tool,
        "arguments_sha256": digest(arguments),
        "request_id": hashlib.sha256(str(issued_at).encode()).hexdigest()[:32],
        "connection_id": connection,
        "issued_at": issued_at,
        "expires_at": issued_at + 30,
        "task_id": "td-dynamic-test",
    }
    signature = hmac.new(
        bytes.fromhex(key),
        json.dumps(
            envelope,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {"kirabridge.auth.v1": {**envelope, "signature": signature}}


def test_kirabridge_assertion_binds_principal_workspace_tool_and_arguments(
    tmp_path, monkeypatch
):
    workspace = tmp_path.resolve()
    monkeypatch.setenv("THREADDESK_HOME", str(workspace))
    key = "ab" * 32
    connection = "cd" * 16
    tool = "bind_handoff_run"
    arguments = {"principal_ref": digest("local"), "operator_scope": digest(str(workspace))}
    verifier = KiraBridgeAuthVerifier(key_hex=key, connection_id=connection)
    metadata = _meta(
        key=key,
        connection=connection,
        workspace=workspace,
        tool=tool,
        arguments=arguments,
    )

    principal = verifier.verify(
        metadata, tool=tool, arguments=arguments, workspace=str(workspace)
    )

    assert principal.principal == "local"
    assert principal.task_id == "td-dynamic-test"
    assert principal.workspace_ref == digest(str(workspace))
    assert principal.operator_scope == digest(str(workspace))
    assert principal.scheme == "kirabridge_hmac_v1"
    assert verifier.verify(
        {"other.extension": {"trace": "opaque"}},
        tool=tool,
        arguments=arguments,
        workspace=str(workspace),
    ) is None


@pytest.mark.parametrize(
    "changes",
    [
        {"tool": "search_all"},
        {"arguments": {"principal_ref": "changed"}},
        {"workspace": "/elsewhere"},
    ],
)
def test_kirabridge_assertion_rejects_changed_call_scope(tmp_path, changes, monkeypatch):
    workspace = tmp_path.resolve()
    monkeypatch.setenv("THREADDESK_HOME", str(workspace))
    key = "12" * 32
    connection = "34" * 16
    tool = "bind_handoff_run"
    arguments = {"principal_ref": digest("local")}
    verifier = KiraBridgeAuthVerifier(key_hex=key, connection_id=connection)
    metadata = _meta(
        key=key,
        connection=connection,
        workspace=workspace,
        tool=tool,
        arguments=arguments,
    )
    with pytest.raises(ManagementError, match="does not match"):
        verifier.verify(
            metadata,
            tool=changes.get("tool", tool),
            arguments=changes.get("arguments", arguments),
            workspace=changes.get("workspace", str(workspace)),
        )


def test_kirabridge_assertion_rejects_expiry_and_replay(tmp_path, monkeypatch):
    workspace = tmp_path.resolve()
    monkeypatch.setenv("THREADDESK_HOME", str(workspace))
    key = "56" * 32
    connection = "78" * 16
    tool = "search_all"
    arguments = {"query": "marker", "limit": 5}
    expired = _meta(
        key=key,
        connection=connection,
        workspace=workspace,
        tool=tool,
        arguments=arguments,
        issued_at=int(time.time()) - 120,
    )
    with pytest.raises(ManagementError, match="expired"):
        KiraBridgeAuthVerifier(key_hex=key, connection_id=connection).verify(
            expired, tool=tool, arguments=arguments, workspace=str(workspace)
        )

    verifier = KiraBridgeAuthVerifier(key_hex=key, connection_id=connection)
    current = _meta(
        key=key,
        connection=connection,
        workspace=workspace,
        tool=tool,
        arguments=arguments,
    )
    assert verifier.verify(
        current, tool=tool, arguments=arguments, workspace=str(workspace)
    )
    with pytest.raises(ManagementError, match="reused"):
        verifier.verify(current, tool=tool, arguments=arguments, workspace=str(workspace))


def test_kirabridge_assertion_rejects_signature_tampering_and_old_connection(
    tmp_path, monkeypatch
):
    workspace = tmp_path.resolve()
    monkeypatch.setenv("THREADDESK_HOME", str(workspace))
    key = "90" * 32
    connection = "ab" * 16
    tool = "bind_handoff_run"
    arguments = {"principal_ref": digest("local")}
    metadata = _meta(
        key=key,
        connection=connection,
        workspace=workspace,
        tool=tool,
        arguments=arguments,
    )
    tampered = {"kirabridge.auth.v1": dict(metadata["kirabridge.auth.v1"])}
    tampered["kirabridge.auth.v1"]["signature"] = "0" * 64
    with pytest.raises(ManagementError, match="Invalid peer identity context"):
        KiraBridgeAuthVerifier(key_hex=key, connection_id=connection).verify(
            tampered, tool=tool, arguments=arguments, workspace=str(workspace)
        )
    with pytest.raises(ManagementError, match="does not match"):
        KiraBridgeAuthVerifier(key_hex=key, connection_id="cd" * 16).verify(
            metadata, tool=tool, arguments=arguments, workspace=str(workspace)
        )
