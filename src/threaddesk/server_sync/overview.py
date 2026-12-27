"""Owner-only desktop view of saved sync bindings, without disclosing credentials."""
import re
from urllib.parse import urlsplit

from threaddesk.server_sync.desktop import BindingBook, check_origin, _http_client
from threaddesk.build_info import SOURCE_COMMIT


def overview(core, *, probe=False):
    book = BindingBook(core)
    results, servers = [], {}
    for tid in sorted(book.configured_threads()):
        try:
            config = book.load(tid)
            if not config or core.store.object_in_trash("thread", tid):
                continue
            thread = core.get(tid)
            origin = check_origin(config["url"])
            status = book.view(tid).get("status", {})
            entry = {"id":tid, "title":thread.title, "host":urlsplit(origin).hostname,
                     "project_id":config.get("project_id"), "automatic":bool(config.get("automatic")),
                     "revision":thread.revision,
                     **{k:status.get(k) for k in ("state","metadata_state","error","last_sync_at",
                                                "metadata_confirmed_at","metadata_conflict_count","local_revision")}}
            results.append(entry)
            if (not probe or (origin, config.get("token")) in servers or not config.get("automatic")
                    or not origin.startswith("https://") or not config.get("token")):
                continue
            row = servers[(origin, config["token"])] = {"id":tid, "host": entry["host"], "authenticated": False}
            try:
                with _http_client(base_url=origin, follow_redirects=False, trust_env=False, timeout=5,
                                  headers={"Authorization":"Bearer "+config["token"]}) as client:
                    reply = client.get("/api/build")
                    if reply.status_code == 404:
                        reply = client.get("/api/session")
                    row["http_status"] = reply.status_code
                    if reply.status_code == 200:
                        build = reply.json()
                        if not isinstance(build, dict):
                            continue
                        row["authenticated"] = bool(build.get("user") or ("commit" in build and "version" in build))
                        if row["authenticated"] and re.fullmatch("[0-9a-f]{40}",str(build.get("commit"))):
                            row.update(authenticated=True, commit=build["commit"],
                                       version=build.get("version") if re.fullmatch(r"[a-zA-Z0-9.+-]{1,48}", str(build.get("version",""))) else "", matches=SOURCE_COMMIT == build["commit"] if SOURCE_COMMIT else None)
            except Exception:
                row["error"] = "server_probe_failed"
        except Exception:
            results.append({"id":tid,"state":"blocked","error":"sync_binding_unreadable"})
    return {"desktop": SOURCE_COMMIT, "bindings": results, "servers":list(servers.values())}
