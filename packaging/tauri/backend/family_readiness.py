"""Private, readiness-only entry point for the macOS Family fixture."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import select
import shutil
import stat
import sys
import threading
import time

from threaddesk.services.desktop_runtime import desktop_listener
from threaddesk.storage.json_store import JsonStore

PROTOCOL = "threaddesk.family.embed.v1"
LIMIT = 1024
TOKEN = re.compile(r"[0-9a-f]{64}")


def read_start(fd):
    frame = bytearray()
    deadline = time.monotonic() + 5
    while not frame.endswith(b"\n"):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise ValueError("start timeout")
        chunk = os.read(fd, LIMIT + 1 - len(frame))
        if not chunk or len(frame) + len(chunk) > LIMIT:
            raise ValueError("invalid frame length")
        frame.extend(chunk)
    value = json.loads(frame)
    if not isinstance(value, dict) or set(value) != {"schema", "challenge", "proof"}:
        raise ValueError("invalid frame fields")
    if value["schema"] != PROTOCOL or not all(
        isinstance(value[k], str) and TOKEN.fullmatch(value[k])
        for k in ("challenge", "proof")
    ):
        raise ValueError("invalid start")
    return value["challenge"], value["proof"]


def fixture_home():
    import pwd

    home = Path(os.environ["HOME"])
    account = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
    info = home.lstat()
    if (
        not home.is_absolute()
        or home != home.resolve(strict=True)
        or home == account
        or home.is_relative_to(account)
        or str(home) != os.environ.get("THREADDESK_HOME")
        or os.environ.get("THREADDESK_STORAGE") != "json"
        or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) != 0o700
    ):
        raise ValueError("unapproved fixture root")
    return home


def readiness_app(receipt, proof, host):
    """Expose one authenticated observation, without starting the product UI."""
    digest = hashlib.sha256(proof.encode("ascii")).digest()
    encoded = json.dumps(receipt, separators=(",", ":")).encode()

    async def app(scope, receive, send):
        headers = scope.get("headers", [])
        auth = [value for key, value in headers if key == b"authorization"]
        hosts = [value for key, value in headers if key == b"host"]
        allowed = (
            scope.get("method") == "GET"
            and scope.get("path") == "/_native/ready"
            and not scope.get("query_string")
            and hosts == [host]
            and not any(key in {b"origin", b"cookie"} for key, _ in headers)
            and len(auth) == 1
            and auth[0].startswith(b"Bearer ")
            and hmac.compare_digest(hashlib.sha256(auth[0][7:]).digest(), digest)
        )
        await send(
            {
                "type": "http.response.start",
                "status": 200 if allowed else 404,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": encoded if allowed else b""})

    return app


def run() -> int:
    import uvicorn

    try:
        if (
            sys.platform != "darwin"
            or os.isatty(0)
            or not stat.S_ISFIFO(os.fstat(0).st_mode)
        ):
            raise ValueError("private macOS input pipe required")
        challenge, proof = read_start(0)
        scratch = fixture_home() / "threaddesk-family-v1"
        scratch.mkdir(
            mode=0o700
        )  # exclusive per fixture root, including concurrent startup
        try:
            with desktop_listener(JsonStore(scratch)) as listener:
                host = f"127.0.0.1:{listener.getsockname()[1]}"
                receipt = {
                    "schema": PROTOCOL,
                    "status": "ready",
                    "challenge": challenge,
                    "helper_pid": os.getpid(),
                    "listener_pid": os.getpid(),
                    "parent_pid": os.getppid(),
                    "origin": f"http://{host}",
                }
                server = uvicorn.Server(
                    uvicorn.Config(
                        readiness_app(receipt, proof, host.encode("ascii")),
                        lifespan="off",
                        access_log=False,
                        log_level="critical",
                        proxy_headers=False,
                        ws="none",
                        timeout_graceful_shutdown=1,
                    )
                )
                worker = threading.Thread(
                    target=server.run, kwargs={"sockets": [listener]}, daemon=True
                )
                worker.start()
                try:
                    deadline = time.monotonic() + 5
                    while (
                        worker.is_alive()
                        and not server.started
                        and time.monotonic() < deadline
                    ):
                        time.sleep(0.01)
                    if not server.started:
                        raise ValueError("listener unavailable")
                    print(json.dumps(receipt, separators=(",", ":")), flush=True)
                    os.read(0, 1)  # the parent keeps the write end until teardown
                finally:
                    server.should_exit = True
                    worker.join(timeout=3)
        finally:
            shutil.rmtree(scratch)
    except (OSError, RuntimeError, ValueError, KeyError):
        # Keep paths, authorization, protocol contents and exception text private.
        print("ThreadDesk Family readiness refused", file=sys.stderr)
        return 2
    return 0
