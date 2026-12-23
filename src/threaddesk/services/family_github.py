"""Family product bindings from ThreadDesk Arbeiten #209. No GitHub writes."""
from pathlib import Path
import re
import subprocess
import sys

from threaddesk import build_info

from threaddesk.core.errors import ManagementError
from threaddesk.core.models import now_iso

# Directory names are local conventions, never supplied by a thread or a caller.
PRODUCTS = {
    "ba619be9cbf4": ("landjunge/KiraBridge", "KiraBridge"),
    "8b7f304ee839": ("landjunge/ThreadDesk", "threaddesk"),
    "93f71033d45f": ("landjunge/KirOS", "KirOS"),
    "7dd7ab68ab80": ("landjunge/4AllPass", "4AllPass"),
    "f5c8bdf501ea": ("landjunge/TollGate", "tollgate"),
    "dc7564478949": ("landjunge/AgentAuthority", "agent-authority-lab"),
}


def bind(svc, args):
    """Explicit, revision-checked local enrollment through CommandApplication."""
    thread = svc.store.get_thread(args["id"])
    product = PRODUCTS.get(thread.id)
    if not product or args["repository"] != product[0]:
        raise ManagementError("validation_error", "Repository does not match product")
    extra = thread.context.extra
    if "github_repository" in extra and extra["github_repository"] != product[0]:
        raise ManagementError("validation_error", "Conflicting GitHub binding")
    if "github_repository" not in extra:
        extra["github_repository"] = product[0]
        thread.updated_at = now_iso()
        svc.store.save_thread(thread)
    return {"id": thread.id, "repository": product[0], "revision": thread.revision}


def _git(directory, *args):
    return subprocess.check_output(
        ["git", "-C", str(directory), *args], stderr=subprocess.DEVNULL,
        text=True, timeout=3,
    ).rstrip("\n")


def _installed(repo, sha):
    # A source run, staged app or another product is not installation evidence.
    if (repo == "landjunge/ThreadDesk" and getattr(sys, "frozen", False)
            and Path(sys.executable).resolve() == Path(
                "/Applications/ThreadDesk.app/Contents/Resources/bin/ThreadDeskServer")
            and build_info.SOURCE_COMMIT and "+lokal" not in build_info.BUILD_LABEL):
        return "yes" if build_info.SOURCE_COMMIT == sha else "no"
    return "unknown"


def status(thread):
    product = PRODUCTS.get(thread.id)
    result = {"id": thread.id, "state": "missing", "installed": "unknown"}
    if not product:
        return result
    repo, folder = product
    result["repository"] = repo
    saved = thread.context.extra
    if "github_repository" not in saved:
        return result
    if saved["github_repository"] != repo:
        return {**result, "state": "conflict"}
    directory = Path.home() / folder
    try:
        if Path(_git(directory, "rev-parse", "--show-toplevel")).resolve() != directory.resolve():
            return {**result, "state": "conflict"}
        origin = _git(directory, "remote", "get-url", "--all", "origin").removesuffix(".git")
        if origin not in ("https://github.com/" + repo, "git@github.com:" + repo,
                          "ssh://git@github.com/" + repo):
            return {**result, "state": "conflict"}
        branch = _git(directory, "symbolic-ref", "--quiet", "--short", "HEAD")
        sha = _git(directory, "rev-parse", "--verify", "HEAD")
        if not branch or not re.fullmatch("[0-9a-f]{40}", sha):
            return {**result, "state": "unavailable"}
        if _git(directory, "rev-parse", "--verify", "refs/heads/" + branch) != sha:
            return {**result, "state": "unavailable"}
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return {**result, "state": "unavailable"}
    from threaddesk.services.github_read import lookup
    return {**result, "state": "matched", "branch": branch, "commit": sha,
            "installed": _installed(repo, sha), **lookup(repo, branch, sha)}
