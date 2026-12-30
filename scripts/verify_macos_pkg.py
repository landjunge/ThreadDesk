"""Audit the assembled flat installer without installing or launching the desktop."""
import hashlib
import json
import plistlib
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

BINARIES = {
    "ThreadDesk.app/Contents/MacOS/ThreadDesk",
    "ThreadDesk.app/Contents/Resources/bin/ThreadDeskServer",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inventory(root):
    result = {}
    for p in (root, *root.rglob("*")):
        name = p.relative_to(root).as_posix()
        mode = p.lstat().st_mode
        require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), name)
        require(name == "." or name.split("/")[0] == "ThreadDesk.app", name)
        expected = 0o755 if stat.S_ISDIR(mode) or name in BINARIES else 0o644
        require(stat.S_IMODE(mode) == expected, f"Unexpected permissions on {name}")
        result[name] = (mode, hashlib.sha256(p.read_bytes()).digest() if p.is_file() else None)
    return result


def verify_bom(text, expected):
    seen = set()
    for line in text.splitlines():
        path, mode, uid, gid = line.split("\t")
        name = path.removeprefix("./")
        require(name in expected and name not in seen, path)
        require(int(mode, 8) == expected[name][0], f"BOM mode {path}")
        require(uid == "0" and gid in ("0", "80"), f"BOM owner {path}")
        seen.add(name)
    require(seen == set(expected), "Incomplete BOM")


def verify(pkg, root, commit, arch):
    info = plistlib.loads((root / "ThreadDesk.app/Contents/Info.plist").read_bytes())
    version = info["CFBundleShortVersionString"]
    chip = {"arm64": "AppleSilicon", "x86_64": "Intel"}[arch]
    require(pkg.name == f"ThreadDesk-{version}-macOS-{chip}.pkg", "Wrong filename")
    require(info["ThreadDeskSourceCommit"] == commit, "Wrong commit")
    require(info["CFBundleIdentifier"] == "de.netzwerkpunkt.threaddesk.tauri", "Wrong bundle")
    expected = inventory(root)
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        dest = Path(temp) / "expanded"
        subprocess.run(["pkgutil", "--expand-full", pkg, dest], check=True)
        meta = ET.parse(dest / "PackageInfo").getroot()
        require(meta.get("identifier") == "de.netzwerkpunkt.threaddesk.pkg"
                and meta.get("install-location") == "/Applications"
                and meta.get("version") == version, "Invalid destination or identity")
        require(not (dest / "Scripts").exists() and meta.find(".//scripts") is None
                and not meta.findall(".//relocate/*"), "Unexpected scripts or relocation")
        verify_bom(subprocess.check_output(["lsbom", "-p", "fmug", dest / "Bom"], text=True), expected)
        payload = dest / "Payload"
        require(inventory(payload) == expected, "Payload differs from staging")
        app = payload / "ThreadDesk.app"
        require((app / "Contents/Resources/LICENSE").read_bytes() == Path("LICENSE").read_bytes(), "License")
        for binary in BINARIES:
            require(subprocess.check_output(["lipo", "-archs", payload / binary],
                                            text=True).strip() == arch, binary)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        subprocess.run([app / "Contents/Resources/bin/ThreadDeskServer", "--self-test"],
                       check=True, timeout=120)


if __name__ == "__main__":
    if sys.argv[1] == "--fingerprint":
        entries = inventory(Path(sys.argv[2]))
        rows = sorted((name, content.hex() if content else None) for name, (_, content) in entries.items())
        print(hashlib.sha256(json.dumps(rows).encode()).hexdigest())
    else:
        verify(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
