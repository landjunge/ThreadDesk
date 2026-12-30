"""Build a private candidate overlay for known installed entry points.

Only reads launcher code from the existing tree. Never installs the overlay.
Service and legacy-process admission still belongs to the host supervisor.
"""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from .maintenance_launch import build, fingerprint, observe


def _site_tail(local, pth, tail):
    """Recognise only the two installed release layouts. Never evaluate .pth code."""
    if not tail:
        return True
    if len(tail) != 1:
        return False
    version = pth.parent.parent.name
    if not re.fullmatch(r"python3\.\d+", version):
        return False
    layouts = [
        (
            local.parent / "KiraBridge/LocalData/runtime/install/releases",
            r"[0-9][A-Za-z0-9.]*-[a-f0-9]{12}/source",
        ),
        (local / "share/kirabridge/staged", r"[a-f0-9]{12}-[A-Za-z0-9-]+/release"),
    ]
    for root, release in layouts:
        prefix = f"import site; site.addsitedir('{root}/"
        suffix = f"/.venv/lib/{version}/site-packages')"
        if re.fullmatch(re.escape(prefix) + release + re.escape(suffix), tail[0]):
            return True
    return False


def inventory(local, *, bound=None):
    """Return relative filenames, including executable backups and inner CLI paths."""
    if local.resolve(strict=True) != local:
        raise ValueError("Noncanonical installation")
    routes = {"bin/td": "td"}
    for backup in (local / "bin").glob("td.*"):
        if not backup.name.startswith("td.bak-"):
            raise ValueError("Unexpected td starter")
        routes[str(backup.relative_to(local))] = "td"
    chain = set()
    direct = sorted(local.glob("share/kiros/direct-*"))
    if not direct:
        raise ValueError("Missing direct runtime")
    for folder in direct:
        inner = folder / "env/bin/td"
        source = folder / "td/src"
        pths = list(folder.glob("env/lib/python*/site-packages/kiros-direct.pth"))
        if len(pths) != 1:
            raise ValueError("Missing or duplicate direct Python path")
        lines = pths[0].read_text().splitlines()
        if (
            lines[:2] != [str(folder / "kiros/src"), str(source)]
            or not _site_tail(local, pths[0], lines[2:])
            or (folder / "kiros/src/threaddesk").exists()
        ):
            raise ValueError("Unknown direct Python path")
        chain.add(pths[0])
        routes[str(inner.relative_to(local))] = "td"
        routes[str((source / "threaddesk/ui/cli.py").relative_to(local))] = "td"
    if bound is None and not any(
        str(d / "env/bin/td") in (local / "bin/td").read_text() for d in direct
    ):
        raise ValueError("Unrecognised td entry point")
    retired = set()
    for path in (local / "bin").glob("bigplan-*"):
        if path.name == "bigplan-loop":
            chain.add(path)
            targets = [
                Path(word)
                for word in shlex.split(path.read_text())
                if word.endswith("/bigplan_loop.py")
            ]
            if len(targets) != 1 or not targets[0].is_absolute():
                raise ValueError("Unknown loop entry point")
            retired.add(targets[0])
        elif path.name == "bigplan-report" or path.name.startswith(
            "bigplan-report.bak-"
        ):
            routes[str(path.relative_to(local))] = "bigplan-report"
        elif path.name == "bigplan-delegate":
            routes[str(path.relative_to(local))] = "bigplan-delegate"
        else:
            raise ValueError("Unexpected Bigplan starter")
    for pattern, role in (
        (
            "share/threaddesk-agent-reports/releases/*/scripts/agent_reports.py",
            "bigplan-report",
        ),
        (
            "share/threaddesk-report-runtime/releases/*/source/scripts/agent_reports.py",
            "bigplan-report",
        ),
        (
            "share/threaddesk-report-runtime/releases/*/source/src/threaddesk/ui/cli.py",
            "td",
        ),
        (
            "share/bigplan-cli-routing/releases/*/src/kirabridge/capability_routing/__main__.py",
            "bigplan-delegate",
        ),
    ):
        for p in local.glob(pattern):
            routes[str(p.relative_to(local))] = role
    if "bin/bigplan-delegate" in routes:
        active = (local / "share/bigplan-cli-routing/current").resolve(strict=True)
        if (
            str(
                (active / "src/kirabridge/capability_routing/__main__.py").relative_to(
                    local
                )
            )
            not in routes
        ):
            raise ValueError("Unknown delegate release")
        chain.add(active / "src/kirabridge/capability_routing/source.py")
    for name in routes:
        path = local / name
        if not name.endswith(".py") and not os.access(path, os.X_OK):
            raise ValueError("Non-executable launcher")
    if any(os.path.lexists(p) for p in retired):
        raise RuntimeError("Legacy loop returned")
    files = chain | {local / name for name in routes}
    return (
        routes,
        {str(p.relative_to(local)): fingerprint(p) for p in files},
        tuple(sorted(retired)),
    )


def _adapter(target, fixed):
    # The direct Python entry may have been imported in a long-lived host.
    # Run the bound writer in its own process. Never replace the importing host.
    return f"""#!/usr/bin/env python3
import subprocess
import sys

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    for key, expected in {fixed!r}.items():
        if key + "=" + expected in args:
            args.remove(key + "=" + expected)
        elif key in args:
            i = args.index(key)
            if args[i+1:i+2] != [expected]:
                raise ValueError("Mismatched binding")
            del args[i:i+2]
    return subprocess.run([{str(target)!r}, *args], check=False).returncode

if __name__ == "__main__":
    raise SystemExit(main())
"""


def candidate(local, destination, domain, workspace, *, profiles, delegate=None):
    """Use only a fresh private destination and a fresh, separate gate."""
    gate = Path(domain.split(":", 2)[2])
    if gate == local or local in gate.parents:
        raise ValueError("Separate gate required")
    if destination.resolve() != destination or any(
        p == destination or p in destination.parents for p in (*profiles, local, gate)
    ):
        raise ValueError("Separate staging destination required")
    before = inventory(local)
    routes, _, retired = before
    if any(r != "td" for r in routes.values()) and not delegate:
        raise ValueError("Bigplan runtime required")
    destination.mkdir(mode=0o700)
    spec = build(
        destination / "bound",
        domain,
        workspace,
        profiles=profiles,
        delegate=delegate,
        retired=retired,
    )
    image = destination / "image"
    for name, role in routes.items():
        path = image / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = destination / "bound" / role
        fixed = {}
        if role != "td":
            fixed["--workspace"] = str(workspace)
        if role == "bigplan-delegate":
            fixed.update(
                {"--runtime": str(delegate[2]), "--matrix-thread": delegate[3]}
            )
        with path.open("x") as handle:
            if path.suffix == ".py":
                handle.write(_adapter(target, fixed))
            else:
                handle.write("#!/bin/sh\nexec " + shlex.quote(str(target)) + ' "$@"\n')
        path.chmod(0o700)
        spec["files"][str(path)] = fingerprint(path)
    if inventory(local) != before:
        raise RuntimeError("Installation changed during staging")
    return spec, before


def check(local, prepared, supervisor, *, staged=False):
    """Never infer activation from the presence of candidate files."""
    spec, (routes, pins, retired) = prepared
    expected = dict(pins)
    if not staged:
        image = Path(spec["folder"]).parent / "image"
        for name in routes:
            expected[name] = spec["files"][str(image / name)]
    if inventory(local, bound=None if staged else spec) != (routes, expected, retired):
        raise RuntimeError("Installation incomplete or changed")
    return observe(spec, supervisor)
