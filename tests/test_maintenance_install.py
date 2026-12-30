"""Installed layout rehearsal. Never run or replace a discovered program."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from threaddesk.api.service import ThreadService
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import ENV, binding
from threaddesk.storage.maintenance_install import candidate, check, inventory
from threaddesk.storage.maintenance_launch import birth
from threaddesk.storage.maintenance_window import Census, window


def rehearsal(base, local, delegate=None):
    workspace = base / "work"
    gate = base / "gate"
    gate.mkdir(mode=0o700)
    domain = binding(gate)
    os.environ[ENV] = domain
    service = ThreadService(JsonStore(workspace))
    thread = service.create("fixture")
    dest = base / "candidate"
    prepared = candidate(
        local, dest, domain, workspace, profiles=(workspace,), delegate=delegate
    )
    supervisor = Census(
        1, (("service", os.getpid(), birth(os.getpid()), domain),), (), True
    )

    def current():
        return check(local, prepared, supervisor, staged=True)

    with pytest.raises(RuntimeError):
        check(local, prepared, supervisor)
    start = current()
    routes = prepared[1][0]
    count = 0
    for name, role in routes.items():
        path = dest / "image" / name
        cmd = [path] if path.suffix != ".py" else [sys.executable, "-IB", path]
        if role == "td":
            cmd.extend(["note", f"test-{count}", "--id", thread.id, "--append"])
            count += 1
        elif role == "bigplan-report":
            if path.suffix == ".py":
                cmd = [path, "--workspace=" + str(workspace)]
            cmd.append("refresh")
        else:
            cmd.extend(["--task", str(delegate[2])])
        if count == 1 and role == "td":
            with window(domain, {"service"}, current, seconds=8):
                proc = subprocess.Popen(
                    cmd,
                    cwd=base,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                with pytest.raises(subprocess.TimeoutExpired):
                    proc.wait(timeout=0.4)
                assert current() == start
            _out, err = proc.communicate(timeout=18)
            assert proc.returncode == 0, err
        else:
            result = subprocess.run(
                cmd, cwd=base, text=True, capture_output=True, timeout=18, check=False
            )
            if role == "bigplan-delegate":
                assert (
                    result.returncode == 2
                    and json.loads(result.stdout)["starts_model"] is False
                ), result.stderr
            else:
                assert result.returncode == 0, result.stderr
    assert service.get(thread.id).context.notes.split() == [
        f"test-{i}" for i in range(count)
    ]
    assert current().generation == start.generation + 2 * len(routes)
    assert not current().launches
    return prepared, supervisor


def test_installed(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    monkeypatch.setenv(ENV, "test")
    local = base / "local"
    inner = local / "share/kiros/direct-fixture"
    td = inner / "env/bin/td"
    pth = inner / "env/lib/python3.12/site-packages/kiros-direct.pth"
    module = inner / "td/src/threaddesk/ui/cli.py"
    for p in [td, local / "bin/td", module, pth]:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(td))
        p.chmod(0o700)
    pth.write_text(str(inner / "kiros/src") + "\n" + str(inner / "td/src"))
    normal = pth.read_text()
    extra = f"import site; site.addsitedir('{local}/share/kirabridge/staged/abcdef123456-fixture/release/.venv/lib/python3.12/site-packages')"
    for tail in [
        "import sys",
        extra + "; import sys",
        extra + "\nimport sys",
        "/unbound",
    ]:
        pth.write_text(normal + "\n" + tail)
        with pytest.raises(ValueError, match="Unknown direct Python path"):
            inventory(local)
    pth.write_text(normal + "\n" + extra)
    gate = local / "gate"
    gate.mkdir(mode=0o700)
    with pytest.raises(ValueError, match="Separate gate"):
        candidate(local, base / "invalid", binding(gate), base, profiles=(base,))
    assert not list(gate.iterdir())
    prepared, supervisor = rehearsal(base, local)
    for name in prepared[1][0]:
        shutil.copy(base / "candidate/image" / name, local / name)
    check(local, prepared, supervisor)
    (local / "bin/bigplan-new").touch()
    with pytest.raises(ValueError):
        check(local, prepared, supervisor)
    (local / "bin/bigplan-new").unlink()
    shutil.copy(td, local / "bin/td.bak-old")
    with pytest.raises(RuntimeError):
        check(local, prepared, supervisor)
    (local / "bin/td.bak-old").unlink()
    td.write_text("changed")
    with pytest.raises(RuntimeError):
        check(local, prepared, supervisor)
    pth.write_text("wrong")
    with pytest.raises(ValueError):
        inventory(local)


if __name__ == "__main__":
    import tempfile
    from collections import Counter

    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as h:
        base = Path(h).resolve()
        local = Path(sys.argv[1])
        delegate = None
        if "KB_PYTHON" in os.environ:
            runtime = base / "runtime.json"
            runtime.write_text("{}")
            delegate = (
                Path(os.environ["TD_KB_TEST_SOURCE"]),
                Path(os.environ["KB_PYTHON"]),
                runtime,
                "fixture",
            )
        prepared, _ = rehearsal(base, local, delegate)
        print(Counter(prepared[1][0].values()), "matched", flush=True)
    print("clean", not base.exists())
