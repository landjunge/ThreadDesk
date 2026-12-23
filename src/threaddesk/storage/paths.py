"""Family storage defaults. Never move an existing profile on startup."""
import os
import sys
from pathlib import Path


def internal_dir(home: Path) -> Path:
    if sys.platform == "darwin":
        parent = home / "Library/Application Support"
    elif sys.platform == "win32":
        parent = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
    else:
        parent = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    return parent / "KiraBridge Family" / "ThreadDesk"


def documents_root() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                value = os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0])
                if Path(value).is_absolute():
                    return Path(value)
        except (ImportError, OSError):
            pass
    elif sys.platform.startswith("linux"):
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        try:
            for line in (config / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
                if line.startswith('XDG_DOCUMENTS_DIR="') and line.endswith('"'):
                    value = line.split('"')[1]
                    if value.startswith("$HOME/"):
                        value = str(home) + value[5:]
                    if Path(value).is_absolute() and Path(value) != home:
                        return Path(value)
        except (OSError, UnicodeError):
            pass
    return home / "Documents"


def default_root() -> Path:
    home = Path.home()
    legacy = home / ".threaddesk"
    if legacy.is_symlink():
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
    if root != internal_dir(home):
        return None
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    documents = documents_root() / "KiraBridge Family/ThreadDesk"
    try:
        documents.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        # macOS may deny Documents access. Keep the workspace usable.
        return None
    return documents
