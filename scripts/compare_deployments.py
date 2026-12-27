"""Read-only ThreadDesk deployment comparison. No fetch, checkout or login."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
from xml.parsers.expat import ExpatError

ROOT = Path(__file__).resolve().parents[1]
APP = Path("/Applications/ThreadDesk.app")
REPO = "https://github.com/landjunge/ThreadDesk.git"
REMOTE_URL = (r"^(git@github\.com:|https://github\.com/|ssh://git@github\.com/)"
              r"landjunge/[Tt]hread[Dd]esk(\.git)?$")
HOST = "netcup-daniel"
CURRENT = "/home/daniel/.local/share/threaddesk-server-20261107/current"
# Keep the server path, destination and both reads constant. No user arguments.
REMOTE_READ = (f"readlink -- {CURRENT} && cat -- {CURRENT}/INSTALLED-COMMIT "
               f"&& readlink -- {CURRENT}")
SHA = re.compile("[0-9a-f]{40}")
REF = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.\-/]{0,240}")


def run(argv, cwd, *, public=False):
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "HOME", "SSH_AUTH_SOCK")
           if k in os.environ}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", LC_ALL="C")
    if public:
        # No local URL rewrites, credential files, prompts or credential helpers.
        env.update(HOME="/var/empty", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        env.pop("SSH_AUTH_SOCK", None)
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode:
        return None
    return proc.stdout.decode("utf-8", "replace").rstrip("\n")


def git(path, *args):
    return run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                "-c", "protocol.allow=never", *args], path)


def github(branches):
    names = sorted({"main", *branches})
    output = run(["git", "-c", "credential.helper=", "-c", "http.followRedirects=false",
                  "ls-remote", "--heads", REPO, *("refs/heads/" + name for name in names)],
                 Path("/"), public=True)
    if output is None:
        return {name: {"error": "GitHub nicht erreichbar"} for name in names}
    refs = {}
    for line in output.splitlines():
        commit, _, ref = line.partition("\trefs/heads/")
        if SHA.fullmatch(commit) and ref in names:
            refs[ref] = {"commit": commit}
    return {name: refs.get(name, {"error": "Branch nicht auf GitHub gefunden"}) for name in names}


def mac_bundle(app=APP):
    info = app / "Contents" / "Info.plist"
    item = {"location": str(app)}
    try:
        if any(path.is_symlink() for path in (app, info.parent, info)) or info.stat().st_size > 1048576:
            raise ValueError
        data = plistlib.loads(info.read_bytes())
        if not isinstance(data, dict) or data.get("CFBundleIdentifier") not in (
                "de.netzwerkpunkt.threaddesk", "de.netzwerkpunkt.threaddesk.tauri"):
            raise ValueError
    except (OSError, ValueError, plistlib.InvalidFileException, TypeError, ExpatError):
        return dict(item, error="ThreadDesk-Bundle fehlt oder ist nicht lesbar")
    version = data.get("ThreadDeskProductVersion") or data.get("CFBundleShortVersionString")
    if isinstance(version, str) and re.fullmatch(r"[a-zA-Z0-9.+_-]{1,60}", version):
        item["version"] = version
    commit = data.get("ThreadDeskSourceCommit")
    if not isinstance(commit, str) or not SHA.fullmatch(commit):
        return dict(item, error="Quellcommit fehlt im Bundle")
    return dict(item, commit=commit)


def server():
    item = {"location": HOST + ":" + CURRENT}
    options = ["BatchMode=yes", "StrictHostKeyChecking=yes", "UpdateHostKeys=no",
               "ClearAllForwardings=yes", "ForwardAgent=no", "ForwardX11=no",
               "ConnectTimeout=6", "ControlMaster=no", "ControlPath=none",
               "PermitLocalCommand=no", "RemoteCommand=none", "RequestTTY=no"]
    output = run(["ssh", "-T", *(f"-o{option}" for option in options), HOST, REMOTE_READ], ROOT)
    if output is None:
        return dict(item, error="SSH oder Lesen der Serverkennung fehlgeschlagen")
    lines = output.splitlines()
    if len(lines) == 2 and lines[1][40:] == lines[0]:
        # A receipt without a final newline runs into the second readlink.
        lines = [lines[0], lines[1][:40], lines[1][40:]]
    if (len(lines) != 3 or lines[0] != lines[2] or not SHA.fullmatch(lines[1])
            or not re.fullmatch(r"[a-zA-Z0-9._/-]{1,512}", lines[0])):
        return dict(item, error="Serverkennung ungültig oder current hat gewechselt")
    return dict(item, release=lines[0], commit=lines[1])


def tracking(path, branch):
    if not branch or not REF.fullmatch(branch):
        return None
    alias = git(path, "config", "--get", f"branch.{branch}.remote")
    ref = git(path, "config", "--get", f"branch.{branch}.merge")
    if not alias or not re.fullmatch(r"[A-Za-z0-9_-]+", alias) or not ref:
        return None
    name = ref[len("refs/heads/"):]
    if not ref.startswith("refs/heads/") or not REF.fullmatch(name):
        return None
    # Ask Git to return only the matching key, never the configured URL.
    if not git(path, "config", "--name-only", "--get-regexp", rf"^remote\.{alias}\.url$", REMOTE_URL):
        return None
    return name


def inspect(path, common):
    row = {"location": str(path)}
    seen = git(path, "rev-parse", "--git-common-dir")
    if not seen or (path / seen).resolve() != common:
        return dict(row, error="Arbeitskopie fehlt oder gehört nicht zu diesem Repository")
    head = git(path, "rev-parse", "HEAD")
    if not head or not SHA.fullmatch(head):
        return dict(row, error="Kein lesbarer HEAD")
    branch = git(path, "symbolic-ref", "--short", "-q", "HEAD")
    status = git(path, "status", "--porcelain=v1", "-z", "--untracked-files=normal")
    row.update(branch=branch, tracking=tracking(path, branch), commit=head,
               dirty=None if status is None else bool(status))
    if status is None or git(path, "rev-parse", "HEAD") != head:
        row["error"] = "Status unbekannt oder HEAD während der Prüfung gewechselt"
    return row


def worktrees(root, current_only):
    common = git(root, "rev-parse", "--git-common-dir")
    if not common:
        return [{"location": str(root), "error": "Git-Repository nicht lesbar"}]
    paths = [root]
    if not current_only:
        listing = git(root, "worktree", "list", "--porcelain")
        if not listing:
            return [inspect(root, (root / common).resolve()),
                    {"location": "git worktree list", "error": "Inventar nicht lesbar"}]
        for line in listing.splitlines():
            if line.startswith("worktree "):
                path = Path(line[9:])
                if path != root and path.is_absolute():
                    paths.append(path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda p: inspect(p, (root / common).resolve()), paths))


def comparison(root, observed, reference, label):
    result = {"reference": label, "target": reference}
    if not observed or not reference:
        return dict(result, state="unknown", evidence="Commit fehlt")
    if observed == reference:
        return dict(result, state="same", evidence="gleiche Commit-ID")
    count = git(root, "rev-list", "--left-right", "--count", observed + "..." + reference)
    if not count or not re.fullmatch(r"\d+\s+\d+", count):
        return dict(result, state="different", evidence="andere Commit-ID, Historie lokal nicht belegt")
    left, right = map(int, count.split())
    return dict(result, state="different", only_here=left, only_reference=right,
                evidence=f"Lokale Historie – nur hier {left} Commits, nur bei {label} {right} Commits")


def collect(root=ROOT, *, offline=False, current_only=False, with_server=False):
    copies = worktrees(root, current_only)
    branches = {row["tracking"] for row in copies if row.get("tracking")}
    refs = {} if offline else github(branches)
    installs = [mac_bundle()]
    if with_server and not offline:
        installs.append(server())
    head = copies[0].get("commit")
    unknown = any(item.get("error") for item in refs.values())
    different = False
    active = copies[0].get("tracking")
    for item in copies + installs:
        checks = []
        if not offline:
            for ref in dict.fromkeys(["main", item.get("tracking") if item in copies else active]):
                if ref:
                    checks.append(comparison(root, item.get("commit"), refs[ref].get("commit"),
                                             "GitHub/" + ref))
        if item is not copies[0]:
            checks.append(comparison(root, item.get("commit"), head, "lokaler HEAD"))
        item["comparisons"] = checks
        changed = bool(item.get("dirty")) or any(c["state"] == "different" for c in checks)
        item["affected_projects"] = ["ThreadDesk"] if changed else []
        different |= changed
        unknown |= bool(item.get("error")) or any(c["state"] == "unknown" for c in checks)
    return dict(project="ThreadDesk", github=refs, worktrees=copies, installations=installs,
                offline=offline, server_checked=with_server and not offline,
                differences=different, incomplete=unknown)


def readable(report):
    lines = ["ThreadDesk – lesender Standabgleich"]
    if report["offline"]:
        lines.append("GitHub ausgelassen (offline)")
    for ref, row in report["github"].items():
        lines.append(f"GitHub/{ref}  {row.get('commit') or row.get('error')}")
    for item in report["worktrees"] + report["installations"]:
        detail = [item["location"], item.get("commit") or "unbekannt"]
        if "branch" in item:
            detail.append(item["branch"] or "detached HEAD")
            if not item["tracking"]:
                detail.append("kein bestätigter GitHub-Tracking-Branch")
            if item.get("dirty") is not None:
                detail.append("lokale Änderungen vorhanden" if item["dirty"] else "sauber")
        for key in ("version", "release", "error"):
            if key in item:
                detail.append(item[key])
        lines.append("  ·  ".join(detail))
        for check in item["comparisons"]:
            lines.append(f"  {check['reference']} – {check['evidence']}")
    if not report["server_checked"]:
        lines.append("Server ausgelassen")
    lines.append("Abweichungen in ThreadDesk" if report["differences"] else "Keine Abweichung festgestellt")
    if report["incomplete"]:
        lines.append("Abgleich unvollständig")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Nur lokale Git-Daten und Mac-App")
    mode.add_argument("--server", action="store_true", help="Zusätzlich die feste Serverkennung lesen")
    parser.add_argument("--current-only", action="store_true", help="Nur die Arbeitskopie des Skripts")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = collect(offline=args.offline, current_only=args.current_only, with_server=args.server)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else readable(report))
    return 2 if report["incomplete"] else int(report["differences"])


if __name__ == "__main__":
    raise SystemExit(main())
