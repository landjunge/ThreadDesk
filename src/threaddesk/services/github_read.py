"""Read-only Family comparison through the logged-in GitHub CLI."""
from __future__ import annotations

import json
import os
import re
import subprocess
from urllib.parse import urlencode

_UNAVAILABLE = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError)


def _get(repo: str, resource: str):
    # Same connector as scripts/status_check.py. Never propagate gh diagnostics
    # (including URLs or credentials) to a thread, a log entry or the UI.
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "--method", "GET", f"repos/{repo}/{resource}"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"},
        check=True, timeout=6,
    )
    return json.loads(result.stdout)


def _checks(repo: str, sha: str) -> str:
    runs = _get(repo, f"commits/{sha}/check-runs?per_page=100")
    status = _get(repo, f"commits/{sha}/status")
    if status["sha"] != sha or runs["total_count"] != len(runs["check_runs"]):
        return "unknown"
    states = []
    for run in runs["check_runs"]:
        if run["head_sha"] != sha:
            return "unknown"
        states.append(run["conclusion"] if run["status"] == "completed" else "pending")
    if status["total_count"]:
        states.append(status["state"])
    if any(s in {"failure", "error", "timed_out", "cancelled", "action_required", "startup_failure"} for s in states):
        return "failure"
    if "pending" in states:
        return "pending"
    if "success" in states and all(s in {"success", "neutral", "skipped"} for s in states):
        return "success"
    return "unknown"


def _pulls(repo: str, branch: str, known: bool) -> list:
    # Never submit an unpublished local branch. For deleted branches only
    # narrow the query once the remote itself has supplied that name.
    if not known:
        recent = _get(repo, "pulls?state=all&per_page=100")
        if not any(row["head"]["ref"] == branch for row in recent):
            if len(recent) >= 100:
                raise ValueError("Incomplete pull request history")
            return []
    query = urlencode({"head": f"{repo.split('/')[0]}:{branch}", "state": "all", "per_page": 100})
    rows = _get(repo, "pulls?" + query)
    if not isinstance(rows, list) or len(rows) >= 100:
        raise ValueError("Incomplete pull request response")
    return rows


def lookup(repo: str, branch: str, sha: str) -> dict[str, str]:
    """Compare the verified local checkout with remote heads, PR and CI."""
    result = dict(pushed="unknown", pr="unknown", checks="unknown", merged="unknown", pr_state="unknown")
    if not re.fullmatch(r"landjunge/[A-Za-z0-9_-]+", repo) or not re.fullmatch(r"[a-f0-9]{40}", sha) or not branch:
        return result
    try:
        refs = _get(repo, "git/matching-refs/heads/")
        heads = [r["object"]["sha"] for r in refs if r["ref"] == f"refs/heads/{branch}"]
        if len(heads) > 1:
            result["pushed"] = "ambiguous"
            return result
        if heads == [sha]:
            result["pushed"] = "yes"
        elif heads:
            result["pushed"] = "diverged"
        else:
            result["pushed"] = "missing"
        matches = [
            p for p in _pulls(repo, branch, bool(heads))
            if p["base"]["repo"]["full_name"] == repo
            and (p["head"]["repo"] or {}).get("full_name") == repo
            and p["head"]["ref"] == branch and p["head"]["sha"] == sha
        ]
        if len(matches) == 1:
            pr = matches[0]
            merged = bool(pr["merged_at"])
            state = "merged" if merged else {"open": "open", "closed": "closed"}[pr["state"]]
            result["pr"] = f"#{int(pr['number'])}"
            result["pr_state"] = state
            result["merged"] = "yes" if merged else "no"
            if heads != [sha]:
                result["pushed"] = "via_pr"
        elif matches:
            result["pr"] = "ambiguous"
        else:
            result["pr"] = "missing"
        if matches or heads == [sha]:
            result["checks"] = _checks(repo, sha)
    except _UNAVAILABLE:
        pass  # Keep only individually verified values.
    return result
