"""Owner-authorized access replacement for a staged, existing sync binding."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from functools import lru_cache

from threaddesk.core.errors import ManagementError
from threaddesk.server_sync.identity import validate_device_id
from threaddesk.server_sync.metadata import validate_document
from threaddesk.server_sync.store import SyncError, _id

HEX = re.compile(r"[0-9a-f]{64}")


def _identity(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ManagementError("sync_checkpoint_unverified", "Invalid checkpoint identity")
    return value


@lru_cache(maxsize=1)
def _data_volume():
    import plistlib
    import subprocess
    path = "/System/Volumes/Data"
    try:
        info = plistlib.loads(subprocess.check_output(
            ["/usr/sbin/diskutil", "info", "-plist", path], timeout=5))
        if not isinstance(info, dict):
            raise ValueError()
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        raise ManagementError("sync_checkpoint_unverified", "Volume identity unavailable") from None
    uuid = info.get("VolumeUUID", "")
    if not isinstance(uuid, str) or not re.fullmatch(r"[a-fA-F0-9-]{36}", uuid):
        raise ManagementError("sync_checkpoint_unverified", "No stable volume identity")
    return os.stat(path).st_dev, "volume:" + uuid.lower()


def root_identity(configuration):
    root = Path(configuration["root"])
    if root.resolve() != root or not root.is_dir():
        raise ManagementError("sync_checkpoint_unverified", "Saved project root is unavailable")
    info = root.stat()
    # macOS assigns transient device numbers on boot. A new anchor on
    # the system data volume must survive renumbering, not a volume swap.
    # Older integer anchors are upgraded only by explicit owner migration.
    old = configuration.get("_checkpoint", {}).get("root_identity")
    if sys.platform == "darwin" and (not old or isinstance(old[0], str)):
        device, volume = _data_volume()
        if info.st_dev == device:
            return [volume, info.st_ino]
    return [info.st_dev, info.st_ino]


def checkpoint_paths(book, configuration, namespace):
    thread_id = _id(configuration["thread_id"])
    root_key = hashlib.sha256(configuration["root"].encode()).hexdigest()
    directory = book.root / "replicas" / thread_id / _identity(namespace)
    return directory, directory / "files" / root_key


def _reader(path, statement):
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise ManagementError("sync_checkpoint_unverified", "Existing private checkpoint required")
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
        raise ManagementError("sync_checkpoint_unverified", "Checkpoint must be private")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        return db.execute(statement).fetchall()


def read_checkpoint(book, old, namespace):
    state, files = checkpoint_paths(book, old, namespace)
    try:
        [(metadata_id, base)] = _reader(
            state / "metadata/metadata.sqlite3", "SELECT identity,base FROM checkpoint WHERE id=1"
        )
        [(files_id, device)] = _reader(
            files / "checkpoint.sqlite3", "SELECT value,id FROM identity CROSS JOIN device"
        )
        if validate_device_id(device) != old["device_id"]:
            raise ValueError("device changed")
        from threaddesk.server_sync.metadata import _checkpoint_base
        document = _checkpoint_base(base)
    except (ValueError, KeyError, sqlite3.Error, SyncError):
        raise ManagementError("sync_checkpoint_unverified", "Saved binding checkpoint does not match") from None
    return {"namespace": namespace, "metadata_id": _identity(metadata_id),
            "files_id": _identity(files_id), "root_identity": root_identity(old)}, document


def reauthenticate(core, *, thread_id, expected_config_id, expected_old_url, expected_project_id,
                   expected_device_id, checkpoint_namespace, credential_thread_id,
                   expected_url, expected_tenant, owner_confirmed_lineage):
    """Stage credentials from the owner's previously configured HTTPS destination."""
    from httpx import HTTPError

    from threaddesk.server_sync.desktop import BindingBook, _http_client, _write, check_origin

    if owner_confirmed_lineage is not True:
        raise ManagementError("sync_identity_unverified", "The local owner must verify the server lineage")
    if not hasattr(os, "O_NOFOLLOW"):
        raise ManagementError("sync_identity_unverified", "Owner reauthentication requires safe local locking")
    book = BindingBook(core)
    core.store.get_thread(thread_id)
    if thread_id == credential_thread_id:
        raise ManagementError("sync_identity_unverified", "A separate trusted HTTPS access is required")
    origin = check_origin(expected_url)
    if not origin.startswith("https://"):
        raise ManagementError("sync_identity_unverified", "Reauthentication requires verified HTTPS")
    project_id = _id(expected_project_id)
    with book.sync_lease(thread_id):
        old = book.load(thread_id)
        if not old or any(old.get(k) != v for k, v in (
            ("config_id", expected_config_id), ("url", expected_old_url),
            ("project_id", project_id), ("device_id", expected_device_id),
        )):
            raise ManagementError("sync_binding_changed", "Expected saved binding changed")
        if old.get("automatic") or old.get("_reauth_rollback"):
            raise ManagementError("sync_binding_changed", "Binding must be manual with no staged reauthentication")
        credential = book.load(credential_thread_id)
        token = credential.get("token") if credential and credential.get("url") == origin else None
        if not isinstance(token, str) or not 20 <= len(token) <= 256 or any(c.isspace() for c in token):
            raise ManagementError("sync_identity_unverified", "Existing trusted HTTPS access is required")
        checkpoint, saved = read_checkpoint(book, old, checkpoint_namespace)
        try:
            with _http_client(base_url=origin, follow_redirects=False, trust_env=False, timeout=10,
                              headers={"Authorization": "Bearer " + token}) as http:
                session = http.get("/api/session")
                session.raise_for_status()
                if session.json().get("user") != expected_tenant:
                    raise ValueError("different tenant")
                response = http.get("/api/projects/" + project_id + "/thread")
                response.raise_for_status()
                if response.json().get("id") != project_id:
                    raise ValueError("different project")
                metadata = http.get("/api/projects/" + project_id + "/metadata")
                metadata.raise_for_status()
                records = validate_document(metadata.json()["document"])["whiteboard"]
                history = saved["whiteboard"]
                if not history or any(records.get(key) != value for key, value in history.items()):
                    raise ValueError("different lineage")
        except (HTTPError, KeyError, TypeError, ValueError, SyncError):
            raise ManagementError("sync_identity_unverified", "HTTPS tenant, project or saved lineage not verified") from None
        with book._mutation(thread_id):
            core.store.get_thread(thread_id)
            if (book.load(thread_id) != old or book.load(credential_thread_id) != credential
                    or root_identity(old) != checkpoint["root_identity"]):
                raise ManagementError("sync_binding_changed", "Binding changed during verification")
            new_id = secrets.token_hex(16)
            # One atomic config replacement. Neither checkpoint DB is altered.
            _write(book.root / (thread_id + ".json"), {
                **old, "config_id": new_id, "url": origin, "token": token,
                "_checkpoint": checkpoint,
                "_reauth_rollback": {"config_id": old["config_id"], "url": old["url"], "token": old.get("token")},
            })
    return {"thread_id": thread_id, "config_id": new_id, "project_id": project_id,
            "device_id": old["device_id"], "state": "staged"}


def rollback(core, *, thread_id, expected_config_id, expected_previous_config_id):
    """Restore prior access while no synchronization has been admitted."""
    from threaddesk.server_sync.desktop import BindingBook, _write

    book = BindingBook(core)
    with book.sync_lease(thread_id), book._mutation(thread_id):
        current = book.load(thread_id)
        previous = current.get("_reauth_rollback") if current else None
        if (not previous or current["config_id"] != expected_config_id
                or previous["config_id"] != expected_previous_config_id):
            raise ManagementError("sync_binding_changed", "Expected staged binding changed")
        if current.get("_reauth_started"):
            raise ManagementError("sync_rollback_unavailable", "A synchronization already claimed this binding")
        anchor = current["_checkpoint"]
        observed, _ = read_checkpoint(book, current, anchor["namespace"])
        if observed != anchor:
            raise ManagementError("sync_checkpoint_unverified", "Saved project or checkpoint changed")
        original = {key: value for key, value in current.items()
                    if key not in {"_checkpoint", "_reauth_rollback"}}
        new_id = secrets.token_hex(16)
        original.update(url=previous["url"], token=previous["token"], config_id=new_id)
        _write(book.root / (thread_id + ".json"), original)
    return {"thread_id": thread_id, "config_id": new_id, "state": "rolled_back"}


def claim_sync(book, thread_id, config):
    """Called under the lease before either sync path can perform an effect."""
    if config.get("_reauth_rollback") and not config.get("_reauth_started"):
        with book._mutation(thread_id):
            if book.load(thread_id) != config:
                raise ManagementError("sync_binding_changed", "Staged binding changed")
            previous_id = config["_reauth_rollback"]["config_id"]
            book.update(thread_id, {
                "_reauth_started": True, "_reauth_rollback": {"config_id": previous_id},
            }, config_id=config["config_id"])
