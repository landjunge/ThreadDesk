#!/bin/bash
# Run from a checkout with the desktop dependencies and PyInstaller installed.
set -euo pipefail
cd "$(dirname "$0")/../.."
out=${1:?Pass a new absolute build directory outside the checkout}
[[ "$out" == /* && "$out" != "$PWD"/* && ! -e "$out" ]] || exit 2
mkdir -m 700 "$out"
export PYTHONPATH="$PWD/src"
ui=packaging/swiftui
app="$out/ThreadDesk.app"
res="$app/Contents/Resources"
mkdir -p "$res/bin" "$app/Contents/MacOS"
python -m PyInstaller --noconfirm --distpath "$res/bin" --workpath "$out/work" packaging/tauri/backend/ThreadDeskServer.spec
cp -R "$ui/Assets" "$res/ProductHeader"
static=src/threaddesk/ui/static
mkdir "$res/Showbox"
cp "$static"/{family-story.mjs,showbox.mjs,showbox-ablaeufe.mjs,showbox-drahtgitter.mjs,showbox-gefechte.mjs,family-news.json,hilfe/threaddesk.json} "$res/Showbox/"
cp LICENSE packaging/tauri/src-tauri/icons/icon.icns "$res/"
python - "$app" <<'PY'
from pathlib import Path
import json, plistlib, sys
app = Path(sys.argv[1])
info = json.loads(Path("src/threaddesk/_build_info.json").read_text())
assert not info["dirty"], "Build from committed sources only"
plist = dict(CFBundleName="ThreadDesk", CFBundleDisplayName="ThreadDesk",
    CFBundleExecutable="ThreadDesk", CFBundleIdentifier="de.netzwerkpunkt.threaddesk.tauri",
    CFBundlePackageType="APPL", CFBundleIconFile="icon.icns",
    CFBundleShortVersionString=info["version"], CFBundleVersion=info["version"],
    LSMinimumSystemVersion="13.0", NSHighResolutionCapable=True,
    NSMicrophoneUsageDescription="Spracheingabe für ThreadDesk-Beiträge",
    ThreadDeskSourceCommit=info["source_commit"], ThreadDeskBuildID=info["build_id"])
(app / "Contents/Info.plist").write_bytes(plistlib.dumps(plist))
PY
compile() {
    xcrun swiftc -swift-version 5 -parse-as-library -target "$(uname -m)-apple-macos13.0" -j 4 "$@"
}
compile "$ui"/Sources/*.swift -o "$app/Contents/MacOS/ThreadDesk"
codesign --force --sign - "$res/bin/ThreadDeskServer"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
if [[ "${2:-}" == --test ]]; then
    mkdir "$out/bin"
    cp "$res/bin/ThreadDeskServer" "$out/bin/"
    cp -R "$res/ProductHeader" "$out/"
    cp -R "$res/Showbox" "$out/"
    compile "$ui"/Sources/{FamilyHeader,FamilyMagnet}.swift "$ui/Tests/HeaderTest.swift" -o "$out/HeaderTest"
    TD_SWIFT_TEST_HOME="$out" "$out/HeaderTest"
    compile "$ui"/Sources/{Backend,GraphView,Graph3D}.swift "$ui/Tests/GraphChecks.swift" -o "$out/GraphChecks"
    "$out/GraphChecks"
    compile "$ui/Sources/Backend.swift" "$ui/Tests/BackendTests.swift" -o "$out/BackendTests"
    compile "$ui/Sources/Backend.swift" "$ui/Tests/DataTests.swift" -o "$out/DataTests"
    compile "$ui"/Sources/{Backend,ServerSync}.swift "$ui/Tests/SyncTests.swift" -o "$out/SyncTests"
    "$out/SyncTests"
    compile "$ui"/Sources/{Backend,ServerSync}.swift "$ui/Tests/ProfilePauseTests.swift" -o "$out/ProfilePauseTests"
    "$out/ProfilePauseTests"
    compile "$ui/Sources/Showbox.swift" "$ui/Tests/ShowboxTests.swift" -o "$out/ShowboxTests"
    TD_SWIFT_TEST_HOME="$out" "$out/ShowboxTests" "$out/Showbox"
    compile -D DESK_TEST "$ui"/Sources/*.swift "$ui/Tests/DeskTests.swift" -o "$out/DeskTests"
    for suite in BackendTests DataTests DeskTests; do
        name=$(echo "${suite%Tests}" | tr "[:upper:]" "[:lower:]")
        folder=$(mktemp -d "/private/tmp/td-swift-$name.XXXXXXXX")
        echo "Test directory $folder"
        TD_SWIFT_TEST_HOME="$folder" "$out/$suite"
        mv "$folder" "$out/$suite-results"
    done
fi
echo "$app"
