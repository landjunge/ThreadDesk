"""Opt-in local window. Only the independent deadline process owns LOCK_EX."""

from __future__ import annotations

import math
import os
import select
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from threaddesk.storage.maintenance import ENV, capture


@dataclass(frozen=True)
class Census:
    """Trusted supervisor observation, including its launch-generation counter."""

    generation: int
    # (role, PID, start identity, confirmed local maintenance binding)
    writers: tuple[tuple[str, int, str, str], ...]
    legacy_pids: tuple[int, ...]
    launchers_bound: bool
    launches: tuple[tuple[int, str, str], ...] = ()

    profiles: tuple = ()

    def check(self, domain, roles):
        if not self.launchers_bound or not roles or self.generation < 0:
            raise RuntimeError("Unconfirmed writer admission")
        if {row[0] for row in self.writers} != set(roles):
            raise RuntimeError("Incomplete or unexpected writer set")
        for _, pid, started, actual in self.writers:
            if pid <= 0 or not started or actual != domain:
                raise RuntimeError("Unconfirmed writer")
            os.kill(pid, 0)
        for pid in self.legacy_pids:
            if pid <= 0:
                raise ValueError("Invalid process identity")
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            raise BlockingIOError("Wait for natural retirement of the legacy writer")


@dataclass
class Cut:
    check: Callable[[], None]
    confirmed: bool = False
    domain: str = ""
    profiles: tuple = ()

    def __call__(self):
        self.check()


def _owner():
    # One input byte, no renewals. EOF, timeout and parent failure are aborts.
    until = float(sys.argv[2])
    if time.monotonic() >= until:
        return 2
    try:
        with capture(os.environ[ENV]):
            os.write(1, b"H")
            if not select.select([0], [], [], max(0, until - time.monotonic()))[0]:
                return 2
            if os.read(0, 1) != b"F" or time.monotonic() >= until:
                return 2
    except BlockingIOError:
        os.write(1, b"B")
        return 3
    return 0


@contextmanager
def window(domain, roles, observe, *, seconds):
    """Only a successful context exit validates local staging. Never publish here."""
    if not math.isfinite(seconds) or not 0 < seconds <= 30 or os.getenv(ENV) != domain:
        raise ValueError("Invalid local window")
    roles = frozenset(roles)
    before = observe()
    before.check(domain, roles)
    until = time.monotonic() + seconds
    code = (
        "import sys; sys.path.insert(0,sys.argv[1]); "
        "from threaddesk.storage.maintenance_window import _owner; sys.exit(_owner())"
    )
    with subprocess.Popen(
        [
            sys.executable,
            "-IB",
            "-c",
            code,
            str(Path(__file__).resolve().parents[2]),
            str(until),
        ],
        env={ENV: domain},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        bufsize=0,
    ) as guard:
        try:
            if not select.select(
                [guard.stdout], [], [], max(0, until - time.monotonic())
            )[0]:
                raise TimeoutError("Guard start timed out")
            status = guard.stdout.read(1)
            if status == b"B":
                raise BlockingIOError("Writer active")
            if status != b"H" or time.monotonic() >= until:
                raise RuntimeError("No current exclusive window")

            def validate():
                current = observe()
                current.check(domain, roles)
                if current != before or os.getenv(ENV) != domain:
                    raise RuntimeError("Writer cohort changed")
                if guard.poll() is not None or time.monotonic() >= until:
                    raise TimeoutError("Discard expired staging")

            validate()
            cut = Cut(validate, domain=domain, profiles=before.profiles)
            yield cut
            validate()
            guard.stdin.write(b"F")
            if guard.wait(timeout=max(0.001, until - time.monotonic())) != 0:
                raise RuntimeError("Unconfirmed release")
            if time.monotonic() >= until:
                raise TimeoutError("Late completion")
            cut.confirmed = True
        finally:
            guard.stdin.close()
