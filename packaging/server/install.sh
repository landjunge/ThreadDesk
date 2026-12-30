#!/bin/sh
# Install only into the selected user's prefix. Never enable/start a service.
set -eu
umask 077

# Existing managed services own their unit, current pointer and data directory.
stage=false
if [ "${1:-}" = --stage-release ]; then
    stage=true
    shift
fi
prefix=${1:-}
origin=${2:-}
if [ "$stage" = true ]; then
    [ "$#" = 1 ] || { echo 'Usage: install.sh --stage-release /existing/base' >&2; exit 2; }
elif [ "$#" != 2 ] || [ -z "$origin" ]; then
    echo 'Usage: sh packaging/server/install.sh /absolute/install/prefix https://server.example.org' >&2
    exit 2
fi
case "$prefix" in
    /*) ;;
    *) echo 'Installation prefix must be absolute.' >&2; exit 2 ;;
esac
# The generated systemd unit uses literal paths; reject shell/unit metacharacters.
case "$prefix" in
    *[!a-zA-Z0-9_./-]*) echo 'Prefix may contain only letters, numbers, / . _ and -.' >&2; exit 2 ;;
esac
if [ "$stage" = false ]; then
    case "$origin" in
        https://*) ;;
        *) echo 'A public HTTPS origin is required.' >&2; exit 2 ;;
    esac
    case "$origin" in
        *[!a-zA-Z0-9:./_-]*) echo 'Origin contains unsupported characters.' >&2; exit 2 ;;
    esac
fi
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
source_dir=$(CDPATH= cd -- "$script_dir/../.." && pwd)
if [ ! -f "$source_dir/pyproject.toml" ]; then
    echo 'Run this installer from a complete ThreadDesk source checkout.' >&2
    exit 2
fi
# Refuse aliases before mkdir, chmod or pip. A managed update never generates
# a replacement unit: its public origin, proxy and account stay with the owner.
python3 - "$prefix" "$stage" <<'PYTHON'
import os, re, sys
from pathlib import Path
base = Path(sys.argv[1])
if base.resolve() != base or base == Path("/") or base == Path.home():
    sys.exit("Unsafe installation prefix")
if sys.argv[2] == "true":
    for folder in (base, base / "data", base / "releases"):
        if (folder.is_symlink() or not folder.is_dir() or folder.stat().st_uid != os.getuid()
                or folder.stat().st_mode & 0o077):
            sys.exit("Expected a private managed installation")
    link = base / "current"
    if not link.is_symlink() or not re.fullmatch("releases/[a-f0-9]{40}", os.readlink(link)):
        sys.exit("Invalid current release")
    active = base / os.readlink(link)
    exe = active / "venv/bin/threaddesk-server"
    if exe.resolve() != exe or not exe.is_file() or not os.access(exe, os.X_OK):
        sys.exit("Missing current executable")
else:
    managed = Path.home() / ".local/share/threaddesk-server-20261107"
    if base == managed.with_name("threaddesk-server") and managed.exists():
        sys.exit("Managed server already exists. Review --stage-release instead.")
    if base.exists() or base.is_symlink():
        sys.exit("Fresh installation needs a new prefix")
    for folder in base.parents:
        if (folder / "current").is_symlink() or (folder / "data/users").exists():
            sys.exit("Refusing nested server installation")
PYTHON
if [ "$stage" = true ]; then
    pin=$(git -C "$source_dir" rev-parse --verify HEAD)
    status=$(git -C "$source_dir" status --porcelain)
    [ -z "$status" ] || {
        echo 'Stage only from a clean checkout.' >&2; exit 2
    }
    prefix="$prefix/releases/$pin"
    mkdir "$prefix"
else
    mkdir -p "$(dirname "$prefix")"
    mkdir "$prefix"
    mkdir "$prefix/data"
fi
python3 -m venv "$prefix/venv"
"$prefix/venv/bin/python" -m pip install "$source_dir[server]"

if [ "$stage" = true ]; then
    "$prefix/venv/bin/python" -m pip check
    test -x "$prefix/venv/bin/threaddesk-server"
    printf '%s\n' "$pin" > "$prefix/INSTALLED-COMMIT"
    echo "Staged $prefix. Service, current and data unchanged."
    exit 0
fi

# Keep this generated file outside systemd's active config until reviewed.
cat > "$prefix/threaddesk-server.service" <<EOF
[Unit]
Description=ThreadDesk Server & Sync
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
UMask=0077
ExecStart=$prefix/venv/bin/threaddesk-server serve --data-dir $prefix/data --host 127.0.0.1 --port 8766 --public-origin $origin
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=default.target
EOF
echo "Installed into $prefix"
echo "Review $prefix/threaddesk-server.service before installing it as a user service."
echo 'No account initialized and no service started. See docs/SERVER-SYNC.md.'
