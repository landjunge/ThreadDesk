"""Local ThreadDesk UI. Talks only to ThreadService. Never executes."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from threaddesk.api.service import ThreadService
from threaddesk.ui.search_ranking import classify_hits
from threaddesk import __version__
from threaddesk.build_info import BUILD_DESCRIPTION, BUILD_ID, VisibleBuildLabel
from threaddesk.core import i18n
from threaddesk.core.errors import (
    InvalidState,
    ManagementError,
    NotFound,
    ThreadDeskError,
)
from threaddesk.core.models import (
    ENTRY_TYPES,
    NODE_KINDS,
    NODE_STATUSES,
    RELATION_KINDS,
    STATUSES,
    Thread,
)
from threaddesk.server_sync.desktop import install_routes as install_sync_routes
from threaddesk.server_sync.store import SyncError
from threaddesk.services.actors import ActorRegistry
from threaddesk.services.commands.model import workspace_identity
from threaddesk.services.commands.schemas import ID
from threaddesk.services.library_bridge import contract as library_bridge_contract
from threaddesk.services.library_commands import execute as execute_library_command
from threaddesk.services.library_import import LibraryImporter, LibraryImportError
from threaddesk.services.migration import (
    AtomicImportError,
    BundleValidationError,
    ImportBlocked,
    ImportOutcomeUncertain,
    MigrationPreviewService,
    MigrationReviewService,
)
from threaddesk.services.room_sync import RoomBook
from threaddesk.services.whiteboard_lifecycle import WhiteboardService, effective_entries
from threaddesk.storage.json_store import JsonStore
from threaddesk.storage.portable_backup import (
    activate_profile,
    base_root,
    export_backup,
    profiles,
    restore_backup,
    selected_profile,
)
from threaddesk.storage.sqlite_store import SQLiteStore
from threaddesk.storage.workspace_backup import BackupError
from threaddesk.ui.http_access import LocalHTTPAccess, require_ui_csrf, safe_return_path
from threaddesk.ui.thread_mutations import install as install_thread_mutations
from threaddesk.ui.thread_mutations import rejection_response

HERE = Path(__file__).resolve().parent
TEMPLATES_DIR = HERE / "templates"
STATIC_DIR = HERE / "static"
WRITE_STATUSES = tuple(s for s in STATUSES if s != "archived")
_BOARD_FIELDS = {
    "actor",
    "actor_type",
    "entry_type",
    "content",
    "task_id",
    "handoff_id",
    "run_id",
    "metadata",
    "external_key",
    "created_at",
}


def _svc() -> ThreadService:
    root, backend = selected_profile(base_root())
    if (backend or os.environ.get("THREADDESK_STORAGE")) == "sqlite":
        return ThreadService(store=SQLiteStore(root))
    return ThreadService(store=JsonStore(root))


def _last_packet(svc: ThreadService, thread: Thread | None) -> dict | None:
    if thread is None:
        return None
    files = [
        svc.store.artifact_path(name)
        for name in ("gnom.json", "handoff.json", "grok.json")
    ]
    files = [p for p in files if p.exists()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("thread_id") == thread.id:
            return data
    return None


LANGUAGE_COOKIE = "threaddesk_lang"
REGISTER_COOKIE = "threaddesk_register"


def _language(request: Request) -> str:
    """Keep a saved preference, then this view's choice, then browser language."""
    cookie = request.cookies.get(LANGUAGE_COOKIE)
    if cookie in i18n.LANGUAGES:
        return cookie
    chosen = request.query_params.get("lang")
    if chosen:
        return i18n.normalise(chosen)
    chosen = request.headers.get("x-threaddesk-view-language") or _view_choice(request, "lang")
    if chosen:
        return i18n.normalise(chosen)
    return i18n.from_accept_header(request.headers.get("accept-language"))


def _view_choice(request: Request, key: str) -> str | None:
    """Read transient display context only from a validated local Referer."""
    values = parse_qs(urlsplit(safe_return_path(request)).query).get(key)
    return values[0] if values else None


def _register(request: Request) -> str:
    """Keep a saved register, then the current view, then the plain default.

    Anders als bei der Sprache fragen wir den Browser nicht: Klartext ist der
    Normalfall fuer alle, und wer Fachwoerter will, sagt es einmal.
    """
    cookie = request.cookies.get(REGISTER_COOKIE)
    if cookie in i18n.REGISTERS:
        return cookie
    chosen = (request.query_params.get("mode")
              or request.headers.get("x-threaddesk-view-register")
              or _view_choice(request, "mode"))
    if chosen:
        return i18n.normalise_register(chosen)
    return i18n.DEFAULT_REGISTER


def _browser_strings(language: str, register: str) -> str:
    return json.dumps(
        {
            key: value
            for key, value in i18n.catalog_for(language, register).items()
            if key.startswith(("browser.", "ui.mutation_", "trash."))
        },
        ensure_ascii=False,
    )


_SEARCH_PAGE = 20
_THREAD_SEARCH: dict = {}


class _SearchView:
    """Read-only stand-in. Opening the page must not create store directories."""

    def __init__(self, root: Path):
        self.root = root
        self.workspace_path = root
        self.threads_dir = root / "threads"
        self._pending = None

    def search_adapter(self):
        from threaddesk.storage.search_source import JsonSearchAdapter
        return JsonSearchAdapter(self)

    def list_trash_entries(self):
        folder = self.root / "trash"
        if not folder.is_dir() or folder.is_symlink():
            return []
        found = []
        for path in sorted(folder.glob("*.json")):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            if isinstance(data, dict):
                found.append(data)
        return found

    def get_object_lifecycle(self, kind, object_id):
        items = [
            item for item in self.list_trash_entries()
            if item.get("kind") == kind and item.get("object_id") == object_id
        ]
        if not items:
            return None
        return max(items, key=lambda item: item.get("generation") or 0)

    def object_in_trash(self, kind, object_id) -> bool:
        entry = self.get_object_lifecycle(kind, object_id)
        return entry is not None and entry.get("state") in {"trashed", "purged"}


def _clip_query(value: str) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = []
    for char in value:
        code = ord(char)
        if code < 32 or 127 <= code <= 159:
            cleaned.append(" ")
        else:
            cleaned.append(char)
    kept = []
    size = 0
    for term in "".join(cleaned).split():
        if len(kept) == 16:
            break
        piece = term.encode("utf-8")
        extra = len(piece) if not kept else len(piece) + 1
        if size + extra > 512:
            if not kept:
                kept.append(piece[:512].decode("utf-8", "ignore"))
            break
        kept.append(term)
        size += extra
    return " ".join(kept)


def _thread_filter(value: str):
    import re
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        return value
    return None


def _sort_name(value: str) -> str:
    if value == "priority":
        return value
    if value in {"rank", "relevance"}:
        return "relevance"
    return "newest"


def _search_root():
    try:
        root, backend = selected_profile(base_root())
    except BackupError:
        return None, None
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        return None, None
    return root, backend


def _thread_service(root: Path, store=None):
    from threaddesk.services.search import LocalFileOwnerPolicy, SearchService
    key = str(root)
    service = _THREAD_SEARCH.get(key)
    if service is None:
        holder = store if store is not None else _SearchView(root)
        service = SearchService(holder, LocalFileOwnerPolicy(root))
        _THREAD_SEARCH[key] = service
    return service


def _entry_hits(root: Path, query: str, sort: str, thread: str | None, cursor: str | None):
    from threaddesk.services.entry_search import search_visible_entries
    primary = {
        "query": query, "sort": "newest" if sort == "priority" else sort,
        "limit": 50 if sort == "priority" else _SEARCH_PAGE,
    }
    if thread:
        primary["thread_id"] = thread
    if cursor:
        primary["cursor"] = cursor
    try:
        found = search_visible_entries(root, **primary)
    except ManagementError:
        # Never widen a thread filter or restart at page one after a cursor error.
        return [], "", None, False
    complete = bool(
        found.get("complete") and not found.get("reasons")
        and not found.get("coverage", {}).get("may_be_incomplete", True)
    )
    return found.get("hits") or [], found.get("mode") or "", found.get("next_cursor"), complete


def _numbered_entries(title: str, ordinal: int, thread: str | None):
    """Match only active exact titles and visible ordinals, never list positions."""
    service = _svc()
    rows = []
    for board in service.list():
        if thread and board.id != thread:
            continue
        if " ".join(board.title.split()).casefold() != title.casefold():
            continue
        for entry in effective_entries(service.whiteboard(board.id)):
            if entry.ordinal == ordinal:
                rows.append(dict(thread_id=board.id, title=board.title, entry_id=entry.id,
                                 ordinal=ordinal, snippet=entry.content[:240], actor=entry.actor,
                                 created_at=entry.created_at, entry_type=entry.entry_type))
    return rows


def _thread_hits(root: Path, query: str, thread: str | None, cursor: str | None, store=None):
    from threaddesk.core.search import SearchError
    service = _thread_service(root, store)
    try:
        page = service.search(query, limit=_SEARCH_PAGE, cursor=cursor, include_archived=False)
    except SearchError:
        return [], None, False
    rows = [
        dict(thread_id=hit.thread_id, title=hit.title, field=hit.field, snippet=hit.snippet)
        for hit in page.hits if thread is None or hit.thread_id == thread
    ]
    return rows, page.next_cursor, page.complete and not page.reasons


def _more_link(query: str, sort: str, thread: str, entry_cursor, thread_cursor) -> str:
    if not entry_cursor and not thread_cursor:
        return ""
    params = {"q": query, "sort": sort}
    if thread:
        params["thread"] = thread
    if entry_cursor:
        params["next_cursor"] = entry_cursor
    if thread_cursor:
        params["thread_cursor"] = thread_cursor
    return "/search?" + urlencode(params)


def _linked_nodes(svc: ThreadService, thread: Thread | None) -> list:
    if thread is None:
        return []
    return [
        node for node in svc.list_nodes()
        if isinstance(node.metadata, dict) and node.metadata.get("thread_id") == thread.id
    ]


def _return_review_states(svc, current, entries):
    """Project current-thread decision labels only; never render another return."""
    refs = {entry.metadata.get("return_id") for entry in entries if isinstance(entry.metadata.get("return_id"), str)}
    if current is None or not refs:
        return {}
    states = {}
    for item in svc.returns():
        payload = item.get("return") or {}
        identity = payload.get("return_id")
        if identity not in refs or payload.get("thread_id") != current.id:
            continue
        decision = item.get("decision") or {}
        choice = decision.get("choice")
        states[identity] = choice if choice in {"accepted", "rejected", "rework"} else "unverified" if not decision else "unknown"
    return states


def _regular_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def _raw_thread(store, thread_id: str) -> dict | None:
    path = store.threads_dir / f"{thread_id}.json"
    if not _regular_file(path):
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("id") != thread_id:
        return None
    return data


def _note_text(data: dict) -> str:
    context = data.get("context")
    if isinstance(context, dict) and isinstance(context.get("notes"), str):
        return context["notes"].strip()
    return ""


def _has_whiteboard_file(store, thread_id: str) -> bool:
    folder = store.whiteboard_dir / thread_id
    if not folder.is_dir() or folder.is_symlink():
        return False
    try:
        for entry in os.scandir(folder):
            if entry.name.startswith(".") or not entry.name.endswith(".json"):
                continue
            if _regular_file(Path(entry.path)):
                return True
    except OSError:
        return False
    return False


# An empty thread the user just created or switched to stays open: its
# updated_at must be at most this many seconds old. A missing or unreadable
# stamp counts as old and never raises. This is not a setting. The choice
# only reads; it does not write state.json.
OPENING_FRESH_SECONDS = 15 * 60


def _opening_now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp_age_seconds(value: object, now: datetime) -> float | None:
    if not isinstance(value, str) or not value or len(value) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        return None
    return (now - parsed.astimezone(timezone.utc)).total_seconds()


def _remembered_is_fresh(data: dict) -> bool:
    now = _opening_now()
    updated = _stamp_age_seconds(data.get("updated_at"), now)
    return updated is not None and 0 <= updated <= OPENING_FRESH_SECONDS


def _newest_board(store) -> str | None:
    chosen: tuple[str, str] | None = None
    folder = store.threads_dir
    if not folder.is_dir():
        return None
    for path in folder.glob("*.json"):
        data = _raw_thread(store, path.stem)
        if data is None or data.get("status") == "archived":
            continue
        if not _has_whiteboard_file(store, path.stem):
            continue
        stamp = data.get("updated_at") if isinstance(data.get("updated_at"), str) else ""
        key = (stamp, path.stem)
        if chosen is None or key > chosen:
            chosen = key
    return None if chosen is None else chosen[1]


def _opening_choice(store) -> tuple[str | None, str | None]:
    """Read-only substitute when the remembered thread cannot be shown.

    Returns ``(fallback_id, remembered_id)``. A missing ``current_id`` keeps
    today's empty opening. Broken ``state.json`` still raises from the store.
    An empty remembered thread stays when it was touched at most
    ``OPENING_FRESH_SECONDS`` ago (created or switched to). Only an older empty thread yields to the
    newest board that already has entries.
    """
    if not hasattr(store, "threads_dir") or not hasattr(store, "whiteboard_dir"):
        return None, None
    current_id = store.get_current_id()
    if not current_id:
        return None, None
    remembered = _raw_thread(store, current_id)
    if (
        remembered is not None
        and remembered.get("status") != "archived"
        and (
            _note_text(remembered)
            or _has_whiteboard_file(store, current_id)
            or _remembered_is_fresh(remembered)
        )
    ):
        return None, None
    fallback = _newest_board(store)
    if not fallback or fallback == current_id:
        return None, None
    return fallback, current_id


def _exact_original(svc: ThreadService, request: Request) -> Thread:
    query = request.query_params
    if any(len(query.getlist(field)) != 1 for field in ("workspace_id", "thread", "view")):
        raise HTTPException(400, i18n.translate("original.binding", _language(request)))
    workspace, identity, view = query["workspace_id"], query["thread"], query["view"]
    if (
        not re.fullmatch(r"ws-[a-f0-9]{32}", workspace)
        or not re.fullmatch(ID["pattern"], identity)
        or view not in {"thread", "notes"}
    ):
        raise HTTPException(400, i18n.translate("original.invalid", _language(request)))
    if workspace != workspace_identity(svc.store):
        raise HTTPException(409, i18n.translate("original.changed", _language(request)))
    try:
        thread = svc.store.get_thread(identity)
    except NotFound as exc:
        raise HTTPException(404, i18n.translate("original.missing", _language(request))) from exc
    if thread.id != identity or thread.status == "archived":
        raise HTTPException(404, i18n.translate("original.missing", _language(request)))
    if view == "notes" and not WhiteboardService(svc).exists(thread):
        raise HTTPException(404, i18n.translate("original.missing", _language(request)))
    return thread


def _ctx(request: Request, extra: dict | None = None, *, exact_original: bool = False) -> dict:
    svc = _svc()
    substituted: str | None = None
    if exact_original:
        current = _exact_original(svc, request)
    else:
        current = svc.current()
        selected = request.query_params.get("thread")
        if request.method == "POST" and not request.url.path.endswith("/archive"):
            selected = request.path_params.get("thread_id") or selected
        if selected:
            try:
                current = svc.get(selected)
            except ThreadDeskError:
                pass
        else:
            fallback, remembered = _opening_choice(svc.store)
            if fallback:
                try:
                    current = svc.get(fallback)
                    substituted = remembered
                except ThreadDeskError:
                    substituted = None
    snapshots = svc.snapshots(current.id) if current else []
    entries = svc.whiteboard(current.id) if current else []
    board = WhiteboardService(svc).get(current.id) if current else None
    displayed_entries = effective_entries(entries)
    target = request.query_params.get("entry")
    if target and request.url.path == "/":
        if (not current or current.id != request.query_params.get("thread")
                or not any(row.id == target for row in displayed_entries)):
            raise HTTPException(status_code=404, detail="entry_not_found")
    extra = extra or {}
    lang = _language(request)
    data = {
        "request": request,
        "lang": lang,
        "register": _register(request),
        "browser_strings": _browser_strings(lang, _register(request)),
        "threads": svc.list(include_archived=False),
        "current": current,
        "current_id": current.id if current else None,
        "gate": svc.gate(),
        "snapshots": snapshots,
        "statuses": WRITE_STATUSES,
        "packet": extra.get("packet") or _last_packet(svc, current),
        "prompt_preview": None,
        "error": None,
        "notice": None,
        "opening_saved_id": substituted,
        "opening_saved_title": (
            (_raw_thread(svc.store, substituted) or {}).get("title") or substituted
            if substituted else ""
        ),
        "whiteboard": displayed_entries,
        "whiteboard_state": board,
        "return_review_states": _return_review_states(svc, current, entries),
        "stand": svc.working_stand(current.id) if current else None,
        "whiteboard_types": ENTRY_TYPES,
        "actor_marks": ActorRegistry(svc.store).marks(),
        "linked_nodes": _linked_nodes(svc, current),
        "focus_node": "",
        "room": RoomBook(svc.store).view(),
        "library_files": LibraryImporter(svc.store).for_thread(current.id) if current else [],
    }
    if current is not None:
        chosen = request.query_params.get("node") or ""
        if any(node.id == chosen for node in data["linked_nodes"]):
            data["focus_node"] = chosen
    data.update(extra)
    if exact_original:
        data["original_workspace_id"] = request.query_params["workspace_id"]
        data["original_view"] = request.query_params["view"]
    if substituted and not data.get("notice"):
        data["notice"] = i18n.translate("ui.opened_instead", lang)
    elif not substituted:
        data["opening_saved_id"] = None
        data["opening_saved_title"] = ""
    return data


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Startup is separate from HTTP GET. Restored/selected profiles are
        # refreshed by their protected POST actions, never by rendering a view.
        from threaddesk.storage.paths import prepare_workspace
        from threaddesk.storage.maintenance import async_participant
        async with async_participant():
            app.state.working_directory = prepare_workspace(base_root())
            bootstrap_profile()
            app.state.server_sync_manager.start()
            app.state.library_runtime.start()
        try:
            yield
        finally:
            app.state.library_runtime.stop()
            app.state.server_sync_manager.stop()

    app = FastAPI(title="ThreadDesk", docs_url=None, redoc_url=None,
                  dependencies=[Depends(require_ui_csrf)], lifespan=lifespan)
    app.add_middleware(LocalHTTPAccess)
    from threaddesk.ui.library_router import library_router
    app.include_router(library_router(_svc))
    from threaddesk.ui.command_router import command_router
    app.include_router(command_router(_svc))
    from threaddesk.ui.graph_control_router import graph_control_router
    app.include_router(graph_control_router(_svc))
    from threaddesk.services.library_runtime import LibraryRuntime
    app.state.library_runtime = LibraryRuntime(lambda: _svc().store)

    @app.middleware("http")
    async def refresh_library_after_commit(request: Request, call_next):
        response = await call_next(request)
        if (request.method == "POST" and response.status_code < 400
                and not request.url.path.startswith("/projects/")
                and not request.url.path.startswith(("/api/library/", "/library/", "/api/commands", "/api/graph/views", "/api/graph/v2", "/api/graph/view-control"))):
            from starlette.background import BackgroundTasks

            from threaddesk.services.library_refresh import refresh_existing
            tasks = BackgroundTasks()
            if response.background is not None:
                tasks.add_task(response.background)
            def refresh_selected():
                store = _svc().store
                try:
                    refresh_existing(store)
                finally:
                    if hasattr(store, "connection"):
                        store.connection.close()
            tasks.add_task(refresh_selected)
            response.background = tasks
        return response

    def bootstrap_profile() -> None:
        store = _svc().store
        try:
            # Controlled app/profile startup, before serving its GET views.
            # Keep existing identities, module enablement and grants unchanged.
            ActorRegistry(store).instance_id()
            from threaddesk.services.graph_view_control import GraphViewControlService
            GraphViewControlService(store).reset_runtime()
        finally:
            if isinstance(store, SQLiteStore):
                store.connection.close()
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    # Kein sichtbarer Text gehoert direkt ins Template — nur Schluessel.
    @pass_context
    def _t(context, key: str, **values: object) -> str:
        return i18n.translate(key, context.get("lang") or i18n.DEFAULT_LANGUAGE,
                              context.get("register") or i18n.DEFAULT_REGISTER,
                              **values)

    from threaddesk.services import family_github
    templates.env.globals["github_products"] = family_github.PRODUCTS
    templates.env.globals["mutation_id"] = lambda: uuid4().hex
    templates.env.globals["t"] = _t
    templates.env.globals["languages"] = i18n.LANGUAGES
    templates.env.globals["language_names"] = i18n.LANGUAGE_NAMES
    templates.env.globals["registers"] = i18n.REGISTERS
    templates.env.globals["showbox_base_url"] = os.environ.get(
        "THREADDESK_SHOWBOX_BASE_URL", "https://v2202608211799501333.goodsrv.de/showbox/v1/"
    )
    templates.env.globals.update(
        product_version=__version__, build_label=VisibleBuildLabel(), build_description=BUILD_DESCRIPTION, build_id=BUILD_ID,
    )
    from threaddesk.ui.project_memory_router import project_memory_router
    app.include_router(project_memory_router(_svc, templates, _language, _register, _browser_strings))
    from threaddesk.ui.project_start_router import project_start_router
    app.include_router(project_start_router(_svc, templates, _language, _register, _browser_strings))
    from threaddesk.ui.project_plan_router import project_plan_router
    app.include_router(project_plan_router(_svc, templates, _language, _register, _browser_strings))
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def workspace(request: Request, extra: dict | None = None) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "partials/workspace.html", _ctx(request, extra)
        )

    def sync_page(request: Request, extra: dict) -> HTMLResponse:
        selected = _svc().store.get_thread(request.path_params['thread_id'], include_trashed=True)
        return templates.TemplateResponse(request,'server_sync.html',_ctx(request,{**extra,'current':selected}))

    install_sync_routes(app, lambda: _svc(), sync_page)
    install_thread_mutations(app, lambda: _svc(), workspace, _language)
    from threaddesk.ui.whiteboard_router import install as install_whiteboards
    install_whiteboards(app, _svc, workspace, _language,
        lambda request: templates.TemplateResponse(request, "whiteboards.html",
            _ctx(request, {"boards": WhiteboardService(_svc()).list(include_archived=True)})))

    @app.exception_handler(ThreadDeskError)
    async def _on_error(request: Request, exc: ThreadDeskError) -> Response:
        if isinstance(exc, ManagementError):
            return rejection_response(request, exc, _language(request))
        if request.url.path.startswith("/api/"):
            status = 404 if isinstance(exc, NotFound) else 400
            return JSONResponse(
                {"error": type(exc).__name__, "detail": str(exc)},
                status_code=status,
            )
        html = workspace(
            request, {"error": i18n.translate("ui.error", _language(request))}
        )
        html.status_code = 400
        return html

    app.add_exception_handler(SyncError, _on_error)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, thread: Optional[str] = None) -> HTMLResponse:
        exact = "workspace_id" in request.query_params or "view" in request.query_params
        return templates.TemplateResponse(request, "index.html", _ctx(request, exact_original=exact))

    def data_page(request: Request, **extra) -> HTMLResponse:
        active, _ = selected_profile(base_root())
        return templates.TemplateResponse(request, "data.html", _ctx(request, {
            "restored_profile": active != base_root(), "profiles": profiles(base_root()),
            "active_profile": active.name, **extra,
        }))

    @app.get("/data", response_class=HTMLResponse)
    def data_view(request: Request) -> HTMLResponse:
        return data_page(request)

    @app.get("/trash", response_class=HTMLResponse)
    def trash_view(request: Request) -> HTMLResponse:
        language, register = _language(request), _register(request)
        strings = {key: value for key, value in i18n.catalog_for(language, register).items() if key.startswith("trash.")}
        return templates.TemplateResponse(request, "trash.html", _ctx(request, {"trash_strings": json.dumps(strings, ensure_ascii=False)}))

    @app.post("/data/download")
    def data_download(request: Request) -> Response:
        store = _svc().store
        staging = tempfile.TemporaryDirectory(prefix='threaddesk-download-')
        try:
            path = Path(staging.name) / 'backup.zip'
            export_backup(store, path)
            return FileResponse(path, media_type="application/zip", filename="ThreadDesk-backup.zip",
                                headers={"Cache-Control": "no-store"}, background=BackgroundTask(staging.cleanup))
        except BackupError:
            staging.cleanup()
            response = data_page(request, error=i18n.translate("data.backup_error", _language(request)))
            response.status_code = 400
            return response
        finally:
            if isinstance(store, SQLiteStore):
                store.connection.close()

    @app.post("/data/restore", response_class=HTMLResponse)
    async def data_restore(request: Request, backup: UploadFile = File(...),
                           confirm: str = Form("")) -> Response:
        try:
            if confirm != "yes":
                raise BackupError("backup_confirmation")
            await run_in_threadpool(restore_backup, backup.file, base_root())
            bootstrap_profile()
            return RedirectResponse("/?restored=1", status_code=303)
        except BackupError:
            response = data_page(request, error=i18n.translate("data.restore_error", _language(request)))
            response.status_code = 400
            return response
        finally:
            await backup.close()

    @app.post("/data/profile")
    def data_profile(request: Request, name: str = Form(...)) -> Response:
        try:
            activate_profile(base_root(), name)
            bootstrap_profile()
            return RedirectResponse("/", status_code=303)
        except BackupError:
            response = data_page(request, error=i18n.translate("data.restore_error", _language(request)))
            response.status_code = 400
            return response

    def library_page(request: Request, **extra) -> HTMLResponse:
        catalog = LibraryImporter(_svc().store).catalog()
        working = getattr(app.state, "working_directory", None)
        if working and not catalog.get("source"):
            catalog = {**catalog, "source": str(working)}
        return templates.TemplateResponse(
            request, "library_import.html", _ctx(request, {"library": catalog, **extra}),
        )

    @app.get("/api/desktop/project-map")
    def native_map(focus: str = "", query: str = "", kind: str = "", status: str = "",
                   project_id: str = "", center: str = "", hops: int = 0, offset: int = 0):
        from threaddesk.services.project_map import project_map
        return JSONResponse(project_map(_svc(), focus=focus, query=query, kind=kind, status=status,
                                        project_id=project_id, center=center, hops=hops, offset=max(0,offset)),
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/desktop/library")
    def native_library() -> JSONResponse:
        return JSONResponse(LibraryImporter(_svc().store).catalog(), headers={"Cache-Control": "no-store"})

    @app.get("/api/desktop/rooms")
    def native_rooms() -> JSONResponse:
        return JSONResponse(RoomBook(_svc().store).view(), headers={"Cache-Control": "no-store"})

    @app.get("/library", response_class=HTMLResponse)
    def library_view(request: Request) -> HTMLResponse:
        return library_page(request)

    def _library_summary(request: Request, summary: dict) -> HTMLResponse:
        notice = i18n.translate(
            "library.summary", _language(request),
            stored=summary["stored"], duplicate=summary["duplicate"], failed=summary["failed"],
        )
        return library_page(request, notice=notice)

    def _library_failure(request: Request, exc: LibraryImportError) -> HTMLResponse:
        key = f"library.error.{exc.code}"
        message = i18n.translate(key, _language(request))
        if message == key:
            message = i18n.translate("ui.error", _language(request))
        response = library_page(request, error=message)
        response.status_code = 400
        return response

    @app.post("/library/folder", response_class=HTMLResponse)
    def library_folder(request: Request, source: str = Form(...)) -> HTMLResponse:
        try:
            summary = LibraryImporter(_svc().store).import_tree(Path(source))
        except LibraryImportError as exc:
            return _library_failure(request, exc)
        return _library_summary(request, summary)

    @app.post("/library/files", response_class=HTMLResponse)
    async def library_files(request: Request, files: list[UploadFile] = File(...)) -> HTMLResponse:
        saved: list[tuple[str, Path]] = []
        with tempfile.TemporaryDirectory(prefix="threaddesk-library-upload-") as folder:
            root = Path(folder)
            try:
                for upload in files:
                    relative = upload.filename or ""
                    target = root / f"upload-{len(saved)}"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    size = 0
                    with target.open("wb") as handle:
                        while True:
                            chunk = await upload.read(1024 * 1024)
                            if not chunk:
                                break
                            size += len(chunk)
                            if size > 256 * 1024 * 1024:
                                raise LibraryImportError("file_too_large")
                            handle.write(chunk)
                    saved.append((relative, target))
                summary = LibraryImporter(_svc().store).import_files(saved)
            except LibraryImportError as exc:
                return _library_failure(request, exc)
            finally:
                for upload in files:
                    await upload.close()
        return _library_summary(request, summary)

    @app.post("/library/package", response_class=HTMLResponse)
    async def library_package(request: Request, package: UploadFile = File(...)) -> HTMLResponse:
        with tempfile.TemporaryDirectory(prefix="threaddesk-library-zip-") as folder:
            target = Path(folder) / "package.zip"
            try:
                size = 0
                with target.open("wb") as handle:
                    while True:
                        chunk = await package.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > 256 * 1024 * 1024:
                            raise LibraryImportError("file_too_large")
                        handle.write(chunk)
                summary = LibraryImporter(_svc().store).import_zip_package(target)
            except LibraryImportError as exc:
                return _library_failure(request, exc)
            finally:
                await package.close()
        return _library_summary(request, summary)

    @app.post("/library/command", response_class=HTMLResponse)
    @app.post("/api/desktop/library/command", response_class=JSONResponse)
    def library_command(request: Request, command: str = Form(...)) -> Response:
        importer = LibraryImporter(_svc().store)
        from threaddesk.services.library_index import LibraryIndex
        index = LibraryIndex(importer.root)
        if index.status()["status"] in {"missing", "failed"}:
            importer.rebuild_index()

        def search(text: str):
            return LibraryIndex(importer.root).search(text)

        result = execute_library_command(command, search=search, reassign=importer.reassign)
        if request.url.path == "/api/desktop/library/command":
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        record_id = str(result.get("record_id") or "")
        if (
            result.get("ok")
            and result.get("action") == "open"
            and len(record_id) == 12
            and all(character in "0123456789abcdef" for character in record_id)
        ):
            return RedirectResponse(f"/library/files/{record_id}", status_code=303)
        if not result.get("ok"):
            code = str(result.get("error") or "unknown_command")
            key = f"library.command_error.{code}"
            message = i18n.translate(key, _language(request))
            result = {**result, "error": message if message != key else i18n.translate("ui.error", _language(request))}
        return library_page(request, command_result=result)

    @app.get("/library/bridge")
    def library_bridge() -> JSONResponse:
        return JSONResponse(library_bridge_contract())

    @app.post("/library/resume", response_class=HTMLResponse)
    def library_resume(request: Request) -> HTMLResponse:
        try:
            summary = LibraryImporter(_svc().store).resume()
        except LibraryImportError as exc:
            return _library_failure(request, exc)
        return _library_summary(request, summary)

    @app.get("/library/files/{record_id}")
    def library_open(record_id: str) -> FileResponse:
        try:
            path, record = LibraryImporter(_svc().store).open_record(record_id)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail="not_found") from exc
        except LibraryImportError as exc:
            raise HTTPException(status_code=409, detail=exc.code) from exc
        filename = str(record.get("filename") or "file").replace('"', "").replace("\r", "").replace("\n", "")
        return FileResponse(
            path,
            media_type=str(record.get("media_type") or "application/octet-stream"),
            filename=filename,
            content_disposition_type="attachment",
        )

    @app.post("/data/original")
    def data_original() -> Response:
        (base_root() / "active-profile.json").unlink(missing_ok=True)
        bootstrap_profile()
        return RedirectResponse("/", status_code=303)

    @app.post("/lang/{code}", response_class=RedirectResponse)
    def switch_language(code: str, request: Request) -> RedirectResponse:
        """Merkt die Sprache und kehrt dorthin zurueck, wo der Nutzer war."""
        target = safe_return_path(request, exclude_query={"lang"})
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            LANGUAGE_COOKIE, i18n.normalise(code),
            max_age=60 * 60 * 24 * 365, samesite="lax",
        )
        return response

    @app.post("/mode/{value}", response_class=RedirectResponse)
    def switch_register(value: str, request: Request) -> RedirectResponse:
        """Merkt die Sprachebene — Klartext oder Fachsprache."""
        target = safe_return_path(request, exclude_query={"mode"})
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            REGISTER_COOKIE, i18n.normalise_register(value),
            max_age=60 * 60 * 24 * 365, samesite="lax",
        )
        return response

    @app.get("/api/graph", response_class=JSONResponse)
    def graph(kind: Optional[str] = None, status: Optional[str] = None) -> dict:
        return _svc().graph(kind=kind, status=status)

    @app.get("/api/threads/{thread_id}", response_class=JSONResponse)
    def api_thread(thread_id: str) -> dict:
        svc = _svc()
        thread = svc.get(thread_id)
        return {"thread": thread.to_dict(), "stand": svc.working_stand(thread.id)}

    @app.get("/api/threads/{thread_id}/whiteboard", response_class=JSONResponse)
    def api_whiteboard(thread_id: str) -> dict:
        svc = _svc()
        thread = svc.get(thread_id)
        return {
            "thread_id": thread.id,
            "entries": [entry.to_dict() for entry in svc.whiteboard(thread.id)],
        }

    @app.post("/api/threads/{thread_id}/whiteboard", response_class=JSONResponse)
    async def api_append_whiteboard(thread_id: str, request: Request) -> dict:
        try:
            body = await request.json()
        except Exception as exc:
            raise InvalidState("whiteboard_body") from exc
        if not isinstance(body, dict) or set(body) - _BOARD_FIELDS:
            raise InvalidState("whiteboard_fields")
        if not {"actor", "actor_type", "entry_type", "content"} <= set(body):
            raise InvalidState("whiteboard_fields")
        return _svc().append_whiteboard(thread_id, **body)

    @app.get("/api/threads/{thread_id}/stand", response_class=JSONResponse)
    def api_stand(thread_id: str) -> dict:
        return _svc().working_stand(thread_id)

    @app.get("/map", response_class=HTMLResponse)
    def map_view(request: Request) -> HTMLResponse:
        lang = _language(request)
        register = _register(request)
        service = _svc()
        try:
            return templates.TemplateResponse(request, "map.html", {
                "request": request, "lang": lang, "register": register,
                "workspace_id": workspace_identity(service.store),
                "browser_strings": _browser_strings(lang, register),
                "map_strings": json.dumps(i18n.catalog_for(lang, register), ensure_ascii=False),
                "actor_marks_json": json.dumps(ActorRegistry(service.store).marks(), ensure_ascii=False),
            })
        finally:
            if hasattr(service.store, "connection"):
                service.store.connection.close()

    def identity_colors(store):
        # The 3D view and knowledge list only need the explicit palette and CLI.
        return json.dumps({key: {"color_token": mark["color_token"],
                                 "agent_type": mark.get("agent_type")}
                           for key, mark in ActorRegistry(store).marks().items()})

    @app.get("/map3d", response_class=HTMLResponse)
    def map3d_view(request: Request) -> HTMLResponse:
        from threaddesk.services.commands.model import workspace_identity
        lang = _language(request)
        register = _register(request)
        service = _svc()
        try:
            return templates.TemplateResponse(request, "map3d.html", {
                "request": request, "lang": lang, "register": register,
                "workspace_id": workspace_identity(service.store),
                "map_strings": json.dumps(i18n.catalog_for(lang, register), ensure_ascii=False),
                "actor_marks_json": identity_colors(service.store),
                "browser_strings": _browser_strings(lang, register),
            })
        finally:
            if hasattr(service.store, "connection"):
                service.store.connection.close()

    @app.get("/migration", response_class=HTMLResponse)
    def migration(request: Request) -> HTMLResponse:
        lang = _language(request)
        register = _register(request)
        return templates.TemplateResponse(request, "migration.html", {
            "request": request, "lang": lang, "register": register,
            "browser_strings": _browser_strings(lang, register),
        })

    @app.post("/api/migration/dry-run", response_class=JSONResponse)
    async def migration_dry_run(bundle: UploadFile = File(...)) -> dict:
        """Validate and plan only; import requires the separate confirm route."""
        if not bundle.filename or not bundle.filename.lower().endswith(".tdbundle"):
            raise HTTPException(status_code=400, detail="bundle_file")
        with tempfile.TemporaryDirectory(prefix="threaddesk-preview-") as temporary:
            path = Path(temporary) / "bundle.tdbundle"
            size = 0
            with path.open("wb") as output:
                while chunk := await bundle.read(1024 * 1024):
                    size += len(chunk)
                    if size > 128 * 1024 * 1024:
                        raise HTTPException(status_code=413, detail="bundle_upload_size")
                    output.write(chunk)
            try:
                store = _svc().store
                if isinstance(store, SQLiteStore):
                    return MigrationReviewService(store).stage(path)
                result = MigrationPreviewService(store).inspect(path)
                return {**result, "can_confirm_import": False,
                    "blockers": sorted(set(result["blockers"]) | {"sqlite_storage_not_active"})}
            except BundleValidationError as exc:
                raise HTTPException(status_code=400, detail=exc.code) from exc
            finally:
                await bundle.close()

    @app.post("/api/migration/confirm", response_class=JSONResponse)
    async def migration_confirm(
        bundle_sha256: str = Form(...),
        resolutions_json: str = Form("{}"),
    ) -> dict:
        """Commit only a previously reviewed immutable bundle."""
        store = _svc().store
        if not isinstance(store, SQLiteStore):
            raise HTTPException(status_code=409, detail="sqlite_storage_not_active")
        try:
            resolutions = json.loads(resolutions_json)
            if not isinstance(resolutions, dict):
                raise ValueError("resolution_format")
            return MigrationReviewService(store).commit(
                bundle_sha256,
                resolutions=resolutions,
            )
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="resolution_format") from exc
        except (BundleValidationError, ImportBlocked, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc).split(":", 1)[0]) from exc
        except ImportOutcomeUncertain as exc:
            return JSONResponse(status_code=202, content={"status": "uncertain", "batch_id": exc.batch_id})
        except AtomicImportError as exc:
            raise HTTPException(status_code=400, detail=str(exc).split(":", 1)[0]) from exc

    @app.post("/api/migration/recover", response_class=JSONResponse)
    async def migration_recover(batch_id: str = Form(...)) -> dict:
        """Prepare a verified recovery copy without overwriting the live workspace."""
        store = _svc().store
        if not isinstance(store, SQLiteStore):
            raise HTTPException(status_code=409, detail="sqlite_storage_not_active")
        try:
            path = MigrationReviewService(store).recover(batch_id)
            return {"status": "recovered_copy", "batch_id": batch_id, "path": str(path)}
        except AtomicImportError as exc:
            raise HTTPException(status_code=400, detail=str(exc).split(":", 1)[0]) from exc

    @app.get("/knowledge", response_class=HTMLResponse)
    def knowledge(
        request: Request, kind: Optional[str] = None, status: Optional[str] = None
    ) -> HTMLResponse:
        svc = _svc()
        graph_data = svc.graph(kind=kind, status=status)
        node_ids = {node["id"] for node in graph_data["nodes"]}
        nodes = [node for node in svc.list_nodes() if node.id in node_ids]
        relation_ids = {relation["id"] for relation in graph_data["relations"]}
        relations = [
            relation
            for relation in svc.list_relations()
            if relation.id in relation_ids
        ]
        lang = _language(request)
        register = _register(request)
        return templates.TemplateResponse(
            request,
            "knowledge.html",
            {
                "request": request,
                "lang": lang,
                "register": register,
                "browser_strings": _browser_strings(lang, register),
                "nodes": nodes,
                "actor_marks_json": identity_colors(svc.store),
                "relations": relations,
                "transitions_by_node": {
                    node.id: svc.allowed_node_transitions(node.id) for node in nodes
                },
                "node_kinds": tuple(kind for kind in NODE_KINDS if kind != "whiteboard"),
                "node_statuses": NODE_STATUSES,
                "relation_kinds": RELATION_KINDS,
                "active_kind": graph_data["filters"]["kind"],
                "active_status": graph_data["filters"]["status"],
            },
        )

    from threaddesk.ui.knowledge_mutations import install_knowledge_mutations
    install_knowledge_mutations(app, _svc)

    @app.get("/partials/github/{thread_id}", response_class=HTMLResponse)
    def github_status(request: Request, thread_id: str) -> HTMLResponse:
        store = _svc().store
        try:
            thread = store.get_thread(thread_id)
        finally:
            if isinstance(store, SQLiteStore):
                store.connection.close()
        info = family_github.status(thread)
        return templates.TemplateResponse(request, "partials/github.html",
            {"info": info, "lang": _language(request)}, headers={"Cache-Control": "no-store"})

    @app.get("/partials/threads", response_class=HTMLResponse)
    def partial_threads(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "partials/thread_list.html", _ctx(request)
        )

    @app.get("/partials/main", response_class=HTMLResponse)
    def partial_main(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "partials/thread_detail.html", _ctx(request)
        )

    @app.get("/partials/gate", response_class=HTMLResponse)
    def partial_gate(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "partials/gate.html", _ctx(request))

    @app.post("/threads/{thread_id}/whiteboard", response_class=HTMLResponse)
    def append_whiteboard_form(
        thread_id: str,
        request: Request,
        actor: str = Form(...),
        actor_type: str = Form("human"),
        entry_type: str = Form("note"),
        content: str = Form(...),
        next_step: str = Form(""),
        in_room: str = Form(""),
    ) -> HTMLResponse:
        metadata = {"next_step": next_step.strip()} if next_step.strip() else {}
        fields: dict = {
            "actor": actor,
            "actor_type": actor_type,
            "entry_type": entry_type,
            "content": content,
            "metadata": metadata,
        }
        if in_room == "1":
            room_view = RoomBook(_svc().store).view()
            current_room = room_view.get("current")
            if not current_room or room_view.get("role") not in {"owner", "member"}:
                page = _room_error(request)
                page.status_code = 403
                return page
            fields["room_id"] = current_room["id"]
        _svc().append_whiteboard(thread_id, **fields)
        return workspace(
            request,
            {"notice": i18n.translate("ui.whiteboard_saved", _language(request))},
        )

    def _room_page(request: Request, key: str, **values: object) -> HTMLResponse:
        return workspace(request, {"notice": i18n.translate(key, _language(request), **values)})

    def _room_error(request: Request) -> HTMLResponse:
        page = workspace(request, {"error": i18n.translate("room.failed", _language(request))})
        page.status_code = 400
        return page

    @app.post("/rooms", response_class=HTMLResponse)
    def create_room(request: Request, name: str = Form(...)) -> HTMLResponse:
        try:
            RoomBook(_svc().store).create_room(name)
        except ThreadDeskError:
            return _room_error(request)
        return _room_page(request, "room.created")

    @app.post("/rooms/select", response_class=HTMLResponse)
    def select_room(request: Request, room_id: str = Form(...)) -> HTMLResponse:
        try:
            RoomBook(_svc().store).select_room(room_id)
        except ThreadDeskError:
            return _room_error(request)
        return _room_page(request, "room.choose")

    @app.post("/rooms/invite", response_class=HTMLResponse)
    def invite_room(request: Request, role: str = Form("member")) -> HTMLResponse:
        try:
            code = RoomBook(_svc().store).invite(role)
        except ThreadDeskError:
            return _room_error(request)
        return _room_page(request, "room.invited", code=code)

    @app.post("/rooms/join", response_class=HTMLResponse)
    def join_room(
        request: Request,
        code: str = Form(...),
        base_url: str = Form(...),
    ) -> HTMLResponse:
        try:
            RoomBook(_svc().store).join(code, base_url, str(request.base_url))
        except ThreadDeskError as exc:
            if str(exc) == "room_offline":
                return _room_page(request, "room.state.peer_down")
            return _room_error(request)
        return _room_page(request, "room.paired")

    @app.post("/rooms/sync", response_class=HTMLResponse)
    def sync_room(request: Request) -> HTMLResponse:
        try:
            result = RoomBook(_svc().store).sync()
        except ThreadDeskError:
            return _room_error(request)
        return _room_page(request, f"room.state.{result['state']}")

    @app.post("/api/rooms/pair")
    async def pair_room(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            body = None
        if not isinstance(body, dict):
            return JSONResponse({"ok": False}, status_code=403)
        try:
            result = RoomBook(_svc().store).accept(
                str(body.get("code") or ""),
                str(body.get("instance_id") or ""),
                str(body.get("base_url") or ""),
            )
        except ThreadDeskError:
            return JSONResponse({"ok": False}, status_code=403)
        return JSONResponse(result)

    @app.post("/api/rooms/pull")
    async def pull_room(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            body = None
        room_id = body.get("room_id") if isinstance(body, dict) else ""
        try:
            result = RoomBook(_svc().store).serve_pull(
                request.headers.get("x-threaddesk-instance", ""),
                request.headers.get("x-threaddesk-token", ""),
                str(room_id or ""),
            )
        except ThreadDeskError:
            return JSONResponse({"ok": False}, status_code=403)
        return JSONResponse(result)

    @app.post("/api/rooms/push")
    async def push_room(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            body = None
        try:
            result = RoomBook(_svc().store).serve_push(
                request.headers.get("x-threaddesk-instance", ""),
                request.headers.get("x-threaddesk-token", ""),
                body,
            )
        except ThreadDeskError:
            return JSONResponse({"ok": False}, status_code=403)
        return JSONResponse(result)

    @app.post("/threads/{thread_id}/prompt", response_class=HTMLResponse)
    def preview_prompt(
        thread_id: str,
        request: Request,
        target: str = Form("gnom"),
        variant: str = Form("detailed"),
        save: str = Form(""),
    ) -> HTMLResponse:
        text = _svc().prompt(target, variant, thread_id, save=bool(save))
        notice = i18n.translate(
            "ui.prompt_saved" if save else "ui.prompt_preview", _language(request)
        )
        return workspace(request, {"notice": notice, "prompt_preview": text})


    @app.post("/threads/{thread_id}/handoff", response_class=HTMLResponse)
    def write_handoff(thread_id: str, request: Request) -> HTMLResponse:
        payload = _svc().handoff(thread_id)
        return workspace(
            request,
            {"notice": i18n.translate("ui.handoff_written", _language(request)), "packet": payload},
        )

    @app.post("/threads/{thread_id}/gnom", response_class=HTMLResponse)
    def write_gnom(thread_id: str, request: Request) -> HTMLResponse:
        packet = _svc().gnom("brainstorm", "detailed", thread_id)
        return workspace(
            request,
            {"notice": i18n.translate("ui.gnom_written", _language(request)), "packet": packet},
        )

    @app.post("/threads/{thread_id}/grok", response_class=HTMLResponse)
    def write_grok(thread_id: str, request: Request) -> HTMLResponse:
        packet = _svc().grok("brainstorm", "detailed", thread_id)
        return workspace(
            request,
            {"notice": i18n.translate("ui.grok_written", _language(request)), "packet": packet},
        )


    @app.post("/gate/freeze", response_class=HTMLResponse)
    def freeze_gate(request: Request, frozen: str = Form(...)) -> HTMLResponse:
        status = _svc().gate_freeze(frozen == "1")
        label = i18n.translate(
            "ui.gate_closed" if status["frozen"] else "ui.gate_opened",
            _language(request),
        )
        return workspace(request, {"notice": label})

    @app.get("/search", response_class=HTMLResponse)
    @app.get("/api/desktop/search", response_class=JSONResponse)
    def search_view(request: Request) -> Response:
        native = request.url.path == "/api/desktop/search"
        sort = _sort_name(request.query_params.get("sort") or "priority")
        query = _clip_query(request.query_params.get("q") or "")
        thread = _thread_filter(request.query_params.get("thread") or "")
        entry_cursor = request.query_params.get("next_cursor") or ""
        thread_cursor = request.query_params.get("thread_cursor") or ""
        if len(entry_cursor) > 2000:
            entry_cursor = ""
        if len(thread_cursor) > 64:
            thread_cursor = ""
        hits: list = []
        threads: list = []
        mode = ""
        more = ""
        root, backend = _search_root()
        complete = False
        choices = None
        raw = " ".join((request.query_params.get("q") or "").split())
        reference = re.fullmatch(r"(.+?)\s+#([1-9][0-9]{0,11})", query)
        if reference and query == raw and root is not None:
            choices = _numbered_entries(reference[1], int(reference[2]), thread)
            if native and any(request.query_params.get(k) for k in ("project_id","agent","priority","status","since","until")):
                from threaddesk.ui.search_desktop import desktop_choices
                return JSONResponse(desktop_choices(_svc().store, query, request.query_params, choices),
                                    headers={"Cache-Control": "no-store"})
            if len(choices) == 1 and not native:
                result = choices[0]
                parameters = urlencode({"thread": result["thread_id"], "entry": result["entry_id"]})
                return RedirectResponse(f"/?{parameters}#wb-{result['entry_id']}", status_code=303)
        elif native and query and root is not None:
            from threaddesk.ui.search_desktop import desktop_search
            return JSONResponse(desktop_search(_svc().store, query, request.query_params),
                                headers={"Cache-Control": "no-store"})
        elif query and root is not None:
            store = None
            if (backend or os.environ.get("THREADDESK_STORAGE")) == "sqlite":
                store = _svc().store
                root = Path(store.workspace_path)
            hits, mode, entry_next, entry_complete = _entry_hits(
                root, query, "rank" if sort == "relevance" else sort,
                thread, entry_cursor or None,
            )
            classify_hits(hits)
            if sort == "priority":
                hits.sort(key=lambda hit: hit["priority"])
            threads, thread_next, thread_complete = _thread_hits(
                root, query, thread, thread_cursor or None, store,
            )
            more = _more_link(query, sort, thread or "", entry_next, thread_next)
            complete = entry_complete and thread_complete and not more and raw == query
        if native:
            return JSONResponse({"entries": choices or hits, "threads": threads, "more": more,
                                 "rebuilding": mode == "rebuilding", "complete": complete},
                                headers={"Cache-Control": "no-store"})
        lang = _language(request)
        register = _register(request)
        return templates.TemplateResponse(
            request,
            "search.html",
            {
                "request": request,
                "lang": lang,
                "register": register,
                "browser_strings": _browser_strings(lang, register),
                "query": query,
                "thread": thread or "",
                "sort": sort,
                "entries": hits,
                "threads": threads,
                "rebuilding": mode == "rebuilding",
                "choices": choices,
                "complete": complete,
                "more": more,
            },
        )

    from threaddesk.storage.maintenance import RequestGuard
    app.add_middleware(RequestGuard)
    return app


def run(host: str = "127.0.0.1", port: int = 8765, *, open_browser: bool = False) -> None:
    import threading
    import time

    import uvicorn

    server = uvicorn.Server(uvicorn.Config(
        create_app(), host=host, port=port, log_level="info", proxy_headers=False,
    ))
    if open_browser:
        def _open_when_ready():
            import webbrowser

            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and not server.should_exit:
                if server.started:
                    name = "127.0.0.1" if host == "0.0.0.0" else "::1" if host == "::" else host
                    authority = f"[{name}]" if ":" in name else name
                    bound_port = server.servers[0].sockets[0].getsockname()[1]
                    webbrowser.open(f"http://{authority}:{bound_port}/")
                    return
                time.sleep(0.05)

        threading.Thread(target=_open_when_ready, name="browser-open", daemon=True).start()
    server.run()
