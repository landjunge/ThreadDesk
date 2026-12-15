"""macOS installation defaults. Never migrate an existing workspace on launch."""
from pathlib import Path
import sys


def internal_dir(home: Path) -> Path:
    return home / "Library/Application Support/KiraBridge Family/ThreadDesk"


def default_root() -> Path:
    home = Path.home()
    legacy = home / ".threaddesk"
    if sys.platform != "darwin" or legacy.is_symlink():
        return legacy
    current = internal_dir(home)
    if not legacy.exists():
        return current
    # A subsequently created empty legacy folder must not hide a live store.
    if (current / "threads").is_dir() or (current / "threaddesk.sqlite3").is_file():
        try:
            if not any(legacy.iterdir()):
                return current
        except OSError:
            pass
    return legacy


def prepare_workspace(root: Path) -> Path | None:
    """Only the new standard workspace owns a Documents folder."""
    home = Path.home()
    if sys.platform != "darwin" or root != internal_dir(home):
        return None
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    documents = home / "Documents/KiraBridge Family/ThreadDesk"
    try:
        documents.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        # macOS may deny Documents access. Keep the workspace usable.
        return None
    return documents
