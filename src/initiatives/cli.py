"""The ``initiatives`` command. The same rules as the library, on a store file."""

from __future__ import annotations

import argparse
import json
import os
import sys

from initiatives import __version__
from initiatives.adapters.eventlog import load_eventlog
from initiatives.adapters.keyevents import KeyEventsDateProvider
from initiatives.dates import DateNote, annotate
from initiatives.errors import InitiativesError
from initiatives.model import OWNER_TYPES, STATUSES, Item
from initiatives.query import format_move
from initiatives.store import Store


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    chosen_store, chosen_json, chosen_dates, rest = _pull_globals(raw)
    parser = _parser()
    args = parser.parse_args(rest)
    if chosen_store is not None:
        args.store = chosen_store
    if chosen_json:
        args.json = True
    if chosen_dates is not None:
        args.dates = chosen_dates
    function = getattr(args, "func", None)
    if function is None:
        parser.print_help()
        return 2
    try:
        return function(args)
    except InitiativesError as exc:
        print(f"initiatives: {exc}", file=sys.stderr)
        return 1


def _pull_globals(argv: list[str]) -> tuple[str | None, bool, str | None, list[str]]:
    """Accept --store, --json, and --dates before or after the subcommand."""

    store = None
    dates = None
    as_json = False
    rest: list[str] = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--json":
            as_json = True
            index += 1
            continue
        if arg == "--store" and index + 1 < len(argv):
            store = argv[index + 1]
            index += 2
            continue
        if arg.startswith("--store="):
            store = arg.split("=", 1)[1]
            index += 1
            continue
        if arg == "--dates" and index + 1 < len(argv):
            dates = argv[index + 1]
            index += 2
            continue
        if arg.startswith("--dates="):
            dates = arg.split("=", 1)[1]
            index += 1
            continue
        rest.append(arg)
        index += 1
    return store, as_json, dates, rest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="initiatives",
        description=(
            "Track initiatives as one flat list of records. "
            "Set INITIATIVES_STORE, or pass --store on a command."
        ),
    )
    parser.add_argument("--version", action="version", version=f"initiatives {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--store",
        default=os.environ.get("INITIATIVES_STORE", "initiatives.json"),
        help="store file (env INITIATIVES_STORE, default ./initiatives.json)",
    )
    common.add_argument("--json", action="store_true", help="print JSON instead of text")
    common.add_argument(
        "--dates",
        default=os.environ.get("INITIATIVES_DATES"),
        help="key-events JSON read at display time (env INITIATIVES_DATES); dates are not stored",
    )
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

    step_cmd = commands.add_parser("step", help="insert a step, or change whether it is required")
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
    done.set_defaults(func=_done)

    status = commands.add_parser("status", parents=[common], help="set a status")
    status.add_argument("id")
    status.add_argument("status", choices=STATUSES)
    status.add_argument("--by", required=True)
    status.add_argument("--on", help="waiting_on phrase, when status is waiting")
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

    show = commands.add_parser("show", parents=[common], help="print one item")
    show.add_argument("id")
    show.set_defaults(func=_show)

    imported = commands.add_parser(
        "import-eventlog",
        parents=[common],
        help="read an event log into free-range records; does not write the source",
    )
    imported.add_argument("path")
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
    item = _store(args).demote(args.id, by=args.by)
    return _emit(args, item)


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
    item = _store(args).mark_done(args.id, by=args.by, note=args.note)
    return _emit(args, item)


def _status(args: argparse.Namespace) -> int:
    item = _store(args).set_status(args.id, args.status, by=args.by, waiting_on=args.on)
    return _emit(args, item)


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
    notes = _date_notes(args, store.items())
    if args.json:
        payload = []
        for move in moves:
            body = move.to_dict()
            _attach_display(body, notes.get(move.step_id or ""))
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
    if args.json:
        payload = []
        for item in items:
            body = item.to_dict()
            _attach_display(body, notes.get(item.id))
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
    body = item.to_dict()
    _attach_display(body, notes.get(item.id))
    if item.kind == "initiative":
        children = [row for row in items if row.parent == item.id]
        children.sort(key=lambda row: row.order or 0)
        body["steps"] = []
        for row in children:
            step = row.to_dict()
            _attach_display(step, notes.get(row.id))
            body["steps"].append(step)
    print(json.dumps(body, indent=2, ensure_ascii=False))
    return 0


def _import(args: argparse.Namespace) -> int:
    items = load_eventlog(args.path)
    _store(args).insert_many(items)
    if args.json:
        print(json.dumps([item.to_dict() for item in items], indent=2, ensure_ascii=False))
    else:
        for item in items:
            print(item.id)
    return 0


def _store(args: argparse.Namespace) -> Store:
    return Store(args.store)


def _date_notes(args: argparse.Namespace, items: list[Item]) -> dict[str, DateNote]:
    path = getattr(args, "dates", None)
    if not path:
        return {}
    return annotate(items, KeyEventsDateProvider(path))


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
