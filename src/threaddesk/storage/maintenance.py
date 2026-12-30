"""Opt-in POSIX coordination for one local backup domain. No file creation.

One operator-pinned directory per host, outside the mutable profiles. All
participants must use the same binding. This is advisory, never authorization.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager, ExitStack
import os
from pathlib import Path
import stat

ENV = "THREADDESK_MAINTENANCE_DOMAIN"


def binding(directory):
    """Provision only from a trusted path, never from a client request."""
    path = Path(directory)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("Noncanonical maintenance directory")
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Expected private operator directory")
    return f"{info.st_dev}:{info.st_ino}:{path}"


@contextmanager
def _descriptor(identity):
    import fcntl

    _, _, path = identity.split(":", 2)
    if binding(path) != identity:
        raise ValueError("Changed maintenance directory")
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (
            f"{info.st_dev}:{info.st_ino}:{path}" != identity
            or binding(path) != identity
        ):
            raise ValueError("Unbound maintenance descriptor")
        yield fd, fcntl
    finally:
        os.close(fd)


@contextmanager
def participant():
    """Take before any operation, including preparation and post-commit work."""
    identity = os.environ.get(ENV)
    if identity is None:
        yield
        return
    with _descriptor(identity) as (fd, locks):
        locks.flock(fd, locks.LOCK_SH)
        if binding(identity.split(":", 2)[2]) != identity:
            raise ValueError("Maintenance directory changed while waiting")
        yield


@contextmanager
def capture(*identities):
    """All-or-nothing, local only. Do not retain across a network round trip."""
    if not identities or len(set(identities)) != len(identities):
        raise ValueError("Expected distinct pinned domains")
    with ExitStack() as stack:
        for identity in sorted(identities):
            fd, locks = stack.enter_context(_descriptor(identity))
            locks.flock(fd, locks.LOCK_EX | locks.LOCK_NB)
        for identity in identities:
            if binding(identity.split(":", 2)[2]) != identity:
                raise ValueError("Maintenance domain replaced")
        yield
        for identity in identities:
            if binding(identity.split(":", 2)[2]) != identity:
                raise ValueError("Discard capture after domain change")


@contextmanager
def starting(factory):
    """Guard setup including factory evaluation, release before serving."""
    with ExitStack() as stack:
        with participant():
            resource = stack.enter_context(factory())
        yield resource


@asynccontextmanager
async def async_participant():
    identity = os.environ.get(ENV)
    if identity is None:
        yield
        return
    with _descriptor(identity) as (fd, locks):
        while True:
            try:
                locks.flock(fd, locks.LOCK_SH | locks.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(0.025)
        if binding(identity.split(":", 2)[2]) != identity:
            raise ValueError("Maintenance domain replaced")
        yield


class RequestGuard:
    """Hold until the entire ASGI call including its background work returns."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        identity = os.environ.get(ENV)
        if scope["type"] != "http" or identity is None:
            return await self.app(scope, receive, send)
        async with async_participant():
            # Cancellation of the caller must not release the descriptor
            # while an admitted synchronous handler is still in a worker.
            work = asyncio.create_task(self.app(scope, receive, send))
            try:
                await asyncio.shield(work)
            except asyncio.CancelledError:
                while not work.done():
                    try:
                        await asyncio.shield(work)
                    except asyncio.CancelledError:
                        continue
                raise
