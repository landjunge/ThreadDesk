"""Check the exact native release set, or one independently shipped Mac installer."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def verify(root: Path, commit: str, chip=None) -> None:
    systems = {"Intel": "x86_64", "AppleSilicon": "arm64"}
    if chip is not None and chip not in systems:
        raise ValueError("Unknown architecture")
    files = list(root.iterdir())
    if any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError("Expected regular files")
    packages = [p for p in files if p.suffix == ".pkg"]
    if not packages or any(not Path(str(p) + ".build.json").is_file() for p in packages):
        raise ValueError("Missing Mac installer")
    version = json.loads(Path(str(packages[0]) + ".build.json").read_text())["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?", version):
        raise ValueError("Invalid version")
    expected = {f"ThreadDesk-{version}-macOS-{key}.pkg": arch for key, arch in systems.items()
                if not chip or key == chip}
    if not chip:
        expected["ThreadDesk-Windows.exe"] = "AMD64"
    if {p.name for p in files} != {name + s for name in expected for s in ("", ".sha256", ".build.json")}:
        raise ValueError("Missing or unexpected release files")
    for name, arch in expected.items():
        path = root / name
        receipt = json.loads((root / (name + ".build.json")).read_text())
        with path.open("rb") as stream:
            if name.endswith(".pkg") and stream.read(4) != b"xar!":
                raise ValueError("Not a flat PKG")
            stream.seek(0)
            hasher = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(block)
            digest = hasher.hexdigest()
        checksum = (root / (name + ".sha256")).read_text().strip()
        system = "Windows" if name.endswith(".exe") else "Darwin"
        if (receipt["source_commit"] != commit or receipt["file"] != name
                or receipt["version"] != version or receipt["sha256"] != digest
                or receipt["bytes"] != path.stat().st_size or receipt["architecture"] != arch
                or receipt["system"] != system or checksum != f"{digest}  {name}"):
            raise ValueError("Artifact receipt does not match: " + name)
    print("Native downloads match the tested source and checksums.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--chip", choices=("Intel", "AppleSilicon"))
    args = parser.parse_args()
    verify(args.directory, args.commit, args.chip)
