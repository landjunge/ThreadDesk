"""ThreadDesk desktop entry point for packaged applications."""
from __future__ import annotations

from contextlib import contextmanager
from html import escape
import socket
import sys
import threading
import time
from urllib.request import ProxyHandler, build_opener

from threaddesk.storage.portable_backup import base_root
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.maintenance import starting
from threaddesk.services.desktop_runtime import desktop_listener, isolated_self_test


def free_port() -> int:
    """Diagnostic compatibility helper; startup reserves its socket instead."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def urlopen(url: str, timeout: float = 3.0):
    """Local readiness checks must never use an environment HTTP proxy."""
    return build_opener(ProxyHandler({})).open(url, timeout=timeout)


def wait_until_ready(url: str, timeout: float = 15.0, thread=None) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if thread is not None and not thread.is_alive():
            raise RuntimeError("Der lokale ThreadDesk-Server wurde unerwartet beendet.")
        try:
            with urlopen(url, timeout=0.5) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.1)
    raise RuntimeError("ThreadDesk konnte nicht gestartet werden.")


@contextmanager
def running_server(listener):
    import uvicorn
    from threaddesk.ui.server import create_app

    port = listener.getsockname()[1]
    # Windowed Windows executables have no stdout/stderr. The default console
    # formatter calls isatty() during setup and prevents startup in that case.
    server = uvicorn.Server(uvicorn.Config(
        create_app(), host="127.0.0.1", port=port, log_level="error", log_config=None, proxy_headers=False,
    ))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]},
                              daemon=True, name="threaddesk-server")
    thread.start()
    url = f"http://127.0.0.1:{port}"
    try:
        # Readiness must not render a potentially large workspace home page.
        wait_until_ready(url + "/static/style.css", thread=thread)
        yield url
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    if thread.is_alive():
        raise RuntimeError("ThreadDesk konnte den lokalen Server nicht sauber beenden.")


def self_test() -> int:
    with isolated_self_test():
        # Resolve the store only after replacing the real data-directory setting.
        with starting(lambda: desktop_listener(JsonStore(base_root()))) as listener, running_server(listener) as url:
            with urlopen(url + "/migration?lang=en", timeout=3) as response:
                page = response.read().decode("utf-8")
                assert response.status == 200
            assert 'data-testid="migration-center"' in page
            assert 'lang="en"' in page
            for asset in ("app.js", "map.js", "style.css", "htmx.min.js", "alpine.min.js"):
                with urlopen(url + "/static/" + asset, timeout=3) as response:
                    assert response.status == 200 and response.read(), asset
    print("ThreadDesk desktop package and migration page: OK; isolated workspace and bundled assets checked")
    return 0


def main() -> int:
    from threaddesk.ui.packaged_commands import dispatch
    command_result = dispatch(sys.argv[1:])
    if command_result is not None:
        return command_result
    if len(sys.argv) == 3 and sys.argv[1] == "--library-command":
        from threaddesk.ui.cli import main as library_cli
        return library_cli(["library", "--request", sys.argv[2]])
    if len(sys.argv) == 3 and sys.argv[1] == "--file-format-pdf-worker":
        from threaddesk.services.file_formats.pdf_worker import main as pdf_main
        return pdf_main(sys.argv[2]) or 0
    if "--self-test" in sys.argv:
        return self_test()
    import webview

    try:
        with starting(lambda: desktop_listener(JsonStore(base_root()))) as listener, running_server(listener) as url:
            webview.create_window(
                "ThreadDesk", url + "/", width=1360, height=900,
                min_size=(940, 640), background_color="#0d0e13",
            )
            webview.start()
        return 0
    except Exception as exc:
        # Packaged apps often have no visible console. Show an actionable message.
        message = escape(str(exc))
        webview.create_window("ThreadDesk – Start nicht möglich", html=(
            '<html lang="de"><meta charset="utf-8"><body>'
            '<h1>ThreadDesk konnte nicht starten</h1><p>' + message + '</p>'
            '<p>Deine gespeicherten Threads werden nicht zurückgesetzt.</p></body></html>'
        ), width=640, height=360)
        webview.start()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
