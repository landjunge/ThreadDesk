"""Platform file managers for verified library storage. No shell or document launch."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from threaddesk.services.library_files import state


def _manager():
    if sys.platform == "darwin":
        return Path("/usr/bin/open")
    if sys.platform == "win32" and os.environ.get("SystemRoot"):
        return Path(os.environ["SystemRoot"]) / "explorer.exe"
    if sys.platform.startswith("linux"):
        return Path("/usr/bin/xdg-open")
    return None


def file_manager_available():
    manager = _manager()
    return bool(manager and manager.is_absolute() and manager.is_file() and os.access(manager, os.X_OK))


def reveal_command(blob):
    if not file_manager_available():
        state.fail("no_default_application", "Kein Dateimanager verfügbar.")
    manager = str(_manager())
    target = blob.absolute()
    if sys.platform == "darwin":
        return [manager, "-R", "--", str(target)]
    if sys.platform == "win32":
        return [manager, "/select,", str(target)]
    # xdg-open has no portable selection flag. Never hand it the file itself.
    return [manager, str(target.parent)]
