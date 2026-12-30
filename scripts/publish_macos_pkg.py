"""Upload one accepted, source-bound package to its existing tag, never replace assets."""
import argparse
import json
from pathlib import Path
import subprocess

from verify_release import verify

REPO = "landjunge/ThreadDesk"


def publish(directory, chip, commit, approved_digest):
    verify(directory, commit, chip)
    package, = directory.glob("*.pkg")
    receipt = json.loads(Path(str(package) + ".build.json").read_text())
    if receipt["sha256"] != approved_digest:
        raise ValueError("Acceptance digest mismatch")
    tag = "v" + receipt["version"]
    actual = subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/commits/{tag}", "--jq", ".sha"], text=True
    ).strip()
    if actual != commit:
        # A reviewed merge may have exactly the packaged parent's Git tree.
        def tree(sha):
            if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
                raise ValueError("Invalid source commit")
            return subprocess.check_output(
                ["gh", "api", f"repos/{REPO}/git/commits/{sha}", "--jq", ".tree.sha"], text=True
            ).strip()
        if tree(actual) != tree(commit):
            raise ValueError("Tag does not resolve to the accepted source tree")
    # Upload evidence first. A failed transfer must never replace a previous download.
    for suffix in (".build.json", ".sha256", ""):
        source = Path(str(package) + suffix)
        subprocess.run(["gh", "release", "upload", tag, str(source), "--repo", REPO], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--chip", choices=("Intel", "AppleSilicon"), required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--accepted-sha256", required=True)
    args = parser.parse_args()
    publish(args.directory, args.chip, args.commit, args.accepted_sha256)
