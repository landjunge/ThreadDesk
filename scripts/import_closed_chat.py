#!/usr/bin/env python3
"""Import one explicit local chat text file onto one existing thread.

The script does not open a live channel, start a service, or choose a file
on its own. Pass the thread id, the conversation id, and the file path.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from threaddesk.api.service import ThreadService
from threaddesk.core.errors import ThreadDeskError
from threaddesk.services.closed_chat_import import import_closed_chat
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import participant
from threaddesk.storage.portable_backup import BackupError, selected_profile
from threaddesk.storage.sqlite_store import SQLiteStore


def open_service(root: str | None = None) -> ThreadService:
    """Open the store the desk already uses. Never create a second product."""

    if root is not None and root.strip():
        return _service(Path(root).expanduser())
    home = os.environ.get("THREADDESK_HOME")
    if home:
        return _service(Path(home))
    profile, backend = selected_profile()
    if backend == "sqlite":
        return ThreadService(store=SQLiteStore(profile))
    return ThreadService(store=JsonStore(profile))


def _service(root: Path) -> ThreadService:
    if os.environ.get("THREADDESK_STORAGE") == "sqlite":
        return ThreadService(store=SQLiteStore(root))
    return ThreadService(store=JsonStore(root))


@participant()
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Nimmt eine explizit angegebene lokale Chattextdatei als "
            "unveränderte Originalkopie in einen bestehenden Thread auf."
        )
    )
    parser.add_argument("--thread", required=True, help="Bestehende Thread-ID.")
    parser.add_argument("--conversation-id", required=True, help="Gesprächs-ID der Quelle.")
    parser.add_argument("--file", required=True, help="Lokale Chattextdatei. Wird nur gelesen.")
    parser.add_argument(
        "--root",
        help="ThreadDesk-Datenverzeichnis. Standard ist das bereits gewählte Profil.",
    )
    parser.add_argument("--task-id", help="Optionale Aufgabe auf dem Whiteboard.")
    parser.add_argument("--actor", default="system")
    parser.add_argument("--actor-type", default="system")
    args = parser.parse_args(argv)
    try:
        result = import_closed_chat(
            open_service(args.root),
            thread_id=args.thread,
            conversation_id=args.conversation_id,
            source=args.file,
            actor=args.actor,
            actor_type=args.actor_type,
            task_id=args.task_id,
        )
    except (ThreadDeskError, BackupError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
