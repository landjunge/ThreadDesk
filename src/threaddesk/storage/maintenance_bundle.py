"""One local, supervised cut. All staging must live on a private encrypted volume.

Only for a closed, link-free active profile. Keep the legacy symlink archive
separate. The separate writer database is outside all archived roots. Never
publish until both hosts, their journals and the detached review agree.
"""

import hashlib
import os
import sqlite3
import stat
import subprocess
import sys
import time
from contextlib import ExitStack, closing
from pathlib import Path

from threaddesk.server_sync.pause import require_drained

from .maintenance import ENV
from .workspace_backup import _stamp


def _check(ok):
    if not ok:
        raise ValueError("Unconfirmed or changed backup boundary")


def _digest(path):
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        start = os.fstat(fd)
        _check(stat.S_ISREG(start.st_mode) and start.st_nlink == 1)
        for block in iter(lambda: f.read(1024**2), b""):
            digest.update(block)
        _check(_stamp(start) == _stamp(os.fstat(fd)) == _stamp(path.lstat()))
    return digest.hexdigest()


def _inventory(paths, attrs, *, base=Path("/"), hashes=False):
    live = {}
    proof = {}

    def add(p, dev):
        st = p.lstat()
        _check(st.st_dev == dev and st.st_uid == os.getuid())
        key = str(p.relative_to(base))
        live[key] = _stamp(st)
        if stat.S_ISDIR(st.st_mode):
            data = None
            with os.scandir(p) as ds:
                for child in ds:
                    add(Path(child.path), dev)
        else:
            _check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
            data = _digest(p) if hashes else st.st_size
        if hashes:
            proof[key] = (
                st.st_mode,
                st.st_uid,
                st.st_gid,
                getattr(st, "st_flags", 0),
                data,
                attrs(p),
            )
        _check(_stamp(p.lstat()) == live[key])

    for src in paths:
        p = base / src.relative_to("/")
        _check(p.resolve(strict=True) == p)
        add(p, p.lstat().st_dev)
    return live, proof


def _connect(path, mode):
    return sqlite3.connect(
        path.as_uri() + "?mode=" + mode, uri=True, timeout=0, isolation_level=None
    )


def _tar():
    return ["/usr/bin/tar", "--acls", "--xattrs"] + (
        ["--mac-metadata"] if sys.platform == "darwin" else ["--xattrs-include=*"]
    )


class ProfileCut:
    """Single-use. Caller provides reviewed roots, attributes and external lock census."""

    def __init__(
        self, profile, companions, index, writer, destination, *, attrs, pause_id
    ):
        self.profile = profile
        self.companions = tuple(companions)
        self.index = index
        self.writer = writer
        self.dest = destination
        self.attrs = attrs
        self.pause_id = pause_id
        self.stack = ExitStack()
        self.ready = False
        self.cut = None
        self.staged = self.verified = False

    def _paths(self):
        return (
            self.profile,
            *self.companions,
            self.index,
            *(
                Path(str(self.index) + s)
                for s in ("-wal", "-shm", "-journal")
                if os.path.lexists(str(self.index) + s)
            ),
        )

    def __enter__(self):
        _check(self.cut is None and not self.ready)
        for p in (self.writer, self.dest.parent, *self._paths()):
            _check(p.resolve(strict=True) == p)
        _check(
            self.dest.parent.stat().st_uid == os.getuid()
            and not self.dest.parent.stat().st_mode & 0o077
        )
        _check(self.profile.is_dir() and self.index.is_file())
        paths = (
            *self._paths(),
            self.writer,
            self.dest,
            *(Path(str(self.writer) + s) for s in ("-wal", "-shm", "-journal")),
        )
        for n, p in enumerate(paths):
            _check(
                all(
                    p != q and p not in q.parents and q not in p.parents
                    for q in paths[n + 1 :]
                )
            )
        self.dest.mkdir(mode=0o700)
        self.archive = self.dest / "profile.tar"
        self.image = self.dest / "writer.sqlite3"
        self.ready = True
        return self

    def __exit__(self, *args):
        self.ready = False
        self.stack.close()

    def _identity(self):
        p = self.writer
        _check(p.resolve(strict=True) == p)
        s = p.lstat()
        _check(
            stat.S_ISREG(s.st_mode)
            and s.st_uid == os.getuid()
            and s.st_nlink == 1
            and not s.st_mode & 0o077
        )
        for suffix in ("-wal", "-shm"):
            peer = Path(str(p) + suffix)
            st = peer.lstat()
            _check(
                stat.S_ISREG(st.st_mode)
                and st.st_nlink == 1
                and st.st_uid == os.getuid()
                and not st.st_mode & 0o077
            )
        _check(not os.path.lexists(str(p) + "-journal"))
        return s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid

    def _writer_state(self):
        return tuple(
            _stamp(Path(str(self.writer) + suffix).lstat())
            for suffix in ("", "-wal", "-shm")
        )

    def stage(self, cut):
        _check(
            self.ready
            and self.cut is None
            and not cut.confirmed
            and cut.domain == os.environ.get(ENV)
        )
        self.cut = cut
        cut()
        self.paths = self._paths()
        for p in self.paths:
            if p.is_dir():
                _check((str(p), *_stamp(p.lstat())[:2]) in cut.profiles)
        require_drained(self.profile, self.pause_id)
        self.identity = self._identity()
        initial = self._writer_state()
        w = self.stack.enter_context(closing(_connect(self.writer, "rw")))
        r = self.stack.enter_context(closing(_connect(self.writer, "ro")))
        self.monitor = w
        self.reader = r
        _check(w.execute("PRAGMA journal_mode").fetchone() == ("wal",))
        self.before, _ = _inventory(self.paths, self.attrs)
        cut()
        start = time.monotonic()
        w.execute("BEGIN IMMEDIATE")
        try:
            self.version = w.execute("PRAGMA data_version").fetchone()
            r.execute("BEGIN")
            r.execute("SELECT count(*) FROM sqlite_schema").fetchone()
        finally:
            w.rollback()
        self.reservation = time.monotonic() - start
        # Some SQLite builds touch WAL ctime during observer initialization.
        # Keep file identities, modes, sizes, mtimes and all other ctimes pinned.
        self.writer_state = self._writer_state()
        _check(
            initial[0] == self.writer_state[0] and initial[2] == self.writer_state[2]
        )
        _check(initial[1][:-1] == self.writer_state[1][:-1])
        _check(self._identity() == self.identity)
        cut()
        fd = os.open(self.archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as out:
            subprocess.run(
                _tar()
                + [
                    "-cpf",
                    "-",
                    "-C",
                    "/",
                    "--",
                    *(str(p.relative_to("/")) for p in self.paths),
                ],
                check=True,
                stdout=out,
                env={"PATH": "/usr/bin:/bin"},
                timeout=30,
            )
            os.fsync(fd)
        cut()
        live, self.proof = _inventory(self.paths, self.attrs, hashes=True)
        _check(
            self.before == live
            and self.paths == self._paths()
            and self.identity == self._identity()
        )
        require_drained(self.profile, self.pause_id)
        self.archive_digest = _digest(self.archive)
        cut()
        self.staged = True

    def detach(self, *, seconds=60):
        """End the pinned read transaction even on failure. No mixed WAL/SHM."""
        _check(
            self.ready
            and self.staged
            and self.cut.confirmed
            and self.reader.in_transaction
        )
        until = time.monotonic() + seconds

        def progress(code, left, total):
            if time.monotonic() >= until or code not in (
                sqlite3.SQLITE_OK,
                sqlite3.SQLITE_DONE,
            ):
                raise TimeoutError("Unconfirmed writer snapshot")

        try:
            os.close(os.open(self.image, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            with closing(_connect(self.image, "rw")) as db:
                self.reader.backup(db, pages=512, progress=progress, sleep=0)
                _check(
                    db.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
                )
        finally:
            self.reader.rollback()
        _check(
            not any(
                os.path.lexists(str(self.image) + x)
                for x in ("-wal", "-shm", "-journal")
            )
        )
        with closing(_connect(self.image, "ro")) as db:
            _check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
            _check(db.execute("PRAGMA foreign_key_check").fetchone() is None)
        self.image_digest = _digest(self.image)

    def verify(self):
        _check(
            self.ready
            and self.cut.confirmed
            and self.image_digest == _digest(self.image)
        )
        _check(_digest(self.archive) == self.archive_digest)
        target = self.dest / "detached"
        target.mkdir(mode=0o700)
        subprocess.run(
            _tar() + ["-xpf", str(self.archive), "-C", str(target)],
            check=True,
            env={"PATH": "/usr/bin:/bin"},
        )
        _, proof = _inventory(self.paths, self.attrs, base=target, hashes=True)
        _check(proof == self.proof)
        self.verified = True
        return target

    def check_origin(self, cut):
        """Drift veto only. This never grants permission to replace a live database."""
        _check(
            self.ready
            and self.cut.confirmed
            and not cut.confirmed
            and self.verified
            and cut.profiles == self.cut.profiles
            and cut.domain == self.cut.domain
        )
        cut()
        _check(
            self.image_digest == _digest(self.image)
            and self.archive_digest == _digest(self.archive)
        )
        _check(self._identity() == self.identity and self.paths == self._paths())
        _check(self.before == _inventory(self.paths, self.attrs)[0])
        require_drained(self.profile, self.pause_id)
        _check(self._writer_state() == self.writer_state)
        _check(self.monitor.execute("PRAGMA data_version").fetchone() == self.version)
        cut()
