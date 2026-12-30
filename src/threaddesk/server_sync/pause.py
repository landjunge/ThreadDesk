"""Owner-operated POSIX pause for workspace-bound desktop synchronization."""

import argparse
import hashlib
import json
import math
import os
import re
import secrets
import stat
import time
from contextlib import contextmanager
from pathlib import Path

from threaddesk.core.errors import ManagementError
from threaddesk.storage.maintenance import participant

MARK = ".sync-pause"


def paused(root):
    try:
        (root / MARK).lstat()
    except FileNotFoundError:
        return False
    return True


@contextmanager
def admission(root):
    """Acquire after the per-binding lease so queued passes recheck the marker."""
    if os.name != "posix":
        yield
        return
    import fcntl

    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ManagementError("sync_busy", "Synchronization is draining") from None
        if not os.path.samestat(os.fstat(fd), root.lstat()) or paused(root):
            raise ManagementError("sync_busy", "Synchronization is paused")
        yield
    finally:
        os.close(fd)


def _identity(fd):
    s = os.fstat(fd)
    if s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise ValueError("Private owner directory required")
    return [s.st_dev, s.st_ino]


def _marker(fd):
    try:
        file = os.open(MARK, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(file, "rb") as f:
        st = os.fstat(file)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 512:
            raise ValueError("Unsafe pause marker")
        _identity(file)
        row = json.load(f)
        if row["directory"] != _identity(fd) or not re.fullmatch(
            "[a-f0-9]{32}", row["id"]
        ):
            raise ValueError("Pause belongs to another directory")
        return row["id"]


def require_drained(workspace, expected):
    """Call inside the exclusive maintenance window, without re-entering it."""
    import fcntl

    root = workspace / "server-sync-private"
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (
            not expected
            or _marker(fd) != expected
            or not os.path.samestat(os.fstat(fd), root.lstat())
        ):
            raise ValueError("Missing or stale pause")
    finally:
        os.close(fd)


def _create(fd):
    key = secrets.token_hex(16)
    name = MARK + "-" + key
    tmp = os.open(
        name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd
    )
    try:
        with os.fdopen(tmp, "w") as f:
            json.dump({"id": key, "directory": _identity(fd)}, f)
            f.flush()
            os.fsync(tmp)
        os.replace(name, MARK, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(name, dir_fd=fd)
        except FileNotFoundError:
            pass
    return key


@participant()
def control(workspace, action, *, expected=None, seconds=5):
    """Durably close admission before draining. Timeout leaves a visible request."""
    import fcntl

    workspace = Path(workspace)
    root = workspace / "server-sync-private"
    if (
        workspace.resolve(strict=True) != workspace
        or root.is_symlink()
        or action not in ("status", "pause", "resume")
    ):
        raise ValueError("Explicit canonical workspace and valid operation required")
    if not math.isfinite(seconds) or not 0 <= seconds <= 60:
        raise ValueError("Invalid drain timeout")
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    # Serialize owner controls independently of the shared admission lock.
    owner = os.open(workspace, flags)
    try:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "pause":
            root.mkdir(mode=0o700, exist_ok=True)
            os.fsync(owner)
        if action == "status" and not root.exists():
            return {"state": "running"}
        fd = os.open(root, flags)
        try:
            _identity(fd)
            key = _marker(fd)
            if action == "resume" and (not key or key != expected):
                raise ValueError("Stale pause identity")
            if not key and action == "pause":
                key = _create(fd)
            if not key:
                return {"state": "running"}
            limit = time.monotonic() + seconds
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if action == "status" or time.monotonic() >= limit:
                        return {"state": "draining", "id": key}
                    time.sleep(0.02)
            if (
                _marker(fd) != key
                or not os.path.samestat(os.fstat(fd), root.lstat())
                or not os.path.samestat(os.fstat(owner), workspace.lstat())
            ):
                raise ValueError("Pause identity changed")
            if action == "resume":
                os.unlink(MARK, dir_fd=fd)
                os.fsync(fd)
                return {"state": "running"}
            return {"state": "paused", "id": key}
        finally:
            os.close(fd)
    finally:
        os.close(owner)


def profile_id(workspace):
    st = Path(workspace).stat()
    return hashlib.sha256(f"{st.st_dev}:{st.st_ino}".encode()).hexdigest()


def overview(workspace):
    if os.name != "posix":
        return None
    try:
        return dict(control(workspace, "status"), profile=profile_id(workspace))
    except (OSError, ValueError, TypeError, KeyError):
        return {"state": "unknown"}


def command(args):
    from threaddesk.storage.portable_backup import base_root, selected_profile
    from threaddesk.storage.workspace_backup import BackupError

    try:
        workspace = (
            Path(args.workspace)
            if args.workspace
            else selected_profile(base_root().absolute())[0]
        )
        if not (
            (workspace / "threads").is_dir()
            or (workspace / "threaddesk.sqlite3").is_file()
        ):
            raise ValueError("Not a workspace")
        result = control(workspace, args.action, expected=args.expected)
        print(json.dumps(dict(result, profile=profile_id(workspace))))
        return 2 if result["state"] == "draining" else 0
    except (OSError, ValueError, TypeError, KeyError, ImportError, BackupError):
        print(json.dumps({"state": "unknown"}))
        return 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("action", choices=("status", "pause", "resume"))
    parser.add_argument("--expected")
    result = control(**vars(parser.parse_args()))
    print(json.dumps(result))
    raise SystemExit(2 if result["state"] == "draining" else 0)
