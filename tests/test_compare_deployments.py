"""Deployment inventory uses temporary Git fixtures, never live SSH or GitHub."""
import importlib.util
import json
from pathlib import Path
import plistlib
import subprocess

import pytest

SPEC = importlib.util.spec_from_file_location(
    "compare_deployments", Path(__file__).resolve().parents[1] / "scripts/compare_deployments.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)
A, B = "a" * 40, "b" * 40


def test_public_heads_only(monkeypatch):
    def fake(argv, cwd, *, public):
        assert public and cwd == Path("/")
        assert argv[-5:] == ["ls-remote", "--heads", check.REPO, "refs/heads/main", "refs/heads/topic"]
        assert "credential.helper=" in argv and not any("@" in arg for arg in argv)
        return f"{A}\trefs/heads/main\n{B}\trefs/heads/not-requested"
    monkeypatch.setattr(check, "run", fake)
    refs = check.github({"topic"})
    assert refs["main"]["commit"] == A
    assert "error" in refs["topic"] and len(refs) == 2


def test_server_is_fixed_and_strict(monkeypatch):
    def fake(argv, cwd):
        assert argv[0] == "ssh" and argv[-2] == "netcup-daniel"
        assert "-oBatchMode=yes" in argv and "-oStrictHostKeyChecking=yes" in argv
        assert "-oUpdateHostKeys=no" in argv and "-oForwardAgent=no" in argv
        link = "/home/daniel/.local/share/threaddesk-server-20261107/current"
        assert argv[-1] == f"readlink -- {link} && cat -- {link}/INSTALLED-COMMIT && readlink -- {link}"
        return f"releases/one\n{A}releases/one"
    monkeypatch.setattr(check, "run", fake)
    assert check.server()["commit"] == A


@pytest.mark.parametrize("response", [None, "bad", f"one\n{A}\ntwo", "one\ninvalid\none"])
def test_failed_or_changed_server_is_unknown(monkeypatch, response):
    monkeypatch.setattr(check, "run", lambda *args: response)
    row = check.server()
    assert "error" in row and "commit" not in row


def test_bundle_requires_explicit_commit(tmp_path):
    info = tmp_path / "Contents" / "Info.plist"
    info.parent.mkdir()
    data = dict(CFBundleIdentifier="de.netzwerkpunkt.threaddesk.tauri", CFBundleShortVersionString="0.2.2")
    info.write_bytes(plistlib.dumps(data))
    assert "commit" not in check.mac_bundle(tmp_path)
    info.write_bytes(plistlib.dumps(dict(data, ThreadDeskSourceCommit=A)))
    assert check.mac_bundle(tmp_path)["commit"] == A
    info.write_bytes(plistlib.dumps(dict(data, CFBundleIdentifier="invalid", ThreadDeskSourceCommit=A)))
    assert "error" in check.mac_bundle(tmp_path)


def test_git_branch_dirty_and_worktree_without_writes(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
            cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "base")
    base = git("rev-parse", "HEAD")
    git("checkout", "-qb", "feature/check")
    git("commit", "--allow-empty", "-qm", "branch")
    head = git("rev-parse", "HEAD")
    git("remote", "add", "origin", check.REPO)
    git("config", "branch.feature/check.remote", "origin")
    git("config", "branch.feature/check.merge", "refs/heads/feature/check")
    other = tmp_path.parent / (tmp_path.name + " detached")
    git("worktree", "add", "--detach", str(other), base)
    try:
        private = tmp_path / "untracked-do-not-print"
        private.write_text("not included")
        before = (tmp_path / ".git/index").stat().st_mtime_ns
        monkeypatch.setattr(check, "mac_bundle", lambda: dict(location="mac", commit=head))
        monkeypatch.setattr(check, "server", lambda: pytest.fail("SSH must be opt-in"))
        monkeypatch.setattr(check, "github", lambda names: {
            "main": {"commit": base}, "feature/check": {"commit": head}})
        report = check.collect(tmp_path)
        assert not report["incomplete"] and report["differences"]
        first, second = report["worktrees"]
        assert first["dirty"] and first["tracking"] == "feature/check"
        assert first["comparisons"][0]["only_here"] == 1
        assert first["comparisons"][1]["state"] == "same"
        assert second["branch"] is None and not second["dirty"]
        assert first["affected_projects"] == ["ThreadDesk"]
        assert private.name not in json.dumps(report)
        assert "lokale Änderungen" in check.readable(report)
        assert before == (tmp_path / ".git/index").stat().st_mtime_ns
        assert git("rev-parse", "HEAD") == head
        assert check.comparison(tmp_path, head, B, "unknown")["state"] == "different"
        git("remote", "set-url", "origin", "https://example.invalid/another/repo")
        assert check.tracking(tmp_path, "feature/check") is None
    finally:
        import shutil
        shutil.rmtree(other)


def test_offline_never_calls_network(monkeypatch):
    monkeypatch.setattr(check, "worktrees", lambda *args: [dict(location="test", commit=A, dirty=False)])
    monkeypatch.setattr(check, "mac_bundle", lambda: dict(location="mac", commit=A))
    monkeypatch.setattr(check, "run", lambda *args: pytest.fail("unexpected process"))
    report = check.collect(offline=True, with_server=True)
    assert not report["server_checked"] and not report["differences"] and not report["incomplete"]
    monkeypatch.setattr(check, "mac_bundle", lambda: dict(location="mac", error="missing"))
    assert check.collect(offline=True)["incomplete"]
