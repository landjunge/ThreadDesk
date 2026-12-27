"""Read-only project projection. Derived points never enter the knowledge store."""
from hashlib import sha256

from threaddesk.services.thread_insights import _board, _references, _text, local_context


def project_map(core, *, focus="", query="", kind="", status="", project_id="",
                center="", hops=0, offset=0):
    store = core.store
    with store.transaction():
        threads = {t.id: t for t in store.list_threads()}
        nodes = core.list_nodes()
        relations = core.list_relations()
        board = _board(store, threads[focus])[0] if focus in threads else []
    rows, edges, known = {}, set(), set()
    projects = {n.id for n in nodes if n.kind == "project"}
    owners = {}
    partial = False

    def add(identity, title, typ, state, details, tid="", pid=""):
        rows[identity] = dict(id=identity, title=_text(title, 240), kind=typ, status=state,
                              details=_text(details, 700), metadata={"thread_id": tid, "project_id": pid})
        if tid and identity != "thread:"+tid:
            edges.add((identity, "thread:"+tid, "source_thread"))
        if pid and pid != identity:
            edges.add((identity, pid, "part_of"))

    for tid, thread in threads.items():
        org = thread.context.extra.get("organization") or {}
        pid = org.get("project_id") if isinstance(org, dict) else None
        owners[tid] = pid if isinstance(pid, str) and pid in projects else ""
        add("thread:"+tid, thread.title, "thread", thread.status,
            f"Thread {tid} · Revision {thread.revision}", tid, owners[tid])
        for other, link in _references(thread).items():
            if other in threads:
                edges.add(("thread:"+tid, "thread:"+other, link))

    for a,b,k in edges:
        if k == "parent" and b in rows and not rows[b]["metadata"]["project_id"]:
            rows[b]["kind"] = "area"
            rows[b]["details"] += " · Bereich aus der Thread-Hierarchie"

    for node in nodes:
        if node.kind not in {"project","task","decision","question","workflow","result","source"}:
            continue
        tid = node.metadata.get("thread_id") or ""
        if not isinstance(tid, str) or (tid and tid not in threads):
            continue
        pid = node.metadata.get("project_id")
        if not isinstance(pid, str) or pid not in projects:
            pid = owners.get(tid, "")
        if node.kind == "project":
            pid = node.id
        source = _text(node.source) or node.id
        revision = _text(node.metadata.get("source_revision"))
        add(node.id, node.title, node.kind, node.status,
            "Quelle " + source + (" · r"+revision if revision else "") + "\n" + _text(node.details), tid, pid)
        known.add((tid, node.kind, node.title.casefold().strip()))

    for r in relations:
        edges.add((r.source_id, r.target_id, r.kind))
    for tid, thread in threads.items():
        if focus and focus != tid:
            continue
        context = local_context(thread, [], board if tid == focus else [])
        partial |= context["truncated"]
        for item in context["relevance"] + context["extracted"]:
            typ = {"next_step":"task"}.get(item["kind"], item["kind"])
            title = item["text"]
            if typ not in ("task","decision") or not title or title == "[geschützt]":
                continue
            if (tid, typ, title.casefold().strip()) in known:
                continue
            ref = item["source_ref"]
            key = sha256((tid+"|"+ref+"|"+typ+"|"+title).encode()).hexdigest()
            add("hint:"+key, title, typ, "unverified",
                f"Unbestätigter Hinweis · {ref} · r{item['source_revision']}", tid, owners[tid])

    valid = {(a,b,k) for a,b,k in edges if a in rows and b in rows and a != b}
    ids = set(rows)
    if focus:
        ids = {i for i in ids if rows[i]["metadata"]["thread_id"] == focus}
        ids |= {i for a,b,k in valid if a in ids or b in ids for i in (a,b)}
    if project_id:
        ids = {i for i in ids if rows[i]["metadata"]["project_id"] == project_id}
    if center:
        around = {center}
        for _ in range(min(2, hops)):
            around |= {i for a,b,k in valid if a in around or b in around for i in (a,b)}
        ids &= around
    hits = [n for i,n in rows.items() if i in ids and (not kind or n["kind"] == kind)
            and (not status or n["status"] == status)
            and query.casefold() in " ".join((i,n["title"],n["details"])).casefold()]
    hits.sort(key=lambda n:(n["status"]=="unverified", n["kind"]!="project", n["id"]))
    selected = hits[offset:offset+1000]
    visible = {n["id"] for n in selected}
    links = [dict(source_id=a,target_id=b,kind=k) for a,b,k in sorted(valid)
             if a in visible and b in visible]
    return dict(nodes=selected, relations=links[:4000], total=len(hits),
                relations_truncated=len(links)>4000 or len(hits)>len(selected),
                hints_truncated=partial, next_offset=offset+1000 if offset+1000<len(hits) else None)
