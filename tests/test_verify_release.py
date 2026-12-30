import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'scripts/verify_release.py'
spec = importlib.util.spec_from_file_location('verify_release', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def artifacts(root):
    for name in ('ThreadDesk-Windows.exe', 'ThreadDesk-0.2.2-macOS-Intel.pkg', 'ThreadDesk-0.2.2-macOS-AppleSilicon.pkg'):
        body = ('xar!synthetic-' + name).encode()
        digest = hashlib.sha256(body).hexdigest()
        (root / name).write_bytes(body)
        (root / (name + '.sha256')).write_text(f'{digest}  {name}\n')
        (root / (name + '.build.json')).write_text(json.dumps({
            'version': '0.2.2', 'source_commit': 'tested-commit', 'file': name, 'bytes': len(body), 'sha256': digest,
            'system': 'Windows' if name.endswith('.exe') else 'Darwin',
            'architecture': 'arm64' if 'AppleSilicon' in name else ('AMD64' if name.endswith('.exe') else 'x86_64')}))


def test_release_matches_tested_commit_and_all_platforms(tmp_path):
    artifacts(tmp_path)
    module.verify(tmp_path, 'tested-commit')


@pytest.mark.parametrize('damage', ['commit', 'bytes', 'missing', 'architecture'])
def test_release_rejects_wrong_commit_damaged_or_missing_download(tmp_path, damage):
    artifacts(tmp_path)
    name = 'ThreadDesk-0.2.2-macOS-Intel.pkg'
    if damage == 'bytes':
        (tmp_path / name).write_bytes(b'damaged')
    elif damage == 'missing':
        (tmp_path / name).unlink()
    else:
        receipt = tmp_path / (name + '.build.json')
        data = json.loads(receipt.read_text())
        data['source_commit' if damage == 'commit' else 'architecture'] = 'wrong'
        receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        module.verify(tmp_path, 'tested-commit')


@pytest.mark.parametrize("chip", ["Intel", "AppleSilicon"])
def test_single_pkg_without_other_platforms(tmp_path, chip):
    artifacts(tmp_path)
    for file in tmp_path.iterdir():
        if chip not in file.name:
            file.unlink()
    module.verify(tmp_path, 'tested-commit', chip)
    (tmp_path / 'old.dmg').write_bytes(b"old")
    with pytest.raises(ValueError):
        module.verify(tmp_path, 'tested-commit', chip)


def test_upload_requires_exact_tag_and_acceptance_hash(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(path.parent))
    import publish_macos_pkg as publisher

    artifacts(tmp_path)
    for file in tmp_path.iterdir():
        if "Intel" not in file.name:
            file.unlink()
    pkg, = tmp_path.glob("*.pkg")
    digest = hashlib.sha256(pkg.read_bytes()).hexdigest()
    commands = []
    monkeypatch.setattr(publisher.subprocess, "run", lambda cmd, check: commands.append(cmd))
    monkeypatch.setattr(publisher.subprocess, "check_output", lambda *a, **k: "another-commit")
    with pytest.raises(ValueError):
        publisher.publish(tmp_path, "Intel", "tested-commit", digest)
    monkeypatch.setattr(publisher.subprocess, "check_output", lambda *a, **k: "tested-commit")
    with pytest.raises(ValueError):
        publisher.publish(tmp_path, "Intel", "tested-commit", "wrong")
    assert not commands
    publisher.publish(tmp_path, "Intel", "tested-commit", digest)
    assert [cmd[4] for cmd in commands] == [str(pkg) + s for s in (".build.json", ".sha256", "")]
    assert not any("--clobber" in cmd for cmd in commands)
