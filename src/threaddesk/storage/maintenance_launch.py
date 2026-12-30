"""Operator-built, isolated launch set. Never edits installed launchers."""

from __future__ import annotations

import hashlib
import os
import runpy
import shlex
import sqlite3
import sys
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path

from .maintenance import ENV, binding, participant


def birth(pid):
    """Match the kernel start identity, including on PID reuse."""
    if sys.platform == "darwin":
        import ctypes
        import struct

        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        raw = ctypes.create_string_buffer(136)
        if lib.proc_pidinfo(pid, 3, 0, raw, 136) != 136:
            raise RuntimeError("Missing process generation")
        seconds, micros = struct.unpack_from("=QQ", raw.raw, 120)
        return f"{seconds}.{micros:06d}"
    if sys.platform.startswith("linux"):
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    raise RuntimeError("Unsupported host")


def fingerprint(path):
    path = Path(path)
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Noncanonical launch file")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _db(domain):
    directory = Path(domain.split(":", 2)[2])
    if binding(directory) != domain:
        raise ValueError("Replaced domain")
    db = directory / "starts.db"
    if db.is_symlink() or db.stat().st_nlink != 1:
        raise ValueError("Invalid generation store")
    return sqlite3.connect(db.as_uri() + "?mode=rw", uri=True, timeout=1)


@contextmanager
def registered(domain, role):
    if os.getenv(ENV) != domain:
        raise RuntimeError("Launch domain changed")
    pid = os.getpid()
    started = birth(pid)
    with participant(), closing(_db(domain)) as db, db:
        db.execute("INSERT INTO active VALUES (?,?,?)", (pid, started, role))
        db.execute("UPDATE state SET generation=generation+1")
    try:
        yield
    finally:
        with participant(), closing(_db(domain)) as db, db:
            if (
                db.execute(
                    "DELETE FROM active WHERE pid=? AND started=? AND role=?",
                    (pid, started, role),
                ).rowcount
                != 1
            ):
                raise RuntimeError("Lost launch record")
            db.execute("UPDATE state SET generation=generation+1")


def launch(spec, role):
    """Run in the actual writer, including -I. Never hold SH over watch sleep or a runner."""
    domain = spec["domain"]
    os.environ[ENV] = domain
    os.environ["THREADDESK_HOME"] = spec["workspace"]
    os.environ["THREADDESK_STORAGE"] = "json"
    with registered(domain, role):
        if role == "td":
            from threaddesk.ui.cli import main

            return main()
        fixed = {"--workspace", "--matrix-thread", "--runtime"}
        if any(
            arg.startswith("--") and any(k.startswith(arg.split("=")[0]) for k in fixed)
            for arg in sys.argv[1:]
        ):
            raise ValueError("Operator-owned arguments")
        if role == "bigplan-report":
            sys.argv[1:1] = ["--workspace", spec["workspace"]]
            runpy.run_path(spec["report"], run_name="__main__")
            return 0
        if role == "bigplan-delegate":
            from kirabridge.capability_routing.__main__ import main

            sys.argv[1:1] = [
                "--workspace",
                spec["workspace"],
                "--matrix-thread",
                spec["matrix"],
                "--runtime",
                spec["runtime"],
            ]
            return main()
        raise ValueError("Unknown launcher")


def build(
    folder,
    domain,
    workspace,
    *,
    delegate=None,
    retired=(),
    launch_chain=(),
    profiles=None,
):
    """Only build in a NEW private directory. Caller supplies an already verified release."""
    root = Path(__file__).resolve().parents[2]
    gate = Path(domain.split(":", 2)[2])
    if (
        binding(gate) != domain
        or folder.resolve() != folder
        or workspace.resolve(strict=True) != workspace
        or workspace in folder.parents
        or workspace == gate
        or workspace in gate.parents
    ):
        raise ValueError("Separate canonical launch roots required")
    if any(os.path.lexists(p) for p in retired):
        raise RuntimeError("Retired writer still present")
    profiles = tuple(profiles or (workspace,))
    if not any(workspace == p or p in workspace.parents for p in profiles):
        raise ValueError("Unbound writer workspace")
    for p in profiles:
        if (
            p.resolve(strict=True) != p
            or not p.is_dir()
            or p in gate.parents
            or p == gate
            or p in folder.parents
            or any(q in p.parents for q in profiles)
        ):
            raise ValueError("Invalid profile set")
    folder.mkdir(mode=0o700)
    dbpath = gate / "starts.db"
    os.close(os.open(dbpath, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(_db(domain)) as db, db:
        db.execute("CREATE TABLE state(generation INTEGER NOT NULL)")
        db.execute("INSERT INTO state VALUES(0)")
        db.execute(
            "CREATE TABLE active(pid INTEGER PRIMARY KEY,started TEXT,role TEXT)"
        )
    settings = {"domain": domain, "workspace": str(workspace)}
    scripts = {"td": sys.executable}
    paths = [
        Path(__file__).resolve(),
        root / "threaddesk/ui/cli.py",
        root / "threaddesk/storage/maintenance.py",
    ]
    paths.extend(launch_chain)
    if delegate:
        kb, python, runtime, matrix = delegate
        settings.update(
            report=str(root.parent / "scripts/agent_reports.py"),
            matrix=matrix,
            runtime=str(runtime),
        )
        scripts.update(
            {"bigplan-report": sys.executable, "bigplan-delegate": str(python)}
        )
        paths.extend(
            [
                Path(settings["report"]),
                kb / "kirabridge/capability_routing/source.py",
                kb / "kirabridge/threaddesk_maintenance.py",
            ]
        )
    for role, interpreter in scripts.items():
        if not Path(interpreter).is_absolute() or not os.access(interpreter, os.X_OK):
            raise ValueError("Launcher interpreter unavailable")
        sources = [str(root)]
        if role == "bigplan-delegate":
            sources.append(str(kb))
        code = (
            f"import sys; sys.path[:0]={sources!r}; "
            "from threaddesk.storage.maintenance_launch import launch; "
            f"sys.exit(launch({settings!r},{role!r}))"
        )
        path = folder / role
        with path.open("x") as f:
            f.write(
                "#!/bin/sh\nexec "
                + shlex.join([str(interpreter), "-IB", "-c", code])
                + ' "$@"\n'
            )
        path.chmod(0o700)
        paths.append(path)
    paths.extend(Path(x).resolve(strict=True) for x in scripts.values())
    pins = {str(p): fingerprint(p) for p in paths}
    return {
        "domain": domain,
        "files": pins,
        "interpreters": {
            str(p): Path(p).resolve(strict=True) for p in scripts.values()
        },
        "profiles": tuple((str(p), p.stat().st_dev, p.stat().st_ino) for p in profiles),
        "roles": sorted(scripts),
        "workspace": str(workspace),
        "database": [dbpath.stat().st_dev, dbpath.stat().st_ino],
        "folder": str(folder),
        "retired": tuple(map(str, retired)),
        "workspace_id": (workspace.stat().st_dev, workspace.stat().st_ino),
    }


def observe(spec, base):
    """Combine the service supervisor with the short-lived CLI generation."""
    domain = spec["domain"]
    folder = Path(spec["folder"])
    if any(Path(k).resolve(strict=True) != v for k, v in spec["interpreters"].items()):
        raise RuntimeError("Changed interpreter binding")
    if any(
        os.path.lexists(p) for p in (*spec["retired"], folder / "bigplan-loop")
    ) or any(fingerprint(p) != digest for p, digest in spec["files"].items()):
        raise RuntimeError("Unexpected launch path or release")
    for name, dev, ino in spec["profiles"]:
        p = Path(name)
        if p.resolve(strict=True) != p or (p.stat().st_dev, p.stat().st_ino) != (
            dev,
            ino,
        ):
            raise RuntimeError("Backup profile replaced")
    workspace = Path(spec["workspace"])
    if (
        workspace.resolve(strict=True) != workspace
        or (workspace.stat().st_dev, workspace.stat().st_ino) != spec["workspace_id"]
    ):
        raise RuntimeError("Workspace replaced")
    if any(birth(pid) != start for _, pid, start, _ in base.writers):
        raise RuntimeError("Service process replaced")
    dbpath = Path(domain.split(":", 2)[2]) / "starts.db"
    if [dbpath.stat().st_dev, dbpath.stat().st_ino] != spec["database"]:
        raise RuntimeError("Generation store replaced")
    with closing(_db(domain)) as db:
        db.execute("BEGIN")
        (generation,) = db.execute("SELECT generation FROM state").fetchone()
        active = db.execute(
            "SELECT pid,started,role FROM active ORDER BY pid"
        ).fetchall()
    for pid, started, role in active:
        if role not in spec["roles"] or birth(pid) != started:
            raise RuntimeError("Unresolved launcher exit")
    if generation < 0 or generation >= 2**63:
        raise ValueError("Invalid launch generation")
    return replace(
        base,
        profiles=spec["profiles"],
        generation=(base.generation << 64) | generation,
        launches=tuple(active),
    )
