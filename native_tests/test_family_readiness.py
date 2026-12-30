"""Verify the packaged pilot boot without a product UI or real account data."""

from __future__ import annotations

import http.client
import json
import os
import select
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging/tauri/backend/server.py"
SCHEMA = "threaddesk.family.embed.v1"
CHALLENGE = "a" * 64
PROOF = "b" * 64
BOOT = "/_native/webview-bootstrap"
SESSION = "/_native/webview-session"
GRAPH = SESSION + "/graph"
GRAPH_VIEW = SESSION + "/graph-view"
GRAPH_ASSETS = SESSION + "/graph-assets/"
BOOT_HEADER = "X-ThreadDesk-Bootstrap"


pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="macOS packaged helper only"
)


def start(home, frame, flag="--family-helper-v1"):
    env = {
        "HOME": str(home),
        "THREADDESK_HOME": str(home),
        "THREADDESK_STORAGE": "json",
        "PYTHONPATH": str(ROOT / "src"),
        "PATH": "/usr/bin:/bin",
    }
    child = subprocess.Popen(
        [sys.executable, "-B", str(SCRIPT), flag],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    child.stdin.write(frame)
    child.stdin.flush()
    return child


def wait_frame(child):
    assert select.select([child.stdout], [], [], 10)[0], "no bounded response"
    return child.stdout.readline(2048)


def close(child):
    child.stdin.close()
    try:
        return child.wait(timeout=10)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


def request(origin, path="/_native/ready", headers=None, method="GET"):
    return build_opener(ProxyHandler({})).open(
        Request(origin + path, headers=headers or {}, method=method), timeout=3
    )


@pytest.fixture
def home():
    with tempfile.TemporaryDirectory(
        prefix="threaddesk-family-", dir="/Users/Shared"
    ) as scratch:
        yield Path(scratch)


def test_same_owned_listener_answers_only_fresh_authenticated_readiness(home):
    frame = (
        json.dumps({"schema": SCHEMA, "challenge": CHALLENGE, "proof": PROOF}) + "\n"
    ).encode()
    existing = home / "preserve.json"
    existing.write_text('{"synthetic":true}')
    child = start(home, frame)
    try:
        raw = wait_frame(child)
        assert PROOF.encode() not in raw
        receipt = json.loads(raw)
        assert receipt == {
            "schema": SCHEMA,
            "status": "ready",
            "challenge": CHALLENGE,
            "helper_pid": child.pid,
            "listener_pid": child.pid,
            "parent_pid": os.getpid(),
            "origin": receipt["origin"],
        }
        assert receipt["origin"].startswith("http://127.0.0.1:")
        headers = {"Authorization": f"Bearer {PROOF}"}
        with request(receipt["origin"], headers=headers) as response:
            assert json.load(response) == receipt
            assert response.headers["Cache-Control"] == "no-store"
        for path, request_headers, method in (
            ("/_native/ready", {}, "GET"),
            ("/_native/ready", {"Authorization": "Bearer " + CHALLENGE}, "GET"),
            ("/_native/ready", {**headers, "Origin": "https://example.invalid"}, "GET"),
            ("/_native/ready", {**headers, "Host": "example.invalid"}, "GET"),
            ("/_native/ready", headers, "POST"),
            ("/", headers, "GET"),
            (BOOT, {BOOT_HEADER: PROOF}, "GET"),
            (SESSION, {"Cookie": "threaddesk_family_unused=unused"}, "GET"),
            (GRAPH, headers, "GET"),
        ):
            with pytest.raises(HTTPError) as error:
                request(receipt["origin"], path, request_headers, method)
            assert error.value.code == 404 and error.value.read() == b""
        duplicate = start(home, frame)
        try:
            assert wait_frame(duplicate) == b""
        finally:
            assert close(duplicate) == 2
        assert child.poll() is None
    finally:
        assert close(child) == 0
    assert {p.name for p in home.iterdir()} == {"preserve.json"}
    assert existing.read_text() == '{"synthetic":true}'
    with pytest.raises(OSError):
        socket.create_connection(
            ("127.0.0.1", int(receipt["origin"].rsplit(":", 1)[1])), timeout=1
        )


@pytest.mark.parametrize(
    ("frame", "flag"),
    [
        (b"{}\n", "--family-helper-v1"),
        (b"x" * 1025 + b"\n", "--family-helper-v1"),
        (
            (
                f'{{"schema":"other","schema":"{SCHEMA}","challenge":"{CHALLENGE}",'
                f'"proof":"{PROOF}"}}\n'
            ).encode(),
            "--family-helper-v1",
        ),
        (b"{}\n", "--family-helper-v2"),
    ],
)
def test_invalid_private_boot_never_falls_back_to_public_startup(home, frame, flag):
    child = start(home, frame, flag)
    try:
        assert wait_frame(child) == b""
    finally:
        assert close(child) == 2
    assert not list(home.iterdir())


def test_alias_is_refused_before_any_fixture_storage_is_created(home):
    real = home / "real-root"
    real.mkdir(mode=0o700)
    alias = home / "alias"
    alias.symlink_to(real, target_is_directory=True)
    frame = (
        json.dumps({"schema": SCHEMA, "challenge": CHALLENGE, "proof": PROOF}) + "\n"
    ).encode()
    child = start(alias, frame)
    try:
        assert wait_frame(child) == b""
    finally:
        assert close(child) == 2
    assert not list(real.iterdir())


def test_replaced_fixture_root_refuses_readback_and_preserves_both_directories(home):
    original = home / "original"
    changed = home / "changed"
    original.mkdir(mode=0o700)
    (original / "old.json").write_text("{}")
    frame = (
        json.dumps({"schema": SCHEMA, "challenge": CHALLENGE, "proof": PROOF}) + "\n"
    ).encode()
    child = start(original, frame)
    try:
        receipt = json.loads(wait_frame(child))
        original.rename(changed)
        original.mkdir(mode=0o700)
        (original / "new.json").write_text("{}")
        with pytest.raises(HTTPError) as error:
            request(receipt["origin"], headers={"Authorization": f"Bearer {PROOF}"})
        assert error.value.code == 404
    finally:
        assert close(child) == 2
    assert (changed / "old.json").read_text() == "{}"
    assert (original / "new.json").read_text() == "{}"


def webview_start(home):
    frame = (
        json.dumps(
            {"schema": SCHEMA, "challenge": CHALLENGE, "proof": PROOF, "webview": True}
        )
        + "\n"
    ).encode()
    child = start(home, frame)
    receipt = json.loads(wait_frame(child))
    secret = receipt.pop("webview_bootstrap_secret")
    assert len(secret) == 64 and secret not in {CHALLENGE, PROOF}
    with request(
        receipt["origin"], headers={"Authorization": f"Bearer {PROOF}"}
    ) as response:
        assert json.load(response) == receipt
    return child, receipt["origin"], secret


def denied(origin, path, headers=None, method="GET"):
    with pytest.raises(HTTPError) as error:
        request(origin, path, headers, method)
    assert error.value.code == 404 and error.value.read() == b""
    assert error.value.headers.get("Set-Cookie") is None


def duplicate_header_is_denied(origin, path, name, value):
    host, port = origin.removeprefix("http://").split(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=3)
    try:
        connection.putrequest("GET", path)
        connection.putheader(name, value)
        connection.putheader(name, value)
        connection.endheaders()
        response = connection.getresponse()
        assert response.status == 404 and response.read() == b""
    finally:
        connection.close()


def test_webview_session_accepts_only_one_concurrent_exact_bootstrap(home):
    child, origin, secret = webview_start(home)
    try:
        headers = {BOOT_HEADER: secret}
        denied(origin, BOOT)
        denied(origin, BOOT, {"Authorization": f"Bearer {PROOF}"})
        denied(origin, BOOT, {BOOT_HEADER: PROOF})
        denied(origin, BOOT, {**headers, "Cookie": "ambient=refused"})
        denied(origin, BOOT, {**headers, "Host": "127.0.0.1:1"})
        denied(origin, BOOT, {**headers, "Origin": "http://127.0.0.1:1"})
        denied(origin, BOOT, {**headers, "Referer": "http://127.0.0.1:1/"})
        denied(origin, BOOT, {**headers, "Sec-Fetch-Site": "same-site"})
        denied(origin, BOOT, {**headers, "X-Forwarded-Host": origin})
        denied(origin, BOOT, {**headers, "Content-Length": "0"})
        denied(origin, BOOT + "?reset=1", headers)
        denied(origin, BOOT, headers, "POST")
        denied(origin, SESSION, headers)
        duplicate_header_is_denied(origin, BOOT, BOOT_HEADER, secret)

        concurrent = Barrier(2)

        def redeem():
            concurrent.wait(timeout=3)
            try:
                with request(origin, BOOT, {**headers, "Origin": origin}) as response:
                    assert json.load(response)["state"] == "active"
                    return response.headers["Set-Cookie"]
            except HTTPError as error:
                assert error.code == 404 and error.read() == b""
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: redeem(), range(2)))
        assert outcomes.count(None) == 1
        (issued,) = [item for item in outcomes if item is not None]
        cookie = issued.split(";", 1)[0]
        assert cookie.startswith("threaddesk_family_" + origin.rsplit(":", 1)[1] + "=")
        assert f"; Path={SESSION}; HttpOnly; SameSite=Strict" in issued
        assert "Domain=" not in issued
        assert secret not in issued and PROOF not in issued

        denied(origin, BOOT, headers)
        denied(origin, SESSION, {"Cookie": cookie + "; ambient=refused"})
        denied(origin, SESSION, {"Cookie": cookie, "Origin": "https://example.invalid"})
        duplicate_header_is_denied(origin, SESSION, "Cookie", cookie)
        denied(origin, "/map", {"Cookie": cookie})
        with request(
            origin, SESSION, {"Cookie": cookie, "Sec-Fetch-Site": "same-origin"}
        ) as response:
            assert json.load(response) == {
                "schema": "threaddesk.family.webview-session.v1",
                "state": "active",
            }
            assert response.headers["Set-Cookie"] is None
            assert response.headers["Cache-Control"] == "no-store"
    finally:
        assert close(child) == 0
    assert child.stdout.read() == child.stderr.read() == b""
    assert not list(home.iterdir())

    fresh, next_origin, fresh_secret = webview_start(home)
    try:
        assert fresh_secret != secret
        denied(next_origin, BOOT, {BOOT_HEADER: secret})
        # A cookie sent to a different loopback port must fail even with its name rewritten.
        old_token = cookie.split("=", 1)[1]
        denied(
            next_origin,
            SESSION,
            {
                "Cookie": "threaddesk_family_"
                + next_origin.rsplit(":", 1)[1]
                + "="
                + old_token
            },
        )
        with request(next_origin, BOOT, {BOOT_HEADER: fresh_secret}) as response:
            assert response.headers["Set-Cookie"]
    finally:
        assert close(fresh) == 0


def test_private_graph_projects_only_the_helpers_disposable_store(home):
    from threaddesk.api.service import ThreadService
    from threaddesk.storage.json_store import JsonStore

    seeded = ThreadService(JsonStore(home))
    foreign = seeded.create_node("project", "Foreign synthetic project")

    def profile_bytes():
        return {
            path.relative_to(home): path.read_bytes()
            for path in home.rglob("*")
            if path.is_file()
        }

    before = profile_bytes()
    child, origin, secret = webview_start(home)
    try:
        denied(origin, GRAPH, {BOOT_HEADER: secret})
        denied(origin, GRAPH_VIEW)
        denied(origin, GRAPH_ASSETS + "map-shapes.js")
        with request(origin, BOOT, {BOOT_HEADER: secret}) as response:
            cookie = response.headers["Set-Cookie"].split(";", 1)[0]
        headers = {"Cookie": cookie}
        denied(origin, GRAPH + "?limit=1", headers)
        denied(origin, SESSION + "/%67raph", headers)
        denied(origin, GRAPH, {**headers, "Origin": "https://example.invalid"})
        denied(origin, GRAPH, headers, "POST")
        denied(origin, GRAPH_VIEW, {**headers, "Origin": "http://127.0.0.1:1"})
        denied(origin, GRAPH_VIEW, headers, "POST")
        denied(origin, GRAPH_ASSETS + "map-shapes.js", headers, "POST")
        denied(origin, GRAPH_ASSETS + "map.js", headers)
        denied(origin, SESSION + "/api/graph/views", headers)
        with request(origin, GRAPH_VIEW, headers) as response:
            assert response.headers["Content-Type"] == "text/html; charset=utf-8"
            assert response.headers["Cache-Control"] == "no-store"
            assert "default-src 'none'" in response.headers["Content-Security-Policy"]
            assert (
                "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
            )
            html = response.read()
            assert b"data-map-world" in html
            assert b"data-map-inspector" not in html
            assert b"map-shapes.js" in html
        with request(origin, GRAPH_ASSETS + "map-shapes.js", headers) as response:
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert (
                response.read()
                == (ROOT / "src/threaddesk/ui/static/map-shapes.js").read_bytes()
            )
        with request(origin, GRAPH, headers) as response:
            raw = response.read()
            assert response.headers["Cache-Control"] == "no-store"
        graph = json.loads(raw)
        assert graph["schema"] == "threaddesk.graph.v2"
        assert graph["filters"]["limit"] == 8 and graph["returned"] == 2
        assert graph["activity_status"] == "ready"
        project, task = graph["nodes"]
        assert (project["kind"], project["title"]) == (
            "project",
            "Family fixture project",
        )
        assert (task["kind"], task["title"]) == ("task", "Family fixture task")
        (edge,) = graph["relations"]
        assert (edge["kind"], edge["source_id"], edge["target_id"]) == (
            "contains",
            project["id"],
            task["id"],
        )
        assert foreign.id.encode() not in raw and str(home).encode() not in raw
        with request(origin, GRAPH, headers) as response:
            assert response.read() == raw
    finally:
        assert close(child) == 0
    assert profile_bytes() == before


def test_operator_requires_real_profile_directory(tmp_path):
    root = tmp_path.resolve()
    (root / "threads").mkdir()
    root.chmod(0o700)
    backend = ROOT / "packaging/swiftui/Sources/Backend.swift"
    code = backend.read_text() + """
let root = URL(fileURLWithPath: ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"]!)
guard Backend.operatorRoot == nil else { exit(2) }
guard Backend.checkedOperatorRoot(root) != nil else { exit(2) }
let threads = root.appendingPathComponent("threads")
let other = root.appendingPathComponent("elsewhere")
try FileManager.default.moveItem(at: threads, to: other)
try FileManager.default.createSymbolicLink(at: threads, withDestinationURL: other)
guard Backend.checkedOperatorRoot(root) == nil else { exit(2) }
"""
    subprocess.run(["/usr/bin/swift", "-module-cache-path", str(root / "modules"), "-"],
                   input=code, text=True, check=True, timeout=100,
                   env={**os.environ, "HOME": str(root), "TD_SWIFT_TEST_HOME": str(root)})
