from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from threaddesk.api.service import ThreadService
from threaddesk.core import i18n
from threaddesk.core.errors import ThreadDeskError
from threaddesk.core.models import Thread
from threaddesk.ui.thread_cli_mutations import change as thread_change, add_options as thread_change_options
from threaddesk.services.knowledge_export import KnowledgeExportService
from threaddesk.services.knowledge_visual_export import encode_pdf, encode_svg
from threaddesk.services.knowledge_package import KnowledgePackageService
from threaddesk.services.modules import ModuleRegistry, ModuleRuntime
from threaddesk.services.workshop_module import WorkshopEvent, WorkshopService

Translator = Callable[..., str]


def _svc() -> ThreadService:
    return ThreadService()


def _translator(language: str,
                register: str = i18n.DEFAULT_REGISTER) -> Translator:
    """Bindet Sprache und Sprachebene einmal, damit kein Aufruf sie vergisst."""

    def translate(key: str, **values: object) -> str:
        return i18n.translate(key, language, register, **values)

    return translate


def _lang(args: argparse.Namespace) -> Translator:
    return _translator(getattr(args, "lang", i18n.DEFAULT_LANGUAGE),
                       getattr(args, "mode", i18n.DEFAULT_REGISTER))


def _flag_value(argv: list[str], flag: str) -> str | None:
    """Liest `--flag wert` oder `--flag=wert` aus argv."""
    for index, item in enumerate(argv):
        if item == flag and index + 1 < len(argv):
            return argv[index + 1]
        if item.startswith(flag + "="):
            return item.split("=", 1)[1]
    return None


def resolve_language(argv: list[str]) -> str:
    """Sprache schon vor dem Parsen bestimmen.

    argparse baut die Hilfetexte beim Anlegen des Parsers, nicht erst beim
    Parsen. Deshalb muss --lang vorher aus argv gelesen werden, sonst waere
    `td --lang en --help` wieder deutsch.
    """
    chosen = _flag_value(argv, "--lang")
    return i18n.normalise(chosen) if chosen else i18n.from_environment()


def resolve_register(argv: list[str]) -> str:
    """Sprachebene schon vor dem Parsen bestimmen — aus demselben Grund."""
    chosen = _flag_value(argv, "--mode")
    return (i18n.normalise_register(chosen) if chosen
            else i18n.register_from_environment())


def _fmt(thread: Thread, current_id: str | None, index: int | None = None) -> str:
    mark = "*" if thread.id == current_id else " "
    snap = thread.current_snapshot_id or "-"
    num = f"{index:>2}." if index is not None else "   "
    return f"{mark}{num} {thread.id}  [{thread.status:8}]  {thread.title}  snap={snap}"


def _print_context(thread: Thread, t: Translator) -> None:
    print(t("cli.field.description", value=thread.description or "-"))
    print(
        t(
            "cli.field.status",
            status=thread.status,
            snapshot=thread.current_snapshot_id or "-",
        )
    )
    if thread.context.files:
        print(t("cli.section.files"))
        for path in thread.context.files:
            print(f"  {path}")
    print(t("cli.section.notes"))
    print(thread.context.notes or t("cli.notes.empty"))


def cmd_new(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "create", {"title": args.title, "description": args.description or ""})["thread"])
    print(t("cli.thread.created", id=thread.id, title=thread.title))
    return 0


def _numbers(svc: ThreadService) -> dict[str, int]:
    """Welche Nummer welchem Thread gehoert.

    Eine Nummer muss ueberall dasselbe bedeuten. `td switch 2` loest immer
    gegen die nicht archivierten Threads auf, also darf auch `td list --all`
    nur diese nummerieren. Sonst zeigt die Liste eine Nummer, die woanders
    hinfuehrt — und zwar stillschweigend.

    Archivierte Threads bekommen keine Nummer. Sie bleiben ueber ihre Kennung
    oder ihren Titel erreichbar.
    """
    return {thread.id: number
            for number, thread in enumerate(svc.list(include_archived=False), 1)}


def cmd_list(args: argparse.Namespace) -> int:
    t = _lang(args)
    svc = _svc()
    current = svc.store.get_current_id()
    rows = svc.list(include_archived=args.all)
    if not rows:
        print(t("cli.thread.none"))
        return 0
    numbers = _numbers(svc)
    for thread in rows:
        print(_fmt(thread, current, numbers.get(thread.id)))
    return 0


def cmd_switch(args: argparse.Namespace) -> int:
    t = _lang(args)
    if not args.id:
        return cmd_list(argparse.Namespace(all=False, lang=args.lang))
    thread = Thread.from_dict(thread_change(_svc(), args, "switch", key=args.id)["thread"])
    print(t("cli.thread.active", id=thread.id, title=thread.title))
    _print_context(thread, t)
    return 0


def cmd_current(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = _svc().current()
    if thread is None:
        print(t("cli.thread.no_active"))
        return 1
    print(_fmt(thread, thread.id, None))
    _print_context(thread, t)
    return 0


def cmd_note(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "set_note", {"text": args.text, "append": args.append}, key=args.id)["thread"])
    print(t("cli.note.saved", id=thread.id))
    return 0


def cmd_describe(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "update", {"description": args.text}, key=args.id)["thread"])
    print(t("cli.description.saved", id=thread.id))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "update", {"status": args.status}, key=args.id)["thread"])
    print(t("cli.status.saved", status=thread.status, id=thread.id))
    return 0


def cmd_files(args: argparse.Namespace) -> int:
    t = _lang(args)
    svc = _svc()
    if args.files_cmd == "ls":
        thread = svc.get(args.id) if args.id else svc.current()
        if thread is None:
            print(t("cli.thread.no_active"), file=sys.stderr)
            return 1
        if not thread.context.files:
            print(t("cli.files.none"))
            return 0
        for path in thread.context.files:
            print(path)
        return 0
    if args.files_cmd == "add":
        thread = Thread.from_dict(thread_change(svc, args, "add_file", {"path": args.path}, key=args.id)["thread"])
        print(t("cli.files.added", path=args.path, id=thread.id))
        return 0
    thread = Thread.from_dict(thread_change(svc, args, "remove_file", {"path": args.path}, key=args.id)["thread"])
    print(t("cli.files.removed", path=args.path, id=thread.id))
    return 0


def cmd_rename(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "update", {"title": args.title}, key=args.id)["thread"])
    print(t("cli.thread.renamed", id=thread.id, title=thread.title))
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "archive", key=args.id)["thread"])
    print(t("cli.thread.archived", id=thread.id))
    return 0


def cmd_unarchive(args: argparse.Namespace) -> int:
    t = _lang(args)
    thread = Thread.from_dict(thread_change(_svc(), args, "unarchive", key=args.id)["thread"])
    print(t("cli.thread.unarchived", id=thread.id))
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    t = _lang(args)
    if not args.yes:
        print(t("cli.thread.delete_guard"), file=sys.stderr)
        return 2
    thread_change(_svc(), args, "delete", key=args.id)
    print(t("cli.thread.deleted", id=args.id))
    return 0


def cmd_snap_save(args: argparse.Namespace) -> int:
    t = _lang(args)
    result = thread_change(_svc(), args, "snapshot", {"label": args.label or ""}, key=args.id)
    from threaddesk.core.models import Snapshot
    snap = Snapshot.from_dict(result["snapshot"])
    print(t("cli.snap.saved", id=snap.id, label=snap.label or t("cli.snap.no_label")))
    return 0


def cmd_snap_list(args: argparse.Namespace) -> int:
    t = _lang(args)
    snaps = _svc().snapshots(args.id)
    if not snaps:
        print(t("cli.snap.none"))
        return 0
    for snap in snaps:
        print(f"  {snap.id}  {snap.created_at}  {snap.label or '-'}")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    payload = _svc().handoff(args.id, args.target)
    print(payload["path"])
    return 0


def cmd_inbox(args: argparse.Namespace) -> int:
    service = _svc()
    if args.inbox_cmd == "import":
        payload = json.loads(Path(args.path).read_text(encoding="utf-8"))
        print(json.dumps(service.receive_return(payload), ensure_ascii=False, indent=2))
    elif args.inbox_cmd == "decide":
        print(json.dumps(service.decide_return(args.return_id, args.choice, args.note), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(service.returns(), ensure_ascii=False, indent=2))
    return 0


def cmd_gnom_job(args: argparse.Namespace) -> int:
    service = _svc()
    if args.gnom_job_cmd == "bind":
        packet = json.loads(Path(args.packet).read_text(encoding="utf-8")) if args.packet else None
        value = service.bind_gnom_job(args.job_id, packet)
    elif args.gnom_job_cmd == "callback":
        value = service.receive_gnom_callback(json.loads(Path(args.path).read_text(encoding="utf-8")))
    else:
        value = service.gnom_jobs()
    print(json.dumps(value, ensure_ascii=False, indent=2))
    return 0


def _module_services():
    store = _svc().store
    registry = ModuleRegistry(store)
    return registry, WorkshopService(registry, ModuleRuntime(store, registry))


def cmd_module(args: argparse.Namespace) -> int:
    registry, workshop = _module_services()
    if args.module_cmd == "install":
        if args.module_id != "workshop":
            raise ThreadDeskError(_lang(args)("cli.module.unknown", id=args.module_id))
        workshop.install()
        value = registry.get(args.module_id)
    elif args.module_cmd == "enable":
        value = registry.set_enabled(args.module_id, True, tuple(args.approve or ()))
    elif args.module_cmd == "disable":
        value = registry.set_enabled(args.module_id, False)
    elif args.module_cmd == "uninstall":
        manifest = registry.uninstall(args.module_id)
        print(json.dumps({"id": manifest.id, "uninstalled": True, "data": manifest.uninstall}, ensure_ascii=False))
        return 0
    else:
        print(json.dumps([item.to_dict() for item in registry.list()], ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(value.to_dict(), ensure_ascii=False, indent=2))
    return 0


def cmd_workshop(args: argparse.Namespace) -> int:
    _, service = _module_services()
    if args.workshop_cmd == "create":
        result = service.create_event(WorkshopEvent(
            id=args.event_id,
            title=args.title,
            audience=args.audience,
            course_level=args.course_level,
            schedule=args.schedule,
            location=args.location,
            materials=tuple(args.material or ()),
            participant_ids=tuple(args.participant or ()),
            task_ids=tuple(args.task or ()),
            workflow_steps=tuple(args.step or ()),
        ))
        if not result.ok:
            raise ThreadDeskError(result.error or "workshop_error")
    print(json.dumps(result.value if result.value is not None else {"created": args.event_id}, ensure_ascii=False, indent=2))
    return 0


def cmd_mcp(_: argparse.Namespace) -> int:
    from threaddesk.ui.mcp_stdio import serve

    serve()
    return 0


def cmd_grok(args: argparse.Namespace) -> int:
    t = _lang(args)
    mode = "execute" if args.execute else "brainstorm"
    packet = _svc().grok(mode=mode, variant=args.variant, key=args.id)
    print(packet["prompt"])
    print("---")
    print(packet["command"])
    print(t("cli.packet.grok", path=packet["path"]))
    return 0


def cmd_gnom(args: argparse.Namespace) -> int:
    t = _lang(args)
    mode = "execute" if args.execute else "brainstorm"
    packet = _svc().gnom(mode=mode, variant=args.variant, key=args.id)
    print(packet["prompt"])
    print("---")
    print(packet["command"])
    print(t("cli.packet.gnom", path=packet["path"]))
    return 0


def _print_gate(status: dict, t: Translator) -> None:
    policy = status["policy"]
    today = status["today"]
    frozen = t("cli.gate.yes") if status["frozen"] else t("cli.gate.no")
    print(t("cli.gate.frozen", frozen=frozen, day=status["day"]))
    print(
        t(
            "cli.gate.execute_today",
            used=today["execute"],
            limit=policy["max_execute_day"],
            per_thread=policy["max_execute_thread_day"],
        )
    )
    print(
        t(
            "cli.gate.handoff_today",
            used=today["handoff"],
            limit=policy["max_handoff_day"],
            per_thread=policy["max_handoff_thread_day"],
        )
    )
    print(t("cli.gate.cooldown", seconds=policy["cooldown_seconds"]))
    last = status.get("last") or {}
    if last.get("at"):
        print(
            t(
                "cli.gate.last",
                action=last.get("action"),
                thread=last.get("thread_id"),
                at=last.get("at"),
            )
        )


def cmd_dash(args: argparse.Namespace) -> int:
    t = _lang(args)
    board = _svc().dashboard(include_archived=args.all)
    print(board["text"])
    print(t("cli.dash.html", path=board["html_path"]))
    if args.open:
        import webbrowser

        webbrowser.open(Path(board["html_path"]).resolve().as_uri())
        print(t("cli.dash.opened"))
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    t = _lang(args)
    svc = _svc()
    cmd = args.gate_cmd or "status"
    if cmd == "status":
        _print_gate(svc.gate(), t)
        return 0
    if cmd == "check":
        got = svc.gate_check(args.action, args.id)
        key = "cli.gate.allow" if got["allow"] else "cli.gate.block"
        print(t(key, action=got["action"]))
        if got["reason"]:
            print(got["reason"])
        else:
            print(
                t(
                    "cli.gate.remaining",
                    thread=got["remaining_thread"],
                    day=got["remaining_day"],
                )
            )
        return 0 if got["allow"] else 2
    if cmd == "freeze":
        _print_gate(svc.gate_freeze(True), t)
        return 0
    if cmd == "unfreeze":
        _print_gate(svc.gate_freeze(False), t)
        return 0
    _print_gate(
        svc.gate_set(
            max_execute_day=args.max_execute_day,
            max_execute_thread_day=args.max_execute_thread_day,
            max_handoff_day=args.max_handoff_day,
            max_handoff_thread_day=args.max_handoff_thread_day,
            cooldown_seconds=args.cooldown,
        ),
        t,
    )
    return 0


def cmd_prompt(args: argparse.Namespace) -> int:
    t = _lang(args)
    svc = _svc()
    if args.list_prompts:
        items = svc.prompts(args.id)
        if not items:
            print(t("cli.prompt.none"))
            return 0
        for item in items:
            print(
                f"{item.get('id')}  {item.get('created_at')}  "
                f"{item.get('target')}/{item.get('variant')}"
            )
        return 0
    text = svc.prompt(args.target, args.variant, args.id, save=args.save)
    print(text)
    if args.save:
        print()
        print(t("cli.prompt.stored"))
    return 0


def cmd_snap_load(args: argparse.Namespace) -> int:
    t = _lang(args)
    svc = _svc()
    snapshot = svc.store.get_snapshot(args.snap_id)
    thread = Thread.from_dict(thread_change(svc, args, "restore_snapshot", {"snapshot_id": args.snap_id}, key=snapshot.thread_id)["thread"])
    print(
        t("cli.snap.restored", id=thread.id, snapshot=thread.current_snapshot_id)
    )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    t = _lang(args)
    try:
        from threaddesk.ui.server import run
    except ImportError:
        print(t("cli.serve.missing"), file=sys.stderr)
        return 2
    print(t("cli.serve.running", host=args.host, port=args.port))
    run(host=args.host, port=args.port, open_browser=args.open)
    return 0


def cmd_graph(args: argparse.Namespace) -> int:
    if args.export:
        service = KnowledgeExportService(_svc().store)
        filtered_ids = None
        if args.kind or args.status:
            filtered_ids = [
                node.id for node in service.store.list_nodes()
                if (not args.kind or node.kind == args.kind)
                and (not args.status or node.status == args.status)
            ]
        payload = service.build(
            node_ids=args.ids if args.ids is not None else filtered_ids,
            include_private=args.include_private,
        )
        if args.format == "package" and args.preview:
            print(json.dumps(KnowledgePackageService(service.store).preview(payload), ensure_ascii=False, indent=2))
            return 0
        if args.format in ("xlsx", "pdf", "package"):
            if not args.output:
                print(_lang(args)("cli.graph.binary_output", format=args.format.upper(), extension=args.format), file=sys.stderr)
                return 2
            rendered_binary = (
                service.encode_xlsx(payload) if args.format == "xlsx"
                else KnowledgePackageService(service.store).encode(payload, language=args.lang) if args.format == "package"
                else encode_pdf(payload, language=args.lang, filters={"kind": args.kind, "status": args.status})
            )
            Path(args.output).write_bytes(rendered_binary)
        else:
            rendered = (
                service.encode_markdown(payload, language=args.lang)
                if args.format == "markdown"
                else encode_svg(payload, language=args.lang, filters={"kind": args.kind, "status": args.status})
                if args.format == "svg"
                else service.encode_csv(payload)
                if args.format == "csv"
                else service.encode(payload)
            )
            if args.output:
                Path(args.output).write_text(rendered, encoding="utf-8", newline="")
            else:
                print(rendered, end="")
        return 0
    payload = _svc().graph(kind=args.kind, status=args.status)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _load_authority_events(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8")
    stripped = raw.lstrip()
    if stripped.startswith("["):
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("authority_list")
        return data
    if stripped.startswith("{") and '"events"' in stripped[:400]:
        data = json.loads(raw)
        events = data.get("events")
        if not isinstance(events, list):
            raise ValueError("authority_events")
        return events
    events = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        events.append(json.loads(line))
    return events


def cmd_whiteboard_remove(args: argparse.Namespace) -> int:
    result = _svc().remove_whiteboard_entry(args.thread, args.entry)
    print(json.dumps(result, ensure_ascii=False))
    return 0


def cmd_authority(args: argparse.Namespace) -> int:
    """Import a Gnom JSON/JSONL envelope. Does not write the knowledge SQLite."""
    from threaddesk.graph import AuthorityGraph

    events = _load_authority_events(Path(args.path))
    graph = AuthorityGraph()
    added = graph.ingest(events)
    snap = graph.snapshot().to_dict()
    snap["imported"] = added
    text = json.dumps(snap, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


def build_parser(language: str = i18n.DEFAULT_LANGUAGE,
                 register: str = i18n.DEFAULT_REGISTER) -> argparse.ArgumentParser:
    t = _translator(language, register)
    p = argparse.ArgumentParser(prog="td", description=t("cli.description"))
    p.add_argument(
        "--lang",
        default=language,
        choices=list(i18n.LANGUAGES),
        help=t("cli.help.lang"),
    )
    p.add_argument(
        "--mode",
        default=register,
        choices=list(i18n.REGISTERS),
        help=t("cli.help.mode"),
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    from threaddesk.server_sync.pause import command as sync_control
    sync = sub.add_parser("sync-control", help=t("sync.profile"))
    sync.add_argument("action", choices=("status", "pause", "resume"))
    sync.add_argument("--workspace", type=Path)
    sync.add_argument("--expected")
    sync.set_defaults(func=sync_control)

    n = sub.add_parser("new", help=t("cli.help.new"))
    n.add_argument("title")
    n.add_argument("-d", "--description", default="")
    thread_change_options(n)
    n.set_defaults(func=cmd_new)

    ls = sub.add_parser("list", help=t("cli.help.list"))
    ls.add_argument("-a", "--all", action="store_true", help=t("cli.help.include_archived"))
    ls.set_defaults(func=cmd_list)

    sw = sub.add_parser("switch", help=t("cli.help.switch"))
    sw.add_argument("id", nargs="?", help=t("cli.help.switch_id"))
    thread_change_options(sw)
    sw.set_defaults(func=cmd_switch)

    cu = sub.add_parser("current", help=t("cli.help.current"))
    cu.set_defaults(func=cmd_current)

    nt = sub.add_parser("note", help=t("cli.help.note"))
    nt.add_argument("text")
    nt.add_argument("--id", default=None)
    nt.add_argument("-a", "--append", action="store_true")
    thread_change_options(nt)
    nt.set_defaults(func=cmd_note)

    ds = sub.add_parser("describe", help=t("cli.help.describe"))
    ds.add_argument("text")
    ds.add_argument("--id", default=None)
    thread_change_options(ds)
    ds.set_defaults(func=cmd_describe)

    st = sub.add_parser("status", help=t("cli.help.status"))
    st.add_argument("status")
    st.add_argument("--id", default=None)
    thread_change_options(st)
    st.set_defaults(func=cmd_status)

    fl = sub.add_parser("files", help=t("cli.help.files"))
    fls = fl.add_subparsers(dest="files_cmd", required=True)
    fls.add_parser("ls").set_defaults(func=cmd_files, id=None)
    fa = fls.add_parser("add")
    fa.add_argument("path")
    fa.add_argument("--id", default=None)
    thread_change_options(fa)
    fa.set_defaults(func=cmd_files)
    fr = fls.add_parser("rm")
    fr.add_argument("path")
    fr.add_argument("--id", default=None)
    thread_change_options(fr)
    fr.set_defaults(func=cmd_files)
    # ls needs optional --id
    fls.choices["ls"].add_argument("--id", default=None)

    rn = sub.add_parser("rename", help=t("cli.help.rename"))
    rn.add_argument("id")
    rn.add_argument("title")
    thread_change_options(rn)
    rn.set_defaults(func=cmd_rename)

    ar = sub.add_parser("archive", help=t("cli.help.archive"))
    ar.add_argument("id")
    thread_change_options(ar)
    ar.set_defaults(func=cmd_archive)

    ua = sub.add_parser("unarchive", help=t("cli.help.unarchive"))
    ua.add_argument("id")
    thread_change_options(ua)
    ua.set_defaults(func=cmd_unarchive)

    de = sub.add_parser("delete", help=t("cli.help.delete"))
    de.add_argument("id")
    de.add_argument("--yes", action="store_true")
    de.add_argument("--legacy-permanent", action="store_true", help=t("ui.mutation_legacy_delete"))
    thread_change_options(de)
    de.set_defaults(func=cmd_delete)

    ss = sub.add_parser("snap", help=t("cli.help.snap"))
    ssub = ss.add_subparsers(dest="snap_cmd", required=True)
    sv = ssub.add_parser("save", help=t("cli.help.snap_save"))
    sv.add_argument("label", nargs="?", default="")
    sv.add_argument("--id", default=None)
    thread_change_options(sv)
    sv.set_defaults(func=cmd_snap_save)
    sl = ssub.add_parser("list", help=t("cli.help.snap_list"))
    sl.add_argument("--id", default=None)
    sl.set_defaults(func=cmd_snap_list)
    ld = ssub.add_parser("load", help=t("cli.help.snap_load"))
    ld.add_argument("snap_id")
    thread_change_options(ld)
    ld.set_defaults(func=cmd_snap_load)

    pr = sub.add_parser("prompt", help=t("cli.help.prompt"))
    pr.add_argument("--target", default="grok", choices=["grok", "gnom", "generic"])
    pr.add_argument(
        "--variant", default="detailed", choices=["short", "detailed", "steps", "agent"]
    )
    pr.add_argument("--save", action="store_true", help=t("cli.help.prompt_save"))
    pr.add_argument("--id", default=None)
    pr.add_argument("--list", dest="list_prompts", action="store_true")
    pr.set_defaults(func=cmd_prompt)

    ho = sub.add_parser("handoff", help=t("cli.help.handoff"))
    ho.add_argument("--id", default=None)
    ho.add_argument("--target", default="generic", choices=["generic", "grok", "codex", "claude", "gnom-hub-v1"])
    ho.set_defaults(func=cmd_handoff)

    ib = sub.add_parser("inbox", help=t("cli.help.inbox"))
    ibs = ib.add_subparsers(dest="inbox_cmd", required=True)
    ibs.add_parser("list").set_defaults(func=cmd_inbox)
    ibi = ibs.add_parser("import")
    ibi.add_argument("path")
    ibi.set_defaults(func=cmd_inbox)
    ibd = ibs.add_parser("decide")
    ibd.add_argument("return_id")
    ibd.add_argument("choice", choices=["accepted", "rejected", "rework"])
    ibd.add_argument("--note", default="")
    ibd.set_defaults(func=cmd_inbox)

    mp = sub.add_parser("mcp", help=t("cli.help.mcp"))
    mp.set_defaults(func=cmd_mcp)

    gk = sub.add_parser("grok", help=t("cli.help.grok"))
    gk.add_argument("--execute", action="store_true", help=t("cli.help.grok_execute"))
    gk.add_argument(
        "--variant", default="detailed", choices=["short", "detailed", "steps", "agent"]
    )
    gk.add_argument("--id", default=None)
    gk.set_defaults(func=cmd_grok)

    gn = sub.add_parser("gnom", help=t("cli.help.gnom"))
    gn.add_argument("--execute", action="store_true", help=t("cli.help.gnom_execute"))
    gn.add_argument(
        "--variant", default="detailed", choices=["short", "detailed", "steps", "agent"]
    )
    gn.add_argument("--id", default=None)
    gn.set_defaults(func=cmd_gnom)

    gj = sub.add_parser("gnom-job", help=t("cli.help.gnom_job"))
    gjs = gj.add_subparsers(dest="gnom_job_cmd", required=True)
    gjb = gjs.add_parser("bind")
    gjb.add_argument("job_id")
    gjb.add_argument("--packet", default=None)
    gjb.set_defaults(func=cmd_gnom_job)
    gjc = gjs.add_parser("callback")
    gjc.add_argument("path")
    gjc.set_defaults(func=cmd_gnom_job)
    gjs.add_parser("list").set_defaults(func=cmd_gnom_job)

    mo = sub.add_parser("module", help=t("cli.help.module"))
    mos = mo.add_subparsers(dest="module_cmd", required=True)
    mos.add_parser("list").set_defaults(func=cmd_module)
    moi = mos.add_parser("install")
    moi.add_argument("module_id", choices=["workshop"])
    moi.set_defaults(func=cmd_module)
    moe = mos.add_parser("enable")
    moe.add_argument("module_id")
    moe.add_argument("--approve", action="append", default=[])
    moe.set_defaults(func=cmd_module)
    mod = mos.add_parser("disable")
    mod.add_argument("module_id")
    mod.set_defaults(func=cmd_module)
    mou = mos.add_parser("uninstall")
    mou.add_argument("module_id")
    mou.set_defaults(func=cmd_module)

    wo = sub.add_parser("workshop", help=t("cli.help.workshop"))
    wos = wo.add_subparsers(dest="workshop_cmd", required=True)
    woc = wos.add_parser("create")
    woc.add_argument("event_id")
    woc.add_argument("title")
    woc.add_argument("--audience", required=True)
    woc.add_argument("--course-level", required=True)
    woc.add_argument("--schedule", required=True)
    woc.add_argument("--location", required=True)
    woc.add_argument("--material", action="append", default=[])
    woc.add_argument("--participant", action="append", default=[])
    woc.add_argument("--task", action="append", default=[])
    woc.add_argument("--step", action="append", default=[])
    woc.set_defaults(func=cmd_workshop)

    gt = sub.add_parser("gate", help=t("cli.help.gate"))
    gts = gt.add_subparsers(dest="gate_cmd")
    gt.set_defaults(func=cmd_gate)
    gts.add_parser("status").set_defaults(func=cmd_gate)
    chk = gts.add_parser("check")
    chk.add_argument("--action", default="execute", choices=["execute", "handoff"])
    chk.add_argument("--id", default=None)
    chk.set_defaults(func=cmd_gate)
    gts.add_parser("freeze").set_defaults(func=cmd_gate)
    gts.add_parser("unfreeze").set_defaults(func=cmd_gate)
    gset = gts.add_parser("set")
    gset.add_argument("--max-execute-day", type=int, default=None)
    gset.add_argument("--max-execute-thread-day", type=int, default=None)
    gset.add_argument("--max-handoff-day", type=int, default=None)
    gset.add_argument("--max-handoff-thread-day", type=int, default=None)
    gset.add_argument("--cooldown", type=int, default=None)
    gset.set_defaults(func=cmd_gate)

    da = sub.add_parser("dash", help=t("cli.help.dash"))
    da.add_argument("-a", "--all", action="store_true", help=t("cli.help.include_archived"))
    da.add_argument("--open", action="store_true", help=t("cli.help.dash_open"))
    da.set_defaults(func=cmd_dash)

    gr = sub.add_parser("graph", help=t("cli.help.graph"))
    gr.add_argument("--kind", default=None)
    gr.add_argument("--status", default=None)
    gr.add_argument("--export", action="store_true")
    gr.add_argument("--format", choices=("json", "markdown", "csv", "xlsx", "svg", "pdf", "package"), default="json")
    gr.add_argument("--output", default=None)
    gr.add_argument("--preview", action="store_true")
    gr.add_argument("--ids", nargs="*", default=None)
    gr.add_argument("--include-private", action="store_true")
    gr.set_defaults(func=cmd_graph)

    wb = sub.add_parser("whiteboard", help=t("cli.help.whiteboard"))
    wbs = wb.add_subparsers(dest="whiteboard_cmd", required=True)
    wr = wbs.add_parser("remove", help=t("cli.help.whiteboard_remove"))
    wr.add_argument("thread")
    wr.add_argument("entry")
    wr.set_defaults(func=cmd_whiteboard_remove)

    au = sub.add_parser("authority", help=t("cli.help.authority"))
    aus = au.add_subparsers(dest="authority_cmd", required=True)
    aui = aus.add_parser("import", help=t("cli.help.authority_import"))
    aui.add_argument("path")
    aui.add_argument("--output", default=None)
    aui.set_defaults(func=cmd_authority)

    se = sub.add_parser("serve", aliases=["ui"], help=t("cli.help.serve"))
    se.add_argument("--host", default="127.0.0.1")
    se.add_argument("--port", type=int, default=8765)
    se.add_argument("--open", action="store_true", help=t("cli.help.serve_open"))
    se.set_defaults(func=cmd_serve)
    from threaddesk.ui.search_cli import register_search
    register_search(sub, language, _svc)
    from threaddesk.ui.library_cli import register_library
    register_library(sub, language, _svc)
    from threaddesk.ui.command_cli import register_commands
    register_commands(sub, _svc)
    return p


def main(argv: list[str] | None = None) -> int:
    items = sys.argv[1:] if argv is None else argv
    language = resolve_language(items)
    register = resolve_register(items)
    parser = build_parser(language, register)
    args = parser.parse_args(items)
    if args.func in (cmd_serve, cmd_mcp):
        return _invoke(args)
    from threaddesk.storage.maintenance import participant
    with participant():
        return _invoke(args)


def _invoke(args):
    try:
        result = int(args.func(args))
        if result == 0 and args.cmd not in {"library", "command", "sync-control"}:
            from threaddesk.services.library_refresh import refresh_existing
            from threaddesk.storage.maintenance import participant
            with participant():
                refresh_existing(_svc().store)
        return result
    except ThreadDeskError as exc:
        print(i18n.translate("cli.error", args.lang, args.mode, message=exc),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
