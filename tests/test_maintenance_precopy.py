import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import ENV, binding
from threaddesk.storage.maintenance_launch import birth, build, observe, registered
from threaddesk.storage.maintenance_precopy import Precopy
from threaddesk.storage.maintenance_window import Census, window

pytestmark = pytest.mark.skipif(
    sys.platform not in ("darwin", "linux"), reason="kernel birth identity"
)


@pytest.fixture
def case(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    base.chmod(0o700)
    gate = base / "gate"
    gate.mkdir(mode=0o700)
    domain = binding(gate)
    monkeypatch.setenv(ENV, domain)
    profile = base / "workspace"
    profile.mkdir()
    cohort = Census(
        1, (("session", os.getpid(), birth(os.getpid()), domain),), (), True
    )
    return base, profile, domain, cohort


def test_real_cli(case):
    base, profile, d, c = case
    svc = ThreadService(JsonStore(profile))
    thread = svc.create("fixture")
    spec = build(base / "bin", d, profile)
    current = lambda: observe(spec, c)
    initial = current()
    with window(d, {"session"}, current, seconds=8):
        p = subprocess.Popen(
            [
                base / "bin/td",
                "note",
                "one",
                "--id",
                thread.id,
                "--append",
                "--expected-revision",
                str(thread.revision),
                "--operation-id",
                "test-cli-123456",
            ]
        )
        with pytest.raises(subprocess.TimeoutExpired):
            p.wait(timeout=0.35)
        assert current() == initial
    assert p.wait(timeout=12) == 0
    assert svc.get(thread.id).context.notes.strip() == "one"
    assert current().generation == initial.generation + 2
    with registered(d, "td"):
        assert current().launches == ((os.getpid(), birth(os.getpid()), "td"),)
    assert not current().launches


def test_generation(case):
    base, p, d, c = case
    old = base / "retired"
    chain = base / "stub"
    chain.touch()
    spec = build(base / "bin", d, p, retired=(old,), launch_chain=(chain,))
    with pytest.raises(RuntimeError):
        observe(spec, replace(c, writers=(("session", os.getpid(), "wrong", d),)))
    old.touch()
    with pytest.raises(RuntimeError):
        observe(spec, c)
    old.unlink()
    chain.write_bytes(b"drift")
    with pytest.raises(RuntimeError):
        observe(spec, c)
    chain.write_bytes(b"")
    code = "from threaddesk.storage.maintenance_launch import registered; import os; x=registered(os.environ['THREADDESK_MAINTENANCE_DOMAIN'],'td'); x.__enter__(); os._exit(7)"
    env = dict(
        os.environ,
        PYTHONPATH=str(Path(__import__("threaddesk").__file__).resolve().parents[1]),
    )
    assert (
        subprocess.run(
            [sys.executable, "-B", "-c", code], env=env, timeout=10, check=False
        ).returncode
        == 7
    )
    with pytest.raises((OSError, RuntimeError)):
        observe(spec, c)


def test_delta(case):
    base, p, d, c = case
    spec = build(base / "bin", d, p)
    a = p / "artifacts"
    a.mkdir()
    (a / "link").symlink_to("../../outside")
    f = a / "same"
    f.write_bytes(b"old")
    stamp = f.stat()
    (p / "gone").touch()
    other = base / "other"
    other.mkdir()
    with Precopy(p, base) as obj, Precopy(other, base) as wrong:
        obj.prepare()
        wrong.prepare()
        f.write_bytes(b"new")
        os.utime(f, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        (p / "gone").rename(p / "added")
        with window(d, {"session"}, lambda: observe(spec, c), seconds=6) as cut:
            with pytest.raises(ValueError):
                wrong.finish(cut)
            index = obj.finish(cut)
            with pytest.raises(ValueError):
                obj.materialize(index, base / "premature")
        with pytest.raises(ValueError):
            obj.materialize(replace(index, metadata=b"{}"), base / "forged")
        obj.materialize(index, base / "raw")
        data = base / "raw/data"
        assert (data / "artifacts/same").read_bytes() == b"new"
        assert not os.path.lexists(data / "artifacts/link")
        assert (data / "added").exists() and not (data / "gone").exists()
        obj.file.seek(3)
        obj.file.write(b"x")
        with pytest.raises(ValueError, match="corruption"):
            obj.materialize(index, base / "bad")


def test_local_report_refresh(case):
    """Exercise the actual TD report writer independently of the KB delegate."""
    base, profile, domain, cohort = case
    root = Path(__file__).resolve().parents[1]
    with window(domain, {"session"}, lambda: cohort, seconds=8):
        process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                root / "scripts/agent_reports.py",
                "--workspace",
                profile,
                "refresh",
            ],
            cwd=base,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=0.35)
        assert not list(profile.iterdir())
    output, error = process.communicate(timeout=12)
    assert process.returncode == 0, error
    assert JsonStore(profile).get_thread(output.strip()).id == output.strip()


# This opt-in integration also needs the real KiraBridge source tree.
if "KB_PYTHON" in os.environ:

    def test_bigplan(case):
        base, p, d, c = case
        assert os.environ.get("TD_KB_TEST_SOURCE"), (
            "KB_PYTHON requires TD_KB_TEST_SOURCE"
        )
        runtime = base / "runtime"
        runtime.write_text("{}")
        spec = build(
            base / "bin",
            d,
            p,
            delegate=(
                Path(os.environ["TD_KB_TEST_SOURCE"]),
                Path(os.environ["KB_PYTHON"]),
                runtime,
                "fixture",
            ),
        )
        start = observe(spec, c)

        def run(role, *args):
            return subprocess.run(
                [base / "bin" / role, *args],
                capture_output=True,
                check=False,
                text=True,
                timeout=15,
                cwd=base,
            )

        r = run("bigplan-report", "refresh")
        assert r.returncode == 0, r.stderr
        assert "Operator-owned" in run("bigplan-report", "--work=/", "refresh").stderr
        r = run("bigplan-delegate", "--help")
        assert r.returncode == 0 and "--matrix-thread" in r.stdout, r.stderr
        r = run("bigplan-delegate", "--task", str(runtime))
        assert r.returncode == 2 and json.loads(r.stdout)["starts_model"] is False, (
            r.stderr
        )
        assert observe(spec, c).generation == start.generation + 8
