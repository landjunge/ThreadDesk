"""One private spool per profile. No path is reused as proof of file content.

Run in a separate process, never in the SQLite owner. No output is eligible
until the independently supervised cut has completed on both hosts.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .maintenance import ENV
from .maintenance_stage import Receipt
from .maintenance_window import Cut
from .portable_stream import checked_links
from .workspace_backup import _relative, _SourceTree, _stamp


@dataclass(frozen=True)
class Index:
    cut: Cut
    owner: object
    metadata: bytes


class Precopy:
    def __init__(
        self, source, private, *, server=False, limit=8 * 1024**3, entries=200000
    ):
        self.source = Path(source)
        private = Path(private)
        if (
            self.source.resolve(strict=True) != self.source
            or private.resolve(strict=True) != private
            or self.source == private
            or self.source in private.parents
            or private.stat().st_uid != os.getuid()
            or private.stat().st_mode & 0o077
        ):
            raise ValueError("Separate, canonical, private spool required")
        self.server = server
        self.limit = limit
        self.entries = entries
        self.identity = _stamp(self.source.stat())[:2]
        self.file = tempfile.TemporaryFile(dir=private)  # noqa: SIM115 - owned by this context manager
        self.token = object()
        self.prior = None
        self.used = False
        self.index = None
        self.domain = os.environ[ENV]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.file.close()

    def prepare(self):
        if self.prior is not None or self.used:
            raise RuntimeError("One shot only")
        self.prior = self._read(None)["files"]
        self.file.flush()

    def finish(self, cut):
        if self.prior is None or self.used or cut.confirmed:
            raise RuntimeError("Fresh preparation and active cut required")
        if (
            cut.domain != self.domain
            or (str(self.source), *self.identity) not in cut.profiles
        ):
            raise ValueError("Unbound backup profile")
        self.used = True
        cut()
        data = self._read(cut)
        self.file.flush()
        index = Index(cut, self.token, json.dumps(data, separators=(",", ":")).encode())
        cut()
        self.index = index
        return index

    def _read(self, cut):
        files, links, dirs = {}, {}, []
        remaining, count = self.limit, 0
        spool = self.file
        flags = os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK

        def walk(fd, prefix):
            nonlocal remaining, count
            parent = _stamp(os.fstat(fd))
            if parent[0] != self.identity[0]:
                raise ValueError("Cross-device profile")
            for name in os.listdir(fd):
                count += 1
                if count > self.entries:
                    raise ValueError("Entry limit")
                if cut and not count % 2048:
                    cut()
                path = prefix + name
                if len(path) > 4096 or "\\" in name:
                    raise ValueError("Unsafe path")
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                stamp = _stamp(info)
                if info.st_dev != self.identity[0]:
                    raise ValueError("Cross-device entry")
                if stat.S_ISLNK(info.st_mode):
                    if self.server:
                        raise ValueError("Server link")
                    link = {"target": os.readlink(name, dir_fd=fd)}
                    checked_links({path: link})
                    links[path] = link
                elif stat.S_ISDIR(info.st_mode):
                    child = os.open(name, flags | os.O_DIRECTORY, dir_fd=fd)
                    try:
                        if _stamp(os.fstat(child)) != stamp:
                            raise ValueError("Replaced directory")
                        dirs.append(path)
                        walk(child, path + "/")
                    finally:
                        os.close(child)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    remaining -= info.st_size
                    if remaining < 0:
                        raise ValueError("Byte limit")
                    child = os.open(name, flags, dir_fd=fd)
                    try:
                        if _stamp(os.fstat(child)) != stamp:
                            raise ValueError("Replaced file")
                        prior = self.prior.get(path) if cut else None
                        start = spool.tell()
                        sha = hashlib.sha256()
                        size = 0
                        while True:
                            chunk = os.read(
                                child, min(1048576, info.st_size - size + 1)
                            )
                            if not chunk:
                                break
                            size += len(chunk)
                            if size > info.st_size:
                                raise ValueError("Growing file")
                            if cut and size >= 16777216 and size % 16777216 == 0:
                                cut()
                            sha.update(chunk)
                            if not prior:
                                spool.write(chunk)
                        digest = sha.hexdigest()
                        if prior and prior[:2] == (size, digest):
                            start = prior[2]
                        elif prior:
                            os.lseek(child, 0, os.SEEK_SET)
                            left = size
                            while left:
                                chunk = os.read(child, min(left, 1048576))
                                if not chunk:
                                    raise ValueError("Truncated delta")
                                spool.write(chunk)
                                left -= len(chunk)
                                if not left % 16777216:
                                    cut()
                        if size != info.st_size or _stamp(os.fstat(child)) != stamp:
                            raise ValueError("Changed file")
                        files[path] = (size, digest, start)
                    finally:
                        os.close(child)
                else:
                    raise ValueError("Hard link or special file")
                if _stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)) != stamp:
                    raise ValueError("Entry changed")
            if _stamp(os.fstat(fd)) != parent:
                raise ValueError("Directory changed")

        with _SourceTree(self.source) as tree:
            if tree.identity != self.identity:
                raise ValueError("Profile replaced")
            walk(tree.fd, "")
            tree._check_root()
        return {
            "files": files,
            "directories": sorted(dirs),
            "links": links,
            "server": self.server,
        }

    def materialize(self, index, dest):
        """Rebuild only the final inventory, checking every selected range."""
        if (
            index is not self.index
            or index.owner is not self.token
            or not index.cut.confirmed
        ):
            raise ValueError("Wrong profile or aborted cut")
        if dest.resolve() != dest or self.source in dest.parents:
            raise ValueError("Private detached destination required")
        meta = json.loads(index.metadata)
        dest.mkdir(mode=0o700)
        data = dest / "data"
        data.mkdir(mode=0o700)
        for directory in meta["directories"]:
            (data.joinpath(*_relative(directory))).mkdir(mode=0o700)
        records = {}
        for name, (size, digest, start) in meta["files"].items():
            self.file.seek(start)
            sha = hashlib.sha256()
            left = size
            with data.joinpath(*_relative(name)).open("xb") as out:
                while left:
                    chunk = self.file.read(min(left, 1048576))
                    if not chunk:
                        raise ValueError("Missing range")
                    sha.update(chunk)
                    out.write(chunk)
                    left -= len(chunk)
            if sha.hexdigest() != digest:
                raise ValueError("Spool corruption")
            records[name] = {"size": size, "sha256": digest}
        meta["files"] = records
        manifest = json.dumps(meta, sort_keys=True).encode()
        (dest / "inventory.json").write_bytes(manifest)
        return Receipt(index.cut, self.source, dest, manifest)
