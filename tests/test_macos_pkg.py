import hashlib
import importlib.util
import io
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pkg = script("verify_macos_pkg")
downloads = script("update_readme_downloads")
prune = script("prune_old_installers")


def test_native_workflow():
    workflows = ROOT / ".github/workflows"
    for path in workflows.glob("*.yml"):
        text = path.read_text()
        assert "macos-15-intel" not in text and "hdiutil create" not in text and ".dmg" not in text
    workflow = (workflows / "desktop-build.yml").read_text()
    assert "architecture: arm64" in workflow and "workflow_dispatch:" in workflow
    assert "release/*.pkg" in workflow and ".zip" not in workflow
    shell = (ROOT / "packaging/swiftui/package.sh").read_text()
    assert "x86_64:)" in shell and "arm64:true)" in shell
    assert "--install-location /Applications" in shell and "verify_macos_pkg.py" in shell


def test_bom_and_modes(tmp_path):
    root = tmp_path / "ThreadDesk.app"
    root.mkdir(mode=0o755)
    root.chmod(0o755)
    tmp_path.chmod(0o755)
    path = root / "test"
    path.write_text("test")
    path.chmod(0o644)
    files = pkg.inventory(tmp_path)
    rows = [f"{k}\t{mode:o}\t0\t80" for k, (mode, _) in files.items()]
    text = "\n".join(rows)
    pkg.verify_bom(text, files)
    for bad in (text.replace("100644", "100600"), text.replace("\t0\t", "\t501\t"),
                text.replace("40755", "40700"), text + "\n" + rows[-1], rows[0]):
        with pytest.raises(ValueError):
            pkg.verify_bom(bad, files)
    path.chmod(0o600)
    with pytest.raises(ValueError):
        pkg.inventory(tmp_path)
    path.unlink()
    path.symlink_to("/tmp")
    with pytest.raises(ValueError):
        pkg.inventory(tmp_path)


def release(v, filenames):
    return dict(tag_name="v" + v, published_at=v, assets=[
        dict(name=f"ThreadDesk-{v}-macOS-{f}", id=n, state="uploaded", size=100,
             browser_download_url="https://example.org/" + f) for n, f in enumerate(filenames)])


def test_separate_platforms_and_legacy_links():
    old = release("0.2.2", ["Intel.dmg", "AppleSilicon.dmg"])
    new = release("0.2.3", ["Intel.pkg", "Intel.pkg.sha256", "Intel.pkg.build.json", "AppleSilicon.zip", "Intel.dmg", "ARM.pkg"])
    draft = dict(release("0.2.4", ["AppleSilicon.pkg"]), draft=True)
    chosen = downloads.td_downloads([new, old, draft])
    assert chosen["macOS Intel"][1]["name"].endswith("Intel.pkg")
    assert chosen["macOS Apple Silicon"][1]["name"].endswith("AppleSilicon.dmg")
    buttons, block = downloads.render("landjunge/ThreadDesk", chosen)
    assert 'alt="Download macOS Intel 0.2.3 · PKG"' in block
    assert 'title="ThreadDesk-0.2.3-macOS-Intel.pkg' in block
    assert "0.2.3 · PKG</text>" in buttons[Path("assets/readme/download-macos-intel.svg")]
    for page in [ROOT / "README.md", ROOT / "README.de.md"]:
        text = downloads.instructions(page.read_text(), page, chosen)
        assert "PKG" in text and "DMG" in text
    assert not prune.plan([new, old])["delete"]


def test_anonymous_verification(monkeypatch):
    url = "https://github.com/landjunge/ThreadDesk/releases/download/v1/test.pkg"
    body = b"xar!synthetic"

    def response(address, timeout):
        assert address == url
        result = io.BytesIO(body)
        result.status = 200
        result.geturl = lambda: url
        return result

    monkeypatch.setattr(downloads.urllib.request, "urlopen", response)
    asset = dict(browser_download_url=url, name="test.pkg", size=len(body),
                 digest="sha256:" + hashlib.sha256(body).hexdigest())
    assert downloads.public_pkg_ok("landjunge/ThreadDesk", "v1", asset)
    for change in (dict(size=0), dict(digest="wrong"), dict(browser_download_url="https://example.org")):
        assert not downloads.public_pkg_ok("landjunge/ThreadDesk", "v1", dict(asset, **change))
    body = b"disk-image"
    assert not downloads.public_pkg_ok("landjunge/ThreadDesk", "v1", asset)


def test_unfinished_upload_keeps_verified_download():
    old = release("0.2.2", ["Intel.dmg"])
    incomplete = release("0.2.3", ["Intel.pkg", "Intel.pkg.sha256"])
    assert downloads.td_downloads([old, incomplete])["macOS Intel"][0] == "v0.2.2"


def test_arm_repack_is_bound_to_the_tag_and_existing_archive():
    workflow = (ROOT / ".github/workflows/desktop-build.yml").read_text()
    script_text = (ROOT / "packaging/swiftui/package.sh").read_text()
    assert "inputs.reuse_022" in workflow and "fetch-depth: 0" in workflow
    assert "--arm-022" in workflow and "refs/tags/v0.2.2^{commit}" in script_text
    assert "source_commit=d393578052c217387875ec694be01c2958a9be9b" in script_text
    assert "digest=5e610329ed4e5492c2dc16407a0c26283ffa2e99500c3a5cb720a567469726da" in script_text
    assert script_text.index("shasum -a 256") < script_text.index("ditto -x -k")
    assert '"$chip" == AppleSilicon' in script_text
    assert 'git diff --exit-code "$source_commit" HEAD' in script_text
    assert '--bundle-commit "$source_commit"' in script_text


def test_mac_only_release_cannot_prune_linux_fallback(tmp_path):
    old = release("0.2.2", ["AppleSilicon.dmg"])
    server = "ThreadDesk-0.2.2-Linux-Server.tar.gz"
    old["assets"].append(dict(name=server, id=100, state="uploaded", size=1024))
    new = release("0.2.3", ["Intel.pkg", "Intel.pkg.sha256", "Intel.pkg.build.json"])
    releases = [new, old]
    assert downloads.td_downloads(releases)["Debian Server"][1]["name"] == server
    result = prune.plan(releases)
    assert ("v0.2.2", server) in {(r["tag"], r["name"]) for r in result["keep_installers"]}
    assert not result["delete"]
    (tmp_path / "README.de.md").write_text(
        "https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/" + server)
    assert "v0.2.2" in prune.pinned_tags(tmp_path)
