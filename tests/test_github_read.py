"""Remote evidence must concern the exact repository, branch and commit."""
import json
import subprocess

import pytest

from threaddesk.services import github_read


REPO = "landjunge/ThreadDesk"
SHA = "a" * 40
BRANCH = "fix/one"


def pull(repo=REPO, branch=BRANCH, sha=SHA, *, merged=False):
    return {
        "number": 175, "state": "closed" if merged else "open",
        "merged_at": "2026-01-01T00:00:00Z" if merged else None,
        "base": {"repo": {"full_name": REPO}},
        "head": {"repo": {"full_name": repo}, "ref": branch, "sha": sha},
    }


def mock_gh(monkeypatch, *responses):
    calls = []
    replies = iter(responses)

    def run(args, **kwargs):
        assert args[:-1] == ["gh", "api", "--hostname", "github.com", "--method", "GET"]
        assert args[-1].startswith(f"repos/{REPO}/")
        assert kwargs["timeout"] and kwargs["check"] and kwargs["stdin"] == subprocess.DEVNULL
        calls.append(args[-1])
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(reply))

    monkeypatch.setattr(github_read.subprocess, "run", run)
    return calls


HEADS = [{"ref": f"refs/heads/{BRANCH}", "object": {"sha": SHA}}]
RUNS = {"total_count": 1, "check_runs": [{"head_sha": SHA, "status": "completed", "conclusion": "success"}]}
EMPTY_STATUS = {"total_count": 0, "sha": SHA, "state": "pending"}


@pytest.mark.parametrize("state,expected", [("success", "success"), ("error", "failure"), ("pending", "pending")])
def test_exact_pr_and_combined_status(monkeypatch, state, expected):
    calls = mock_gh(monkeypatch, HEADS, [pull()], RUNS, {"total_count": 1, "sha": SHA, "state": state})
    assert github_read.lookup(REPO, BRANCH, SHA) == {
        "pr": "#175", "pr_state": "open", "merged": "no", "pushed": "yes", "checks": expected,
    }
    assert "head=landjunge%3Afix%2Fone" in calls[1]


def test_deleted_remote_branch_with_merged_pr(monkeypatch):
    prs = [pull(merged=True)]
    mock_gh(monkeypatch, [], prs, prs, RUNS, EMPTY_STATUS)
    assert github_read.lookup(REPO, BRANCH, SHA) == {
        "pr": "#175", "pr_state": "merged", "merged": "yes", "pushed": "via_pr", "checks": "success",
    }


@pytest.mark.parametrize("prs,expected", [
    ([pull("fork/ThreadDesk"), pull(branch="other"), pull(sha="b" * 40)], "missing"),
    ([pull(), pull(merged=True)], "ambiguous"),
])
def test_never_guess_pr_or_report_incomplete_checks_as_green(monkeypatch, prs, expected):
    mock_gh(monkeypatch, HEADS, prs, dict(RUNS, total_count=101), EMPTY_STATUS)
    result = github_read.lookup(REPO, BRANCH, SHA)
    assert result["pr"] == expected
    assert result["merged"] == result["checks"] == "unknown"


def test_unpublished_local_values_stay_private(monkeypatch):
    calls = mock_gh(monkeypatch, [], [])
    assert github_read.lookup(REPO, BRANCH, SHA)["pushed"] == "missing"
    assert calls == [f"repos/{REPO}/git/matching-refs/heads/", f"repos/{REPO}/pulls?state=all&per_page=100"]


@pytest.mark.parametrize("error", [FileNotFoundError("private"), subprocess.TimeoutExpired("private", 6),
                                    subprocess.CalledProcessError(1, "private")])
def test_no_diagnostics_or_false_claims(monkeypatch, error):
    mock_gh(monkeypatch, error)
    assert set(github_read.lookup(REPO, BRANCH, SHA).values()) == {"unknown"}


def test_invalid_input_never_reaches_gh(monkeypatch):
    mock_gh(monkeypatch)
    assert set(github_read.lookup("landjunge/../other", BRANCH, SHA).values()) == {"unknown"}
    assert set(github_read.lookup(REPO, BRANCH, "main").values()) == {"unknown"}


def test_truncated_history_is_unknown(monkeypatch):
    mock_gh(monkeypatch, [], [pull(branch="other")] * 100)
    assert github_read.lookup(REPO, BRANCH, SHA)["pr"] == "unknown"
