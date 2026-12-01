"""Private readiness and optional WebView session for the macOS Family fixture."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import select
import socket
import stat
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

PROTOCOL = "threaddesk.family.embed.v1"
LIMIT = 1024
TOKEN = re.compile(r"[0-9a-f]{64}")
BOOTSTRAP_PATH = "/_native/webview-bootstrap"
SESSION_PATH = "/_native/webview-session"
GRAPH_PATH = SESSION_PATH + "/graph"
GRAPH_VIEW = SESSION_PATH + "/graph-view"
GRAPH_ASSETS = SESSION_PATH + "/graph-assets/"
GRAPH_CSP = (
    b"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    b"base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
)
SESSION_STATE = b'{"schema":"threaddesk.family.webview-session.v1","state":"active"}'


def unique_fields(pairs):
    value = {}
    for key, field in pairs:
        if key in value:
            raise ValueError("duplicate start field")
        value[key] = field
    return value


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
    value = json.loads(frame, object_pairs_hook=unique_fields)
    fields = {"schema", "challenge", "proof"}
    if (
        not isinstance(value, dict)
        or set(value) not in (fields, fields | {"webview"})
        or ("webview" in value and value["webview"] is not True)
    ):
        raise ValueError("invalid frame fields")
    if value["schema"] != PROTOCOL or not all(
        isinstance(value[k], str) and TOKEN.fullmatch(value[k])
        for k in ("challenge", "proof")
    ):
        raise ValueError("invalid start")
    return value["challenge"], value["proof"], value.get("webview", False)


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


@contextmanager
def fixture_lease():
    import fcntl

    home = fixture_home()
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        owned = os.fstat(fd)

        def retained():
            try:
                current = home.lstat()
                return (
                    (current.st_dev, current.st_ino, current.st_uid)
                    == (owned.st_dev, owned.st_ino, os.getuid())
                    and stat.S_ISDIR(current.st_mode)
                    and stat.S_IMODE(current.st_mode) == 0o700
                    and home == home.resolve(strict=True)
                )
            except OSError:
                return False

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not retained():
            raise ValueError("fixture root changed")
        # A readiness-only helper never creates, modifies, or removes workspace paths.
        yield retained
    finally:
        os.close(fd)


def synthetic_graph():
    """Compute one bounded projection and discard its helper-owned store."""
    from threaddesk.api.service import ThreadService
    from threaddesk.services.graph_read import GraphReadService
    from threaddesk.storage.json_store import JsonStore

    with tempfile.TemporaryDirectory(
        prefix="threaddesk-family-graph-", dir="/private/tmp"
    ) as root:
        store = JsonStore(Path(root))
        threads = ThreadService(store)
        project = threads.create_node("project", "Family fixture project")
        task = threads.create_node("task", "Family fixture task")
        threads.connect(project.id, task.id, "contains")
        graph = GraphReadService(store).query(threads.graph(), limit=8)
        return json.dumps(graph, separators=(",", ":"), ensure_ascii=True).encode(
            "ascii"
        )


def graph_view_responses():
    from jinja2 import Environment, PackageLoader, select_autoescape

    from threaddesk.core.i18n import translate

    styles = ("style.css", "polish.css", "graph-workspace.css", "family-graph.css")
    scripts = (
        "map-viewport.js",
        "map-layout.js",
        "map-shapes.js",
        "map-labels.js",
        "family-graph.js",
    )
    static = files("threaddesk.ui").joinpath("static")
    responses = {
        GRAPH_ASSETS + name: (content_type, static.joinpath(name).read_bytes())
        for names, content_type in (
            (styles, b"text/css; charset=utf-8"),
            (scripts, b"text/javascript; charset=utf-8"),
        )
        for name in names
    }
    environment = Environment(
        loader=PackageLoader("threaddesk.ui", "templates"),
        autoescape=select_autoescape(),
    )
    page = environment.get_template("family_graph.html").render(
        t=translate,
        family_graph=True,
        styles=[GRAPH_ASSETS + name for name in styles],
        scripts=[GRAPH_ASSETS + name for name in scripts],
    )
    responses[GRAPH_VIEW] = (b"text/html; charset=utf-8", page.encode())
    return responses


def webview_session(host, retained, bootstrap_secret, graph, fallback):
    """Keep one private session for this listener's lifetime."""
    bootstrap = hashlib.sha256(bootstrap_secret).digest()
    session = None
    # Cookies have no port attribute. The native host must use a dedicated
    # nonpersistent WebView store in addition to this port-specific name.
    cookie_name = b"threaddesk_family_" + host.rsplit(b":", 1)[1]
    origin = b"http://" + host
    graph_responses = graph_view_responses()
    session_routes = {SESSION_PATH, GRAPH_PATH, *graph_responses}
    routes = {BOOTSTRAP_PATH, *session_routes}

    async def app(scope, receive, send):
        nonlocal bootstrap, session
        fields = {}
        for key, value in scope.get("headers", []):
            fields.setdefault(key, []).append(value)
        browser = fields.get(b"sec-fetch-site", [])
        origins = fields.get(b"origin", [])
        referers = fields.get(b"referer", [])
        exact_origin = (
            fields.get(b"host") == [host]
            and origins in ([], [origin])
            and browser in ([], [b"none"], [b"same-origin"])
            and (
                not referers
                or len(referers) == 1
                and referers[0].startswith(origin + b"/")
            )
            and not any(
                key
                in {
                    b"authorization",
                    b"forwarded",
                    b"transfer-encoding",
                    b"content-length",
                }
                or key.startswith(b"x-forwarded-")
                for key in fields
            )
        )
        path = scope.get("path")
        if path not in routes:
            return await fallback(scope, receive, send)
        permitted = (
            scope.get("method") == "GET"
            and scope.get("scheme") == "http"
            and scope.get("raw_path") == path.encode("ascii")
            and not scope.get("query_string")
            and exact_origin
            and retained()
        )
        cookie = fields.get(b"cookie", [])
        secret = fields.get(b"x-threaddesk-bootstrap", [])
        headers = [
            (b"cache-control", b"no-store"),
        ]
        accepted = False
        if permitted and path == BOOTSTRAP_PATH and not cookie and len(secret) == 1:
            if bootstrap is not None and hmac.compare_digest(
                hashlib.sha256(secret[0]).digest(), bootstrap
            ):
                bootstrap = None
                token = secrets.token_hex(32).encode("ascii")
                session = hashlib.sha256(token).digest()
                headers.append(
                    (
                        b"set-cookie",
                        cookie_name
                        + b"="
                        + token
                        + b"; Path="
                        + SESSION_PATH.encode("ascii")
                        + b"; HttpOnly; SameSite=Strict",
                    )
                )
                accepted = True
        elif permitted and path in session_routes and not secret and len(cookie) == 1:
            name, _, token = cookie[0].partition(b"=")
            accepted = (
                session is not None
                and name == cookie_name
                and len(token) == 64
                and hmac.compare_digest(hashlib.sha256(token).digest(), session)
            )
        content_type, body = b"application/json", b""
        if accepted:
            if path in graph_responses:
                content_type, body = graph_responses[path]
            else:
                body = graph if path == GRAPH_PATH else SESSION_STATE
        headers.extend(
            (
                (b"content-type", content_type),
                (b"content-security-policy", GRAPH_CSP),
                (b"x-content-type-options", b"nosniff"),
                (b"referrer-policy", b"same-origin"),
            )
        )
        await send(
            {
                "type": "http.response.start",
                "status": 200 if accepted else 404,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})

    return app


def readiness_app(receipt, proof, host, retained):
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
            and retained()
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
    from threaddesk.core.errors import ThreadDeskError

    try:
        if (
            sys.platform != "darwin"
            or os.isatty(0)
            or not stat.S_ISFIFO(os.fstat(0).st_mode)
        ):
            raise ValueError("private macOS input pipe required")
        challenge, proof, webview_requested = read_start(0)
        if webview_requested and not stat.S_ISFIFO(os.fstat(1).st_mode):
            raise ValueError("private response pipe required")
        with (
            fixture_lease() as retained,
            socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener,
        ):
            listener.bind(("127.0.0.1", 0))
            listener.listen(16)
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
            owner_closed = threading.Event()

            def available():
                return not owner_closed.is_set() and retained()

            private_response = receipt
            app = readiness_app(receipt, proof, host.encode("ascii"), available)
            if webview_requested:
                bootstrap = secrets.token_hex(32)
                app = webview_session(
                    host.encode("ascii"),
                    available,
                    bootstrap.encode("ascii"),
                    synthetic_graph(),
                    app,
                )
                private_response = {**receipt, "webview_bootstrap_secret": bootstrap}
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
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
                if not server.started or not retained():
                    raise ValueError("listener unavailable")
                print(json.dumps(private_response, separators=(",", ":")), flush=True)
                if os.read(0, 1) or not retained():
                    raise ValueError("control pipe or fixture root changed")
            finally:
                owner_closed.set()
                server.should_exit = True
                worker.join(timeout=3)
    except (OSError, RuntimeError, ValueError, KeyError, ThreadDeskError):
        # Keep paths, authorization, protocol contents and exception text private.
        print("ThreadDesk Family readiness refused", file=sys.stderr)
        return 2
    return 0
