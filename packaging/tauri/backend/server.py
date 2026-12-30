"""Standalone localhost-only backend for the Tauri macOS bundle."""
from __future__ import annotations

import sys
from threaddesk.storage.portable_backup import base_root
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import starting
from threaddesk.services.desktop_runtime import desktop_listener
from packaging_desktop_entry import running_server, self_test


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1].startswith("--family-helper"):
        if sys.argv[1:] != ["--family-helper-v1"] or sys.platform != "darwin":
            print("ThreadDesk Family readiness refused", file=sys.stderr)
            return 2
        from family_readiness import run
        return run()
    from threaddesk.ui.packaged_commands import dispatch
    command_result = dispatch(sys.argv[1:])
    if command_result is not None:
        return command_result
    if len(sys.argv) == 3 and sys.argv[1] == "--library-command":
        from threaddesk.ui.cli import main as library_cli
        return library_cli(["library", "--request", sys.argv[2]])
    if len(sys.argv) == 3 and sys.argv[1] == "--file-format-pdf-worker":
        from threaddesk.services.file_formats.pdf_worker import main as pdf_main
        return pdf_main(sys.argv[2]) or 0
    if "--self-test" in sys.argv:
        return self_test()
    from threaddesk.server_sync.desktop import single_binding
    try:
        single_binding()
    except Exception:
        print("Single binding startup refused", file=sys.stderr)
        return 78
    with starting(lambda: desktop_listener(JsonStore(base_root()))) as listener:
        with running_server(listener) as url:
            print("THREADDESK_URL " + url, flush=True)
            sys.stdin.buffer.read(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

