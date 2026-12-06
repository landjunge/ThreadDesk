"""Authenticated KiraBridge peer context for the local stdio MCP boundary."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass
from threading import Lock

from threaddesk.core.errors import ManagementError

META_KEY = "kirabridge.auth.v1"
KEY_ENV = "THREADDESK_KIRABRIDGE_AUTH_KEY"
CONNECTION_ENV = "THREADDESK_KIRABRIDGE_AUTH_CONNECTION"
_HEX_32 = re.compile(r"^[a-f0-9]{32}$")
_HEX_64 = re.compile(r"^[a-f0-9]{64}$")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_PRINCIPAL = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_MAX_CLOCK_SKEW_SECONDS = 30
_MAX_TTL_SECONDS = 60
_MAX_SEEN_REQUESTS = 4096


def _canonical(value) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def digest(value) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AuthenticatedKiraBridgePrincipal:
    principal: str
    workspace_ref: str
    operator_scope: str
    request_id: str
    connection_id: str
    task_id: str | None
    issued_at: int
    scheme: str = "kirabridge_hmac_v1"


class KiraBridgeAuthVerifier:
    """Verify a request-bound HMAC from the configured KiraBridge stdio peer."""

    def __init__(self, *, key_hex: str | None = None, connection_id: str | None = None):
        raw_key = os.environ.get(KEY_ENV) if key_hex is None else key_hex
        configured_connection = (
            os.environ.get(CONNECTION_ENV) if connection_id is None else connection_id
        )
        self._key = None
        if isinstance(raw_key, str) and _HEX_64.fullmatch(raw_key):
            self._key = bytes.fromhex(raw_key)
        self._connection_id = configured_connection
        self._seen: dict[str, int] = {}
        self._lock = Lock()

    def verify(self, metadata, *, tool: str, arguments: dict, workspace: str):
        """Return a verified principal or reject malformed/expired/replayed assertions."""
        if metadata is None:
            return None
        if not isinstance(metadata, dict):
            raise ManagementError("authenticated_context_invalid", "Invalid peer identity context.")
        if META_KEY not in metadata:
            # MCP metadata is extensible; ignore other clients' namespaced fields.
            return None
        envelope = metadata[META_KEY]
        if not isinstance(envelope, dict):
            raise ManagementError("authenticated_context_invalid", "Invalid peer identity context.")
        if self._key is None or not isinstance(self._connection_id, str):
            raise ManagementError("authenticated_context_invalid", "Peer identity is not configured.")

        expected_keys = {
            "version",
            "issuer",
            "principal",
            "workspace_ref",
            "operator_scope",
            "tool",
            "arguments_sha256",
            "request_id",
            "connection_id",
            "issued_at",
            "expires_at",
            "task_id",
            "signature",
        }
        if set(envelope) != expected_keys:
            raise ManagementError("authenticated_context_invalid", "Invalid peer identity context.")
        body = {key: value for key, value in envelope.items() if key != "signature"}
        signature = envelope.get("signature")
        if not isinstance(signature, str) or not _HEX_64.fullmatch(signature):
            raise ManagementError("authenticated_context_invalid", "Invalid peer identity context.")
        expected_signature = hmac.new(
            self._key, _canonical(body).encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected_signature):
            raise ManagementError("authenticated_context_invalid", "Invalid peer identity context.")

        principal = body.get("principal")
        workspace_ref = body.get("workspace_ref")
        operator_scope = body.get("operator_scope")
        request_id = body.get("request_id")
        connection_id = body.get("connection_id")
        task_id = body.get("task_id")
        issued_at = body.get("issued_at")
        expires_at = body.get("expires_at")
        if (
            body.get("version") != 1
            or body.get("issuer") != "kirabridge"
            or not isinstance(principal, str)
            or not _PRINCIPAL.fullmatch(principal)
            or not isinstance(workspace_ref, str)
            or not _HEX_64.fullmatch(workspace_ref)
            or workspace_ref != digest(str(workspace))
            or not isinstance(operator_scope, str)
            or not _HEX_64.fullmatch(operator_scope)
            or operator_scope != digest(os.environ.get("THREADDESK_HOME", str(workspace)))
            or body.get("tool") != tool
            or not _NAME.fullmatch(tool)
            or body.get("arguments_sha256") != digest(arguments)
            or not isinstance(request_id, str)
            or not _HEX_32.fullmatch(request_id)
            or connection_id != self._connection_id
            or type(issued_at) is not int
            or type(expires_at) is not int
            or (task_id is not None and (
                not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id)
            ))
        ):
            raise ManagementError("authenticated_context_invalid", "Peer identity does not match this call.")

        now = int(time.time())
        if (
            issued_at > now + _MAX_CLOCK_SKEW_SECONDS
            or expires_at < now
            or expires_at < issued_at
            or expires_at - issued_at > _MAX_TTL_SECONDS
        ):
            raise ManagementError("authenticated_context_expired", "Peer identity context expired.")

        with self._lock:
            self._prune_seen(now)
            if request_id in self._seen:
                raise ManagementError(
                    "authenticated_context_replayed", "Peer identity context was reused."
                )
            if len(self._seen) >= _MAX_SEEN_REQUESTS:
                raise ManagementError(
                    "authenticated_context_capacity", "Peer identity window is full."
                )
            self._seen[request_id] = expires_at
        return AuthenticatedKiraBridgePrincipal(
            principal=principal,
            workspace_ref=workspace_ref,
            operator_scope=operator_scope,
            request_id=request_id,
            connection_id=connection_id,
            task_id=task_id,
            issued_at=issued_at,
        )

    def _prune_seen(self, now: int) -> None:
        for request_id, expires_at in tuple(self._seen.items()):
            if expires_at < now:
                self._seen.pop(request_id, None)
