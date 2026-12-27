"""Native search shares the local MCP query and keeps every filter on continuation."""
from urllib.parse import urlencode

from threaddesk.core.errors import ManagementError
from threaddesk.core.search import SearchError
from threaddesk.services.universal_search import SEARCH_PROPERTIES, search_all


def desktop_search(store, query, params):
    args = {k: params[k] for k in SEARCH_PROPERTIES if params.get(k) and k != "query"}
    if params.get("thread"):
        args["thread_id"] = params["thread"]
    if params.get("next_cursor"):
        args["cursor"] = params["next_cursor"]
    try:
        if "limit" in args:
            args["limit"] = int(args["limit"])
        if "include_archived" in args:
            if args["include_archived"] not in ("0", "1", "true", "false"):
                raise ValueError
            args["include_archived"] = args["include_archived"] in ("1", "true")
        found = search_all(store.workspace_path, query=query, store=store, **args)
    except (ManagementError, SearchError, ValueError) as exc:
        return dict(groups=[], hits=[], entries=[], threads=[], more="", complete=False,
                    rebuilding=False, reasons=[getattr(exc, "code", "validation_error")],
                    next_cursor=None, coverage={"may_be_incomplete": True})
    more = ""
    if found["next_cursor"]:
        continuation = {k: v for k, v in params.items() if k in SEARCH_PROPERTIES or k == "thread"}
        continuation.update(q=query, cursor=found["next_cursor"])
        more = "/search?" + urlencode(continuation)
    return dict(found, more=more, rebuilding=found["sources"]["entries"]["mode"] == "rebuilding",
                threads=[row for row in found["hits"] if row["source"] == "threads"],
                entries=[row for row in found["hits"] if row["source"] == "entries"])


def desktop_choices(store, query, params, choices):
    """Apply the same context and filters to an exact visible 'title #ordinal'."""
    from threaddesk.services.search import LocalFileOwnerPolicy
    from threaddesk.services.universal_search import _context, _matches, _validate

    filters = {k: params[k] for k in ("project_id", "agent", "priority", "status", "since",
                                     "until", "thread_id") if params.get(k)}
    if params.get("thread"):
        filters["thread_id"] = params["thread"]
    rows, reasons = [], []
    adapter = store.search_adapter()
    try:
        _validate(query, 20, False, params.get("sort") or "priority", filters)
        owner = LocalFileOwnerPolicy(store.workspace_path)
        owner.authorize(store.workspace_path)
        initial = adapter.state()
        adapter.hidden = store.trashed_ids("thread")
        for choice in choices:
            key = choice["thread_id"]
            if key != filters.get("thread_id", key) or key in adapter.hidden:
                continue
            doc = adapter.read(key)
            if doc.status == "archived" or not _matches(doc, filters, choice.get("actor"), choice.get("created_at")):
                continue
            rows.append(dict(choice, source="entries", kind=choice.get("entry_type") or "note",
                             field="content", match_count=1, **_context(doc)))
        if initial != adapter.state():
            raise SearchError("generation_changed")
        owner.authorize(store.workspace_path)
    except (ManagementError, SearchError, ValueError) as exc:
        rows, reasons = [], [getattr(exc, "code", "validation_error")]
    finally:
        adapter.close()
    return dict(groups=rows, hits=rows, entries=rows, threads=[], more="", complete=not reasons,
                rebuilding=False, reasons=reasons, next_cursor=None,
                coverage={"may_be_incomplete": bool(reasons)})
