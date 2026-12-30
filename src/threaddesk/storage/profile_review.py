"""Offline comparison of detached JSON profiles. No server, sync or activation."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from threaddesk.server_sync.desktop import BindingBook, check_origin
from threaddesk.storage.portable_backup import export_backup, restore_backup, selected_profile
from threaddesk.storage.workspace_backup import BackupError


def _real(path):
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise BackupError("Expected a canonical path without links")
    return path


def _json_root(path):
    marker = path / "active-profile.json"
    if marker.is_symlink():
        raise BackupError("Unsafe profile selection")
    root, backend = selected_profile(_real(path))
    if backend not in (None, "json") or not _real(root / "threads").is_dir():
        raise BackupError("Expected a JSON workspace")
    return root


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise BackupError("Invalid project or thread ID")
    return value


def _snapshot(root):
    # Hash original bytes, including ordinals, authors, edit events and attachments'
    # references. Never fold entries by title, content hash or cross-host ID.
    result = {}
    for folder in ("threads", "whiteboard"):
        base = root / folder
        if not base.exists() and not base.is_symlink() and folder == "whiteboard":
            continue
        _real(base)
        for file in sorted(base.rglob("*")):
            _real(file)
            if file.is_dir() or (folder == "whiteboard" and file.name == ".append.lock"):
                continue
            if not file.is_file() or file.stat().st_nlink != 1:
                raise BackupError("Unsafe workspace entry")
            data = file.read_bytes()
            if file.suffix == ".json":
                row = json.loads(data)
                if row.get("id") != _identifier(file.stem):
                    raise BackupError("Record and filename disagree")
                if folder == "whiteboard" and row.get("thread_id") != file.parent.name:
                    raise BackupError("Whiteboard belongs to another thread")
            result[file.relative_to(root).as_posix()] = hashlib.sha256(data).hexdigest()
    return result


def _review_origins(origin, legacy_origin):
    # The offline inventory does not grant transport access, even in developer mode.
    primary = check_origin(origin)
    if not primary.startswith("https://"):
        raise BackupError("Operator review requires HTTPS")
    if legacy_origin is None:
        return {"operator": primary, "local": primary}
    # Compare literal addresses only. No DNS, client construction or URL rewriting.
    match = re.fullmatch(r"http://127[.]0[.]0[.]1:([1-9][0-9]{0,4})", legacy_origin)
    if not match or int(match[1]) > 65535:
        raise BackupError("Expected an explicit local loopback origin")
    return {"operator": primary, "local": legacy_origin}


def _check_routes(profiles, server, origins, routes):
    # Use only a closed, detached SQLite copy. Never ignore an outstanding WAL.
    index = _real(server / "sync/sync.sqlite3")
    for suffix in ("-wal", "-journal"):
        sidecar = index.with_name(index.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise BackupError("Need a consistent offline project index")
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        projects = {row[0] for row in db.execute("SELECT id FROM projects")}
    seen, targets, roots = set(), set(), set()
    for profile, thread, project, config_id, expected_root in routes:
        key = (profile, _identifier(thread))
        if key in seen or _identifier(project) in targets or profile not in ("operator", "local"):
            raise BackupError("Ambiguous binding")
        if (not isinstance(expected_root, str) or not Path(expected_root).is_absolute()
                or ".." in Path(expected_root).parts or Path(expected_root) in roots):
            raise BackupError("Ambiguous file root")
        roots.add(Path(expected_root))
        seen.add(key)
        targets.add(project)
        root = profiles[profile]
        config = BindingBook(SimpleNamespace(store=SimpleNamespace(workspace_path=root))).load(thread)
        if (not config or not config_id or config.get("config_id") != config_id
                or not expected_root or config.get("root") != expected_root
                or config.get("project_id") != project or config.get("url") != origins[profile]
                or project not in projects):
            raise BackupError("Binding does not match the reviewed assignment")
        if origins[profile].startswith("http://") and config.get("token") not in (None, ""):
            raise BackupError("Unexpected credentials on an unconfirmed legacy binding")
        for path, identity in ((root, thread), (profiles["server"], project)):
            record = _real(path / "threads" / (identity + ".json"))
            if json.loads(record.read_bytes()).get("id") != identity:
                raise BackupError("Invalid thread identity")
    for name in ("operator", "local"):
        book = BindingBook(SimpleNamespace(store=SimpleNamespace(workspace_path=profiles[name])))
        if set(book.configured_threads()) != {tid for label, tid in seen if label == name}:
            raise BackupError("Binding inventory changed")
    return sorted(projects - targets)


def rehearse(operator: Path, local: Path, account: Path, origin: str, routes: list, output: Path,
             *, account_id: str, legacy_origin: str | None = None):
    """Use only isolated copies. account is the specific data/users/<account> folder.

    routes contains independently reviewed (profile, thread, project, config_id, root) rows.
    Neither titles nor missing credentials authorize guessing a destination.
    """
    if not routes:
        raise BackupError("An explicit reviewed mapping is required")
    if account.name != _identifier(account_id) or account.parent.name != "users":
        raise BackupError("Unexpected server account")
    sources = {"operator": operator, "local": local, "server": account / "core"}
    _real(output.parent)
    paths = [_real(operator), _real(local), _real(account), output]
    if any(a == b or a in b.parents or b in a.parents
           for n, a in enumerate(paths) for b in paths[n + 1:]):
        raise BackupError("Profile, account and output paths must be separate")
    profiles = {name: _json_root(path) for name, path in sources.items()}
    origins = _review_origins(origin, legacy_origin)
    unbound = _check_routes(profiles, account, origins, routes)
    before = {name: _snapshot(root) for name, root in profiles.items()}
    groups = {}
    for name, address in origins.items():
        rows = sorted(row for row in routes if row[0] == name)
        if legacy_origin is not None and not rows:
            raise BackupError("Mixed review requires both profiles")
        payload = json.dumps([account_id, name, address, rows], separators=(",", ":")).encode()
        groups[name] = {
            "count": len(rows),
            "kind": "https" if address.startswith("https://") else "legacy_loopback_unconfirmed",
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    # Preserve the existing receipt digest for single-origin assignments.
    reviewed = json.dumps([account_id, origins if legacy_origin is not None else origin,
                           sorted(routes)], separators=(",", ":")).encode()
    output.mkdir(mode=0o700)  # exclusive, never restore over a source
    result = {"unassigned_projects": unbound, "archives": {}, "groups": groups,
              "assignment_sha256": hashlib.sha256(reviewed).hexdigest()}
    for name, root in profiles.items():
        archive = output / (name + ".zip")
        export = export_backup(SimpleNamespace(workspace_path=root), archive)
        restored = restore_backup(archive, output / name, expected_sha256=export["sha256"])
        if _snapshot(restored) != before[name]:
            raise BackupError("Thread or whiteboard changed during restore")
        result["archives"][name] = {
            "sha256": export["sha256"],
            "entries": sum(key.startswith("whiteboard/") for key in before[name]),
        }
    for name, path in sources.items():
        if _json_root(path) != profiles[name] or _snapshot(profiles[name]) != before[name]:
            raise BackupError("Source changed during rehearsal")
    if _check_routes(profiles, account, origins, routes) != unbound:
        raise BackupError("Project inventory changed")
    # Only a complete round trip gets a receipt. Private credentials are not exported.
    pending = output / ".pending.json"
    with pending.open("x", encoding="utf-8") as file:
        json.dump(result, file, sort_keys=True)
    pending.rename(output / "verified.json")
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("operator", "local", "account", "mapping", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    expected = json.loads(args.mapping.read_bytes())
    print(json.dumps(rehearse(args.operator, args.local, args.account, expected["origin"],
                              expected["routes"], args.output, account_id=expected["account_id"],
                              legacy_origin=expected.get("legacy_origin"))))
