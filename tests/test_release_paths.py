"""No process launch from a bundle, package download, systemd or real installation."""
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
A, B = "a" * 40, "b" * 40


def bundle(path, pin):
    contents = path / "Contents"
    for rel in ("MacOS/ThreadDesk", "Resources/bin/ThreadDeskServer"):
        binary = contents / rel
        binary.parent.mkdir(parents=True)
        binary.write_text(pin + rel)
        binary.chmod(0o700)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": "de.netzwerkpunkt.threaddesk.tauri",
        "CFBundleExecutable": "ThreadDesk", "CFBundleShortVersionString": "0.2.2",
        "ThreadDeskSourceCommit": pin}))
    return path


def test_mac_install_update_recheck_and_fallback(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import mac_bundle_plan as mac
    base = tmp_path.resolve()
    apps = base / "Applications"
    apps.mkdir()
    target = apps / "ThreadDesk.app"
    backup = base / "rollback/original"
    backup.parent.mkdir()
    bundle(apps / "ThreadDesk.app.old-main.build", A)
    old = bundle(base / "one.app", A)
    new = bundle(base / "two.app", B)
    assert mac.plan(old, A, applications=apps)["action"] == "install"
    shutil.copytree(old, target)
    prior = mac.identity(target)
    assert mac.plan(new, B, applications=apps, previous=prior)["action"] == "replace"
    target.rename(backup)
    shutil.copytree(new, target)
    current = mac.identity(target)
    with pytest.raises(ValueError, match="changed"):
        mac.plan(new, B, applications=apps, previous=prior)
    assert mac.plan(new, B, applications=apps, previous=current)["action"] == "unchanged"
    assert mac.plan(backup, A, applications=apps, previous=current, rollback=prior)["action"] == "replace"
    with pytest.raises(ValueError, match="Rollback copy"):
        mac.plan(backup, A, applications=apps, previous=current, rollback=current)
    target.rename(base / "retained")
    backup.rename(target)
    assert mac.identity(target) == prior
    server = old / "Contents/Resources/bin/ThreadDeskServer"
    server.write_text("changed")
    with pytest.raises(ValueError, match="Different binaries"):
        mac.plan(old, A, applications=apps, previous=prior)
    server.unlink()
    server.symlink_to(new / "Contents/Resources/bin/ThreadDeskServer")
    with pytest.raises(ValueError, match="aliased executable"):
        mac.plan(old, A, applications=apps, previous=prior)


@pytest.fixture
def installer(tmp_path):
    base = tmp_path.resolve()
    tools = base / "tools"
    tools.mkdir()
    # Stand-ins for the build steps. Inspect actual paths passed by install.sh.
    for name, body in {
        "git": 'case "$3" in rev-parse) echo ' + B + ';; status) exit 0;; *) exit 2;; esac',
        "python3": '''if [ "$1" != -m ]; then exec "$INTERPRETER" "$@"; fi
test "$2" = venv
mkdir -p "$3/bin"
printf '#!/bin/sh\\nexit 0\\n' > "$3/bin/python"
cp "$3/bin/python" "$3/bin/threaddesk-server"
chmod 700 "$3/bin/"*''',
    }.items():
        tool = tools / name
        tool.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        tool.chmod(0o700)

    def invoke(*args):
        return subprocess.run(["sh", ROOT / "packaging/server/install.sh", *args],
                              env={"HOME": str(base), "INTERPRETER": sys.executable,
                                   "PATH": str(tools) + os.pathsep + "/usr/bin:/bin"},
                              capture_output=True, text=True)
    return base, invoke


def test_fresh_no_existing_prefix_or_second_data_root(installer):
    home, invoke = installer
    prefix = home / ".local/share/threaddesk-server"
    origin = "https://example.invalid"
    result = invoke(prefix, origin)
    assert result.returncode == 0, result.stderr
    unit = (prefix / "threaddesk-server.service").read_text()
    assert f"--data-dir {prefix}/data " in unit
    assert (prefix / "data").stat().st_mode & 0o077 == 0
    assert invoke(prefix, origin).returncode
    managed = prefix.with_name("threaddesk-server-20261107")
    prefix.rename(managed)
    assert invoke(prefix, origin).returncode
    assert not prefix.exists()


def test_managed_stage_preserves_data_and_pointer(installer):
    home, invoke = installer
    base = home / ".local/share/threaddesk-server-20261107"
    base.mkdir(parents=True, mode=0o700)
    data = base / "data"
    data.mkdir(mode=0o700)
    marker = data / "retained"
    marker.write_bytes(b"untouched")
    releases = base / "releases"
    releases.mkdir(mode=0o700)
    active = releases / A / "venv/bin/threaddesk-server"
    active.parent.mkdir(parents=True)
    active.touch(mode=0o700)
    current = base / "current"
    current.symlink_to("releases/" + A)
    assert invoke(base, "https://example.invalid").returncode
    assert invoke(base / "releases/bad", "https://example.invalid").returncode
    result = invoke("--stage-release", base)
    assert result.returncode == 0, result.stderr
    staged = releases / B
    assert (staged / "INSTALLED-COMMIT").read_text().strip() == B
    assert not (staged / "data").exists()
    assert not (base / "threaddesk-server.service").exists()
    assert current.resolve() == releases / A
    assert invoke("--stage-release", base).returncode
    for pin in (B, A):
        link = base / "test-pointer"
        link.symlink_to("releases/" + pin)
        link.replace(current)
        assert current.resolve() == releases / pin
        assert (current / "venv/bin/threaddesk-server").is_file()
        assert marker.read_bytes() == b"untouched"
    data.rename(base / "original")
    data.symlink_to(base / "original")
    assert invoke("--stage-release", base).returncode


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS desktop")
def test_operator_requires_real_profile_directory(tmp_path):
    root = tmp_path.resolve()
    (root / "threads").mkdir()
    root.chmod(0o700)
    backend = ROOT / "packaging/swiftui/Sources/Backend.swift"
    code = backend.read_text() + """
let root = URL(fileURLWithPath: ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"]!)
guard Backend.operatorRoot == nil else { exit(2) }
guard Backend.checkedOperatorRoot(root) != nil else { exit(2) }
let threads = root.appendingPathComponent("threads")
let other = root.appendingPathComponent("elsewhere")
try FileManager.default.moveItem(at: threads, to: other)
try FileManager.default.createSymbolicLink(at: threads, withDestinationURL: other)
guard Backend.checkedOperatorRoot(root) == nil else { exit(2) }
"""
    subprocess.run(["/usr/bin/swift", "-module-cache-path", str(root / "modules"), "-"],
                   input=code, text=True, check=True, timeout=100,
                   env={**os.environ, "HOME": str(root), "TD_SWIFT_TEST_HOME": str(root)})
