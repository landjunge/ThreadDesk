#!/bin/bash
# New, private output directory on the native builder only.
set -euo pipefail
cd "$(dirname "$0")/../.."
out=${1:?Pass a new absolute directory outside the checkout}
[[ "$(uname -s)" == Darwin && "$(id -u)" != 0 && -z "$(git status --porcelain)" ]]
[[ "$(sysctl -in sysctl.proc_translated 2>/dev/null || true)" != 1 ]]
arch=$(uname -m)
case "$arch:${GITHUB_ACTIONS:-}" in
    x86_64:) chip=Intel ;;
    arm64:true) chip=AppleSilicon ;;
    *) echo "Use a native local Intel Mac or a GitHub Apple Silicon runner" >&2; exit 2 ;;
esac
[[ "$(python -c 'import platform; print(platform.machine())')" == "$arch" ]]
[[ "$out" == /* && "$out" != "$PWD"/* && ! -e "$out" ]]
mkdir -m 700 "$out"
out=$(cd "$out" && pwd -P)
[[ "$out" != "$PWD"/* ]]
umask 022
commit=$(git rev-parse HEAD)
source_commit=$commit
if [[ $# == 1 ]]; then
    bash packaging/swiftui/build.sh "$out/build" --test
    bundle="$out/build/ThreadDesk.app"
else
    if [[ $# == 2 && "$2" == --arm-022 && "$chip" == AppleSilicon ]]; then
        source_commit=d393578052c217387875ec694be01c2958a9be9b
        [[ "$(git rev-parse 'refs/tags/v0.2.2^{commit}')" == "$source_commit" ]]
        archive=ThreadDesk-0.2.2-macOS-AppleSilicon.zip
        digest=5e610329ed4e5492c2dc16407a0c26283ffa2e99500c3a5cb720a567469726da
        curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
            "https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/$archive" -o "$out/$archive"
        [[ "$(shasum -a 256 "$out/$archive" | cut -d' ' -f1)" == "$digest" ]]
        ditto -x -k "$out/$archive" "$out/reference"
        bundle="$out/reference/ThreadDesk.app"
    else
        # Repackage a previously tested local Intel app only with independent pins.
        [[ $# == 4 && "$chip" == Intel ]]
        bundle=$2
        source_commit=$3
        [[ "$source_commit" =~ ^[0-9a-f]{40}$ && "$4" =~ ^[0-9a-f]{64}$ ]]
    fi
    git diff --exit-code "$source_commit" HEAD -- src pyproject.toml LICENSE scripts/write_build_info.py \
        packaging/swiftui/{Sources,Assets,Tests,build.sh} packaging/tauri/backend/server.py packaging/tauri/src-tauri/icons
    codesign --verify --deep --strict "$bundle"
fi
root="$out/root"
app="$root/ThreadDesk.app"
mkdir -m 755 "$root" "$out/release"
ditto "$bundle" "$app"
test -z "$(find "$root" ! -type d ! -type f -print -quit)"
find "$root" -type d -exec chmod 755 {} +
find "$root" -type f -exec chmod 644 {} +
chmod 755 "$app/Contents/MacOS/ThreadDesk" "$app/Contents/Resources/bin/ThreadDeskServer"
if [[ $# == 4 ]]; then
    test "$(python scripts/verify_macos_pkg.py --fingerprint "$root")" = "$4"
fi
version=$(plutil -extract CFBundleShortVersionString raw -o - "$app/Contents/Info.plist")
pkg="$out/release/ThreadDesk-$version-macOS-$chip.pkg"
pkgbuild --analyze --root "$root" "$out/components.plist"
python - "$out/components.plist" <<'PY'
import plistlib, sys
from pathlib import Path
p = Path(sys.argv[1])
items = plistlib.loads(p.read_bytes())
if len(items) != 1 or items[0]["RootRelativeBundlePath"] != "ThreadDesk.app":
    raise SystemExit("Unexpected components")
items[0].update(BundleIsRelocatable=False, BundleOverwriteAction="upgrade")
p.write_bytes(plistlib.dumps(items))
PY
pkgbuild --root "$root" --install-location /Applications --ownership recommended \
    --identifier de.netzwerkpunkt.threaddesk.pkg --version "$version" \
    --component-plist "$out/components.plist" "$pkg"
python scripts/verify_macos_pkg.py "$pkg" "$root" "$source_commit" "$arch"
test "$(git rev-parse HEAD)" = "$commit"
test -z "$(git status --porcelain)"
python scripts/package_provenance.py "$pkg" --bundle-commit "$source_commit"
python scripts/verify_release.py "$out/release" --commit "$source_commit" --chip "$chip"
