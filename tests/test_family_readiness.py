"""Verify the packaged pilot boot without a product UI or real account data."""

from __future__ import annotations

import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging/tauri/backend/server.py"
SCHEMA = "threaddesk.family.embed.v1"
CHALLENGE = "a" * 64
PROOF = "b" * 64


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
