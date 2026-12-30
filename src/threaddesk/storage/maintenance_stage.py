"""Private detached staging. Only the owner of the supervised cut may accept it."""

from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3

from threaddesk.storage.maintenance_window import Cut
from threaddesk.storage.portable_stream import scan, copy_hash
from threaddesk.storage.workspace_backup import _SourceTree, _stamp


@dataclass(frozen=True)
class Receipt:
    cut: Cut
    source: Path
    raw: Path
    manifest: bytes


def inventory(tree):
    return scan(tree, lambda _: True, lambda _: True, max_entries=200000)


def stage(source, dest, validate, *, server=False, limit=8 * 1024**3):
    """Use a fresh private destination outside the source. Never follow links."""
    validate()
    source = Path(source)
    if (
        source.resolve(strict=True) != source
        or dest.resolve() != dest
        or source in dest.parents
    ):
        raise ValueError("Noncanonical or nested stage")
    dest.mkdir(mode=0o700)
    data = dest / "data"
    data.mkdir(mode=0o700)
    checks = {}
    with _SourceTree(source) as tree:
        root = _stamp(os.fstat(tree.fd))
        files, links, dirs = inventory(tree)
        if server and links:
            raise ValueError("Server link")
        for relative in dirs:
            (data / relative).mkdir(mode=0o700)
        for relative, expected in files.items():
            validate()
            with tree.open(relative, expected) as incoming:
                if os.fstat(incoming.fileno()).st_nlink != 1:
                    raise ValueError("Hardlinked input")
                with (data / relative).open("xb") as out:
                    record = copy_hash(incoming, out, limit=limit)
                    limit -= record["size"]
                    checks[relative] = record
        if inventory(tree) != (files, links, dirs) or _stamp(os.fstat(tree.fd)) != root:
            raise ValueError("Changed source")
        tree._check_root()
    result = dict(
        files=checks,
        directories=sorted(dirs),
        links={k: dict(target=v["target"]) for k, v in links.items()},
        server=server,
    )
    manifest = json.dumps(result, sort_keys=True).encode()
    (dest / "inventory.json").write_bytes(manifest)
    validate()
    return Receipt(validate, source, dest, manifest)


def working_copy(raw, target, receipt):
    """Check raw bytes against the out-of-band receipt. Modify only a new copy."""
    if (
        not receipt.cut.confirmed
        or receipt.raw != raw
        or receipt.source in target.parents
    ):
        raise ValueError("Unconfirmed stage or unsafe destination")
    expected = json.loads(receipt.manifest)
    with _SourceTree(raw) as receipt_tree:
        name = "inventory.json"
        info = receipt_tree.info(name)
        if receipt_tree.read(name, info, limit=64 * 1024**2) != receipt.manifest:
            raise ValueError("Receipt mismatch")
    if target.resolve() != target or raw in target.parents:
        raise ValueError("Separate target required")
    target.mkdir(mode=0o700)
    with _SourceTree(raw / "data") as tree:
        files, links, dirs = inventory(tree)
        if (
            links
            or sorted(dirs) != expected["directories"]
            or set(files) != set(expected["files"])
        ):
            raise ValueError("Staging inventory mismatch")
        for name in dirs:
            (target / name).mkdir(mode=0o700)
        for name, stamp in files.items():
            record = expected["files"][name]
            with tree.open(name, stamp) as source, (target / name).open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                if copy_hash(source, out, limit=record["size"]) != record:
                    raise ValueError("Staging hash mismatch")
    if expected["links"]:
        info = target / ".profile-info.json"
        value = json.loads(info.read_text()) if info.exists() else {}
        saved = value.setdefault("inert_symlinks", {})
        if set(saved).intersection(expected["links"]):
            raise ValueError("Ambiguous link provenance")
        saved.update(expected["links"])
        info.write_text(json.dumps(value))
    for name in files:
        # Never interpret a user's arbitrary attachment as an operational database.
        parts = Path(name).parts
        if not (
            expected["server"]
            and len(parts) == 4
            and parts[0] == "users"
            and parts[2] == "sync"
        ):
            continue
        if parts[-1] in (
            "sync.sqlite3-wal",
            "sync.sqlite3-shm",
            "sync.sqlite3-journal",
        ):
            if name.rsplit("-", 1)[0] not in files:
                raise ValueError("Orphan journal")
        if parts[-1] != "sync.sqlite3":
            continue
        path = target / name
        # The wal-index contains transient lock state. SQLite rebuilds it from
        # the verified database and WAL on the detached working copy only.
        Path(str(path) + "-shm").unlink(missing_ok=True)
        with closing(
            sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)
        ) as db:
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise ValueError("Checkpoint busy")
            if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise ValueError("Journal mode")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Integrity check failed")
    return target
