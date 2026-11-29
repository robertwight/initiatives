"""The ``initiatives`` command. The same rules as the library, on a store file."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from initiatives import __version__
from initiatives.adapters.eventlog import load_eventlog
from initiatives.adapters.calendar import CalendarFileProvider
from initiatives.adapters.keyevents import KeyEventsContext
from initiatives.dates import DateNote, LinkContext, annotate, link_context
from initiatives.errors import InitiativesError
from initiatives.model import OWNER_TYPES, STATUSES, Item
from initiatives.query import format_move
from initiatives.rules import current_step
from initiatives.store import Store


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    parser = _parser()
    args = parser.parse_args(raw)
    function = getattr(args, "func", None)
    if function is None:
        parser.print_help()
        return 2
    store_path = getattr(args, "store", None)
    existed = Path(store_path).expanduser().exists() if store_path else True
    try:
        code = function(args)
    except InitiativesError as exc:
        print(f"initiatives: {exc}", file=sys.stderr)
        return 1
    if store_path and not existed:
        resolved = Path(store_path).expanduser().resolve()
        if resolved.exists():
            print(f"initiatives: created a new store at {resolved}", file=sys.stderr)
        else:
            print(f"initiatives: no store at {resolved} yet", file=sys.stderr)
    return code


def _globals(parser: argparse.ArgumentParser, *, suppress: bool) -> None:
    skip = argparse.SUPPRESS
    parser.add_argument(
        "--store",
        default=skip if suppress else os.environ.get("INITIATIVES_STORE", "initiatives.json"),
        help="store file (env INITIATIVES_STORE, default ./initiatives.json)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=skip if suppress else False,
        help="print JSON instead of text",
    )
    parser.add_argument(
        "--dates",
        default=skip if suppress else os.environ.get("INITIATIVES_DATES"),
        help="calendar export (.ics or JSON) read at display time for due dates (env INITIATIVES_DATES); not stored",
    )
    parser.add_argument(
        "--context",
        default=skip if suppress else os.environ.get("INITIATIVES_CONTEXT"),
        help="key-events JSON read at display time for linked rows, shown as context only (env INITIATIVES_CONTEXT)",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="initiatives",
        description=(
            "Track initiatives as one flat list of records. "
            "Set INITIATIVES_STORE, or pass --store on a command."
        ),
    )
    parser.add_argument("--version", action="version", version=f"initiatives {__version__}")
    # Global options work before or after the subcommand. The main parser holds
    # the real defaults; subcommands use SUPPRESS so they never overwrite a
    # value given before the subcommand.
    _globals(parser, suppress=False)
    common = argparse.ArgumentParser(add_help=False)
    _globals(common, suppress=True)
    commands = parser.add_subparsers(dest="command")

    create = commands.add_parser("create-initiative", parents=[common], help="open an initiative")
    create.add_argument("name")
    create.add_argument("--owner", required=True)
    create.add_argument("--owner-type", required=True, choices=OWNER_TYPES)
    create.add_argument("--done-line", "--done", dest="done", required=True)
    create.add_argument("--by", required=True)
    create.add_argument("--started-by", default="user", choices=("user", "bot"))
    create.add_argument("--request", default="")
    create.add_argument("--status", default="doing", choices=("doing", "paused", "done"))
    create.add_argument("--on", help="waiting_on phrase, when --status is waiting")
    create.add_argument("--id")
    create.add_argument("--stale-days", nargs=2, type=int, default=(14, 30), metavar=("YELLOW", "RED"))
    create.set_defaults(func=_create_initiative)

    step = commands.add_parser("add-step", parents=[common], help="add a todo step")
    step.add_argument("initiative")
    step.add_argument("name")
    step.add_argument("--owner", required=True)
    step.add_argument("--owner-type", required=True, choices=OWNER_TYPES)
    step.add_argument("--by", required=True)
    step.add_argument("--deliverable")
    step.add_argument("--optional", action="store_true")
    step.add_argument("--order", type=int)
    step.add_argument("--id")
    step.set_defaults(func=_add_step)

    step_cmd = commands.add_parser("step", parents=[common], help="insert a step, or change whether it is required")
    step_commands = step_cmd.add_subparsers(dest="step_command")
    step_add = step_commands.add_parser("add", parents=[common], help="insert a step at a position")
    step_add.add_argument("initiative")
    step_add.add_argument("name")
    step_add.add_argument("--owner", required=True)
    step_add.add_argument("--owner-type", required=True, choices=OWNER_TYPES)
    step_add.add_argument("--by", required=True)
    step_add.add_argument("--deliverable")
    step_add.add_argument("--optional", action="store_true")
    step_add.add_argument("--id")
    place = step_add.add_mutually_exclusive_group()
    place.add_argument("--after", help="insert after this step id")
    place.add_argument("--before", help="insert before this step id")
    place.add_argument("--at", type=int, help="1-based position")
    step_add.set_defaults(func=_step_add)
    step_promote = step_commands.add_parser("promote", parents=[common], help="make an optional step required")
    step_promote.add_argument("id")
    step_promote.add_argument("--by", required=True)
    step_promote.set_defaults(func=_promote)
    step_demote = step_commands.add_parser("demote", parents=[common], help="make a required step optional")
    step_demote.add_argument("id")
    step_demote.add_argument("--by", required=True)
    step_demote.set_defaults(func=_demote)

    record = commands.add_parser("add-record", parents=[common], help="capture a free-range record")
    record.add_argument("name")
    record.add_argument("--owner", required=True)
    record.add_argument("--owner-type", required=True, choices=OWNER_TYPES)
    record.add_argument("--by", required=True)
    record.add_argument("--status", default="todo", choices=STATUSES)
    record.add_argument("--on", help="waiting_on phrase, when --status is waiting")
    record.add_argument("--deliverable")
    record.add_argument("--id")
    record.set_defaults(func=_add_record)

    group = commands.add_parser("group", parents=[common], help="group a record under an initiative")
    group.add_argument("record")
    group.add_argument("--initiative", required=True)
    group.add_argument("--by", required=True)
    group.add_argument("--order", type=int, help="1-based position; omit to append")
    group.set_defaults(func=_group)

    waiting = commands.add_parser("waiting", parents=[common], help="set the one waiting_on phrase")
    waiting.add_argument("id")
    waiting.add_argument("--on", required=True)
    waiting.add_argument("--by", required=True)
    waiting.set_defaults(func=_waiting)

    done = commands.add_parser("done", parents=[common], help="mark an item done")
    done.add_argument("id")
    done.add_argument("--by", required=True)
    done.add_argument("--note")
    done.add_argument("--confirmed-by", help="who confirmed the close; required to close an initiative")
    done.set_defaults(func=_done)

    status = commands.add_parser("status", parents=[common], help="set a status")
    status.add_argument("id")
    status.add_argument("status", choices=STATUSES)
    status.add_argument("--by", required=True)
    status.add_argument("--on", help="waiting_on phrase, when status is waiting")
    status.add_argument("--confirmed-by", help="who confirmed the close; required to close an initiative")
    status.set_defaults(func=_status)

    note = commands.add_parser("note", parents=[common], help="append a note")
    note.add_argument("id")
    note.add_argument("text")
    note.add_argument("--by", required=True)
    note.set_defaults(func=_note)

    verify = commands.add_parser("verify", parents=[common], help="clear unverified")
    verify.add_argument("id")
    verify.add_argument("--by", required=True)
    verify.set_defaults(func=_verify)

    remove = commands.add_parser("remove", parents=[common], help="take a step off its initiative")
    remove.add_argument("id")
    remove.add_argument("--by", required=True)
    remove.set_defaults(func=_remove)

    link = commands.add_parser("link", parents=[common], help="link a record to a host record")
    link.add_argument("id")
    link.add_argument("--source", required=True)
    link.add_argument("--ref", required=True)
    link.add_argument("--by", required=True)
    link.add_argument("--remove", action="store_true", help="remove this link instead")
    link.set_defaults(func=_link)

    move = commands.add_parser("move", parents=[common], help="whose move it is")
    move.add_argument("--initiative", help="limit the list to one initiative id")
    move.set_defaults(func=_move)

    listing = commands.add_parser("list", parents=[common], help="list the store")
    listing.set_defaults(func=_list)

    show = commands.add_parser("show", parents=[common], help="print one item (text; --json for the record)")
    show.add_argument("id")
    show.set_defaults(func=_show)

    imported = commands.add_parser(
        "import-eventlog",
        parents=[common],
        help="read an event log into free-range records; does not write the source",
    )
    imported.add_argument("path")
    imported.add_argument(
        "--zone",
        help="IANA zone for times with no zone (default: this computer's local zone)",
    )
    imported.add_argument(
        "--bot",
        action="append",
        default=[],
        metavar="NAME",
        help="an owner that is a bot; repeat for each (also env INITIATIVES_BOTS, comma-separated)",
    )
    imported.add_argument(
        "--bots-file",
        help="file listing bot owners, one per line or a JSON list of names",
    )
    imported.set_defaults(func=_import)
    return parser


def _create_initiative(args: argparse.Namespace) -> int:
    item = _store(args).create_initiative(
        args.name,
        owner=args.owner,
        owner_type=args.owner_type,
        done=args.done,
        by=args.by,
        status=args.status,
        waiting_on=args.on,
        started_by=args.started_by,
        request=args.request,
        stale_days=tuple(args.stale_days),
        id=args.id,
    )
    return _emit(args, item)


def _add_step(args: argparse.Namespace) -> int:
    item = _store(args).add_step(
        args.initiative,
        args.name,
        owner=args.owner,
        owner_type=args.owner_type,
        by=args.by,
        deliverable=args.deliverable,
        optional=args.optional,
        order=args.order,
        id=args.id,
    )
    return _emit(args, item)


def _step_add(args: argparse.Namespace) -> int:
    item = _store(args).add_step(
        args.initiative,
        args.name,
        owner=args.owner,
        owner_type=args.owner_type,
        by=args.by,
        deliverable=args.deliverable,
        optional=args.optional,
        order=args.at,
        after=args.after,
        before=args.before,
        id=args.id,
    )
    return _emit(args, item)


def _promote(args: argparse.Namespace) -> int:
    item = _store(args).promote(args.id, by=args.by)
    return _emit(args, item)


def _demote(args: argparse.Namespace) -> int:
    store = _store(args)
    with store.exclusive():
        before = _current_of(store.items(), store.get(args.id).parent)
        item = store.demote(args.id, by=args.by)
        after = _current_of(store.items(), item.parent)
    if before is not None and before.id == item.id:
        message = (
            f"warning: {item.name!r} was the current step ({before.status}, {before.owner}'s move)"
        )
        if before.waiting_on:
            message += f", waiting on {before.waiting_on}"
        if after is not None:
            message += f". The move now goes to {after.name!r} ({after.owner})."
        else:
            message += ". Nothing is left to do; the initiative is ready to confirm close."
        message += " Promote it again to undo."
        print(message, file=sys.stderr)
    return _emit(args, item)


def _current_of(items: list[Item], parent: str | None) -> Item | None:
    if parent is None:
        return None
    return current_step([row for row in items if row.parent == parent])


def _add_record(args: argparse.Namespace) -> int:
    item = _store(args).create_record(
        args.name,
        owner=args.owner,
        owner_type=args.owner_type,
        by=args.by,
        status=args.status,
        waiting_on=args.on,
        deliverable=args.deliverable,
        id=args.id,
    )
    return _emit(args, item)


def _group(args: argparse.Namespace) -> int:
    item = _store(args).group(args.record, args.initiative, by=args.by, order=args.order)
    return _emit(args, item)


def _waiting(args: argparse.Namespace) -> int:
    item = _store(args).set_status(args.id, "waiting", by=args.by, waiting_on=args.on)
    return _emit(args, item)


def _done(args: argparse.Namespace) -> int:
    store = _store(args)
    with store.exclusive():
        note = _confirm_close(store, args, "done")
        item = store.mark_done(args.id, by=args.by, note=_join(args.note, note))
    return _emit(args, item)


def _status(args: argparse.Namespace) -> int:
    store = _store(args)
    with store.exclusive():
        note = _confirm_close(store, args, args.status)
        if note is not None:
            note = _join(store.get(args.id).note, note)
        item = store.set_status(args.id, args.status, by=args.by, waiting_on=args.on, note=note)
    return _emit(args, item)


def _confirm_close(store: Store, args: argparse.Namespace, status: str) -> str | None:
    """Closing an initiative needs a named confirmation. Steps do not."""

    if status != "done":
        return None
    item = store.get(args.id)
    if item.kind != "initiative" or item.status == "done":
        return None
    who = (getattr(args, "confirmed_by", None) or "").strip()
    if not who:
        raise InitiativesError(
            f"not closed: {item.id!r} is an initiative. Closing needs the user's OK. "
            "Ask first, then run again with --confirmed-by <name of who confirmed>."
        )
    return f"close confirmed by {who}"


def _join(first: str | None, second: str | None) -> str | None:
    parts = [part for part in (first, second) if part]
    return "; ".join(parts) if parts else None


def _note(args: argparse.Namespace) -> int:
    item = _store(args).add_note(args.id, args.text, by=args.by)
    return _emit(args, item)


def _verify(args: argparse.Namespace) -> int:
    item = _store(args).verify(args.id, by=args.by)
    return _emit(args, item)


def _remove(args: argparse.Namespace) -> int:
    item = _store(args).remove_step(args.id, by=args.by)
    return _emit(args, item)


def _link(args: argparse.Namespace) -> int:
    item = _store(args).link(args.id, args.source, args.ref, by=args.by, remove=args.remove)
    return _emit(args, item)


def _move(args: argparse.Namespace) -> int:
    store = _store(args)
    moves = store.whose_move()
    if args.initiative:
        moves = [move for move in moves if move.initiative_id == args.initiative]
    snapshot = store.items()
    notes = _date_notes(args, snapshot)
    context = _context_notes(args, snapshot)
    if args.json:
        payload = []
        for move in moves:
            body = move.to_dict()
            _attach_display(body, notes.get(move.step_id or ""))
            _attach_context(body, context.get(move.step_id or ""))
            payload.append(body)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif not moves:
        print("no open moves")
    else:
        for move in moves:
            print(_with_date(format_move(move), notes.get(move.step_id or "")))
    return 0


def _list(args: argparse.Namespace) -> int:
    items = _store(args).items()
    notes = _date_notes(args, items)
    context = _context_notes(args, items)
    if args.json:
        payload = []
        for item in items:
            body = item.to_dict()
            _attach_display(body, notes.get(item.id))
            _attach_context(body, context.get(item.id))
            payload.append(body)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    initiatives = [item for item in items if item.kind == "initiative"]
    steps: dict[str, list] = {}
    free = []
    for item in items:
        if item.kind == "record" and item.parent:
            steps.setdefault(item.parent, []).append(item)
        elif item.kind == "record":
            free.append(item)
    if not items:
        print("no items")
        return 0
    for initiative in initiatives:
        print(f"initiative  {initiative.id}  {initiative.status}  {initiative.owner}  {initiative.name}")
        for step in sorted(steps.get(initiative.id, []), key=lambda row: row.order or 0):
            tail = ""
            if step.optional:
                tail += "  optional"
            if step.waiting_on:
                tail += f"  waiting on {step.waiting_on}"
            note = notes.get(step.id)
            if note:
                tail += f"  {note.label}"
                if note.urgency:
                    tail += f"  {note.urgency}"
            print(f"  {step.order}  {step.id}  {step.status}  {step.owner}  {step.name}{tail}")
    for item in free:
        tail = ""
        note = notes.get(item.id)
        if note:
            tail = f"  {note.label}"
            if note.urgency:
                tail += f"  {note.urgency}"
        print(f"record  {item.id}  {item.status}  {item.owner}  {item.name}{tail}")
    return 0


def _show(args: argparse.Namespace) -> int:
    store = _store(args)
    items = store.items()
    item = next((row for row in items if row.id == args.id), None)
    if item is None:
        item = store.get(args.id)
    notes = _date_notes(args, items)
    context = _context_notes(args, items)
    body = item.to_dict()
    _attach_display(body, notes.get(item.id))
    _attach_context(body, context.get(item.id))
    if item.kind == "initiative":
        children = [row for row in items if row.parent == item.id]
        children.sort(key=lambda row: row.order or 0)
        body["steps"] = []
        for row in children:
            step = row.to_dict()
            _attach_display(step, notes.get(row.id))
            _attach_context(step, context.get(row.id))
            body["steps"].append(step)
    if args.json:
        print(json.dumps(body, indent=2, ensure_ascii=False))
    else:
        print(_show_text(body))
    return 0


def _show_text(body: dict) -> str:
    """A short plain-text view of what ``show --json`` prints."""

    lines = []
    if body["kind"] == "initiative":
        lines.append(f"{body['name']}  ({body['id']}, {body['status']})")
        lines.append(f"Owner: {body['owner']} ({body['owner_type']})")
        if body.get("done"):
            lines.append(f"Done when: {body['done']}")
        if body.get("request"):
            lines.append(f"Request: {body['request']}")
    else:
        lines.append(f"{body['name']}  ({body['id']}, {body['status']})")
        lines.append(f"Owner: {body['owner']} ({body['owner_type']})")
    lines.extend(_detail_lines(body, indent=""))
    steps = body.get("steps")
    if steps is not None:
        lines.append("Steps:" if steps else "Steps: none yet")
        for step in steps:
            flags = []
            if step.get("optional"):
                flags.append("optional")
            if step.get("unverified"):
                flags.append("unverified")
            tail = f" [{', '.join(flags)}]" if flags else ""
            lines.append(
                f"  {step.get('order')}. {step['name']}  ({step['id']}) "
                f"{step['status']}, {step['owner']}{tail}"
            )
            lines.extend(_detail_lines(step, indent="     "))
    return "\n".join(lines)


def _detail_lines(body: dict, *, indent: str) -> list[str]:
    lines = []
    if body.get("waiting_on"):
        lines.append(f"{indent}Waiting on: {body['waiting_on']}")
    if body.get("deliverable"):
        lines.append(f"{indent}Deliverable: {body['deliverable']}")
    if body.get("since") and body.get("status") != "done":
        lines.append(f"{indent}Since: {body['since'][:10]}")
    if body.get("done_on"):
        lines.append(f"{indent}Done on: {body['done_on'][:10]}")
    display = body.get("display")
    if display:
        label = display["label"]
        if display.get("inherited"):
            label += " (from a later step)"
        if display.get("urgency"):
            label += f", {display['urgency']}"
        lines.append(f"{indent}Date: {label}")
    if body.get("note"):
        lines.append(f"{indent}Note: {body['note']}")
    for extra in body.get("notes") or []:
        if extra != body.get("note"):
            lines.append(f"{indent}- {extra}")
    for entry in body.get("context") or []:
        if entry.get("missing"):
            lines.append(f"{indent}Context: {entry['source']} {entry['ref']} (not found)")
        else:
            lines.append(
                f"{indent}Context: {entry['source']} {entry['ref']}, "
                f"{entry.get('date') or 'no date'}, {entry.get('title') or ''} "
                f"({entry.get('status') or 'no status'})".rstrip()
            )
    return lines


def _import(args: argparse.Namespace) -> int:
    items = load_eventlog(args.path, _zone(args.zone), bots=_bot_list(args))
    _store(args).insert_many(items)
    if args.json:
        print(json.dumps([item.to_dict() for item in items], indent=2, ensure_ascii=False))
    else:
        for item in items:
            print(item.id)
    return 0


def _bot_list(args: argparse.Namespace) -> list[str]:
    names = list(args.bot or [])
    env = os.environ.get("INITIATIVES_BOTS", "")
    names.extend(part for part in env.split(","))
    if args.bots_file:
        try:
            text = Path(args.bots_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise InitiativesError(f"cannot read bots file {args.bots_file}: {exc}") from exc
        stripped = text.strip()
        if stripped.startswith("["):
            try:
                loaded = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise InitiativesError(f"{args.bots_file} is not valid JSON") from exc
            if not isinstance(loaded, list) or not all(isinstance(n, str) for n in loaded):
                raise InitiativesError(f"{args.bots_file} must be a JSON list of names")
            names.extend(loaded)
        else:
            names.extend(line.split("#", 1)[0] for line in text.splitlines())
    return [name.strip() for name in names if name.strip()]


def _zone(name: str | None):
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InitiativesError(f"unknown time zone {name!r}") from exc


def _store(args: argparse.Namespace) -> Store:
    return Store(args.store)


def _date_notes(args: argparse.Namespace, items: list[Item]) -> dict[str, DateNote]:
    path = getattr(args, "dates", None)
    if not path:
        return {}
    return annotate(items, CalendarFileProvider(path))


def _context_notes(args: argparse.Namespace, items: list[Item]) -> dict[str, list[LinkContext]]:
    path = getattr(args, "context", None)
    if not path:
        return {}
    return link_context(items, KeyEventsContext(path))


def _attach_context(body: dict, entries: list[LinkContext] | None) -> None:
    if entries:
        body["context"] = [entry.to_dict() for entry in entries]


def _attach_display(body: dict, note: DateNote | None) -> None:
    if note is None:
        return
    body["display"] = {"label": note.label, "urgency": note.urgency, "inherited": note.inherited}


def _with_date(line: str, note: DateNote | None) -> str:
    if note is None:
        return line
    extra = note.label
    if note.inherited:
        extra += " (from a later step)"
    if note.urgency:
        extra += f", {note.urgency}"
    return f"{line}, {extra}"


def _emit(args: argparse.Namespace, item: Item) -> int:
    if args.json:
        print(json.dumps(item.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(item.id)
    return 0
