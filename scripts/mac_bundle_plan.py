"""Read-only Mac install/update/rollback checks. Never launch or replace an app."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib

from compare_deployments import APP, SHA, mac_bundle


def identity(bundle):
    info = mac_bundle(bundle)
    if "commit" not in info or bundle.resolve(strict=True) != bundle:
        raise ValueError("Missing or aliased ThreadDesk bundle")
    contents = bundle / "Contents"
    meta = plistlib.loads((contents / "Info.plist").read_bytes())
    if (meta["CFBundleIdentifier"] != "de.netzwerkpunkt.threaddesk.tauri"
            or meta["CFBundleExecutable"] != "ThreadDesk"):
        raise ValueError("Incompatible app or preference domain")
    for key, path in (("gui", contents / "MacOS/ThreadDesk"),
                      ("server", contents / "Resources/bin/ThreadDeskServer")):
        if path.resolve(strict=True) != path or not path.is_file() or not path.stat().st_mode & 0o111:
            raise ValueError("Missing or aliased executable")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        info[key] = digest.hexdigest()
    return info


def plan(candidate, expected, *, applications=APP.parent, previous=None, rollback=None):
    """Previous is the reviewed identity at the destination, never an old sibling."""
    target = applications / APP.name
    if applications.resolve(strict=True) != applications or target.is_symlink():
        raise ValueError("Unsafe application root")
    if target in candidate.parents or candidate in target.parents or candidate == target:
        raise ValueError("Stage outside the live bundle")
    old = identity(target) if target.exists() else None
    if old != previous:
        raise ValueError("Installed bundle changed")
    new = identity(candidate)
    if not SHA.fullmatch(expected) or new["commit"] != expected:
        raise ValueError("Unexpected source commit")
    keys = ("commit", "gui", "server")
    if rollback is not None and any(rollback[key] != new[key] for key in keys):
        raise ValueError("Rollback copy differs from the original installation")
    same = old and all(old[key] == new[key] for key in keys)
    if old and old["commit"] == expected and not same:
        raise ValueError("Different binaries for the same commit")
    return {"target": str(target), "previous": old, "candidate": new,
            "action": "unchanged" if same else "replace" if old else "install"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, nargs="?")
    parser.add_argument("commit", nargs="?")
    parser.add_argument("--inspect", action="store_true", help="Print current identity and exit")
    parser.add_argument("--previous", type=Path, help="Reviewed JSON identity at /Applications")
    parser.add_argument("--rollback", type=Path, help="Original identity before the update")
    args = parser.parse_args()
    if args.inspect:
        print(json.dumps(identity(APP), indent=2))
        raise SystemExit(0)
    if not args.candidate or not args.commit:
        parser.error("Pass candidate and commit, or --inspect")
    prior = json.loads(args.previous.read_bytes()) if args.previous else None
    original = json.loads(args.rollback.read_bytes()) if args.rollback else None
    print(json.dumps(plan(args.candidate, args.commit, previous=prior, rollback=original), indent=2))
