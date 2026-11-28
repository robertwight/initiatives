"""Read an event-log JSON file into free-range records.

The source is opened read-only and never rewritten. Rows use ``id``, ``date``,
``time``, ``event``, ``status``, ``owner``, ``update``, ``resolved``, ``by``,
and ``changed``.

Status maps like this:

- ``Open`` becomes ``todo``
- ``In progress`` becomes ``doing``
- ``Waiting on <person>`` becomes ``status=waiting``, ``owner=<person>``,
  and ``waiting_on`` set to that same plain-words person. One owner per item,
  so the row's original owner is not kept.
- ``Resolved`` becomes ``done``

``date`` and ``time`` have no zone of their own. They are read in the offset
carried by ``changed``. Every mapped item is ``unverified``, because this
file does not say whether the owner is a user, a bot, or an outside party.
The mapped owner type is ``user`` until a person checks it.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from initiatives.errors import AdapterError, ValidationError
from initiatives.model import Item
from initiatives.timeutil import normalize, parse

_KEYS = ("id", "date", "time", "event", "status", "owner", "update", "resolved", "by", "changed")
_FIXED = {
    "open": "todo",
    "in progress": "doing",
    "resolved": "done",
}


def load_eventlog(path: str | Path) -> list[Item]:
    """Map every row. The source file is not opened for writing."""

    source = Path(path)
    text = _read_only(source)
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AdapterError(f"{source} is not valid JSON") from exc
    if not isinstance(raw, list):
        raise AdapterError(f"{source} must be a JSON list of events")

    items: list[Item] = []
    seen: set[str] = set()
    for index, row in enumerate(raw, start=1):
        try:
            item = map_event(row)
        except (AdapterError, ValidationError) as exc:
            raise AdapterError(f"{source} row {index}: {exc}") from exc
        if item.id in seen:
            raise AdapterError(f"{source} row {index}: id {item.id!r} is repeated")
        seen.add(item.id)
        items.append(item)
    return items


def map_event(row: object) -> Item:
    """Map one event object to a free-range record."""

    if not isinstance(row, dict):
        raise AdapterError("each event must be a JSON object")
    missing = [key for key in _KEYS if key not in row]
    if missing:
        raise AdapterError("missing " + ", ".join(missing))

    status, person = _status(row["status"])
    changed = _changed(row["changed"])
    offset = parse(changed).utcoffset()
    if offset is None:
        raise AdapterError("changed needs a timezone")
    since = _event_instant(row["date"], row["time"], offset)
    update = _blank(row["update"])
    resolved = _blank(row["resolved"])
    if status != "done" and resolved:
        raise AdapterError("resolved is set only when status is Resolved")

    done_on, extra = _resolved(resolved, changed, offset) if status == "done" else (None, None)
    if status == "done" and done_on is None:
        done_on = changed

    notes = tuple(part for part in (update, extra) if part)
    owner = person if person else _text(row["owner"], "owner")
    return Item(
        id=_text(row["id"], "id"),
        kind="record",
        name=_text(row["event"], "event"),
        owner=owner,
        owner_type="user",
        status=status,
        note=update or extra or "",
        by=_text(row["by"], "by"),
        changed=changed,
        done_on=done_on,
        unverified=True,
        waiting_on=person,
        notes=notes,
        since=since,
    )


def _read_only(source: Path) -> str:
    try:
        descriptor = os.open(source, os.O_RDONLY)
    except OSError as exc:
        raise AdapterError(f"cannot read {source}: {exc}") from exc
    try:
        handle = os.fdopen(descriptor, "r", encoding="utf-8")
    except Exception:
        os.close(descriptor)
        raise
    with handle:
        try:
            return handle.read()
        except OSError as exc:
            raise AdapterError(f"cannot read {source}: {exc}") from exc


def _status(value: object) -> tuple[str, str | None]:
    if not isinstance(value, str):
        raise AdapterError("status must be a string")
    text = value.strip()
    mapped = _FIXED.get(text.lower())
    if mapped:
        return mapped, None
    match = re.fullmatch(r"waiting on\s+(.+)", text, re.IGNORECASE)
    if match:
        person = match.group(1).strip()
        if not person or any(mark in person for mark in "\n\r"):
            raise AdapterError("Waiting on needs one plain-words person")
        return "waiting", person
    raise AdapterError(
        "status must be Open, In progress, Waiting on <person>, or Resolved; "
        f"got {value!r}"
    )


def _changed(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AdapterError("changed must be an ISO-8601 timestamp with a timezone")
    try:
        return normalize(value)
    except ValidationError as exc:
        raise AdapterError(str(exc)) from exc


def _event_instant(date: object, time: object, offset: timedelta) -> str:
    if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise AdapterError(f"date must be YYYY-MM-DD, got {date!r}")
    if not isinstance(time, str) or not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", time):
        raise AdapterError(f"time must be HH:MM or HH:MM:SS, got {time!r}")
    clock = time if len(time) == 8 else f"{time}:00"
    try:
        parsed = datetime.fromisoformat(f"{date}T{clock}")
    except ValueError as exc:
        raise AdapterError(f"bad date or time: {date} {time}") from exc
    return parsed.replace(tzinfo=timezone(offset), microsecond=0).isoformat()


def _resolved(value: str, changed: str, offset: timedelta) -> tuple[str | None, str | None]:
    if not value:
        return None, None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        parsed = datetime.fromisoformat(f"{value}T00:00:00").replace(tzinfo=timezone(offset))
        return parsed.isoformat(), None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None, value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone(offset))
    return parsed.replace(microsecond=0).isoformat(), None


def _blank(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise AdapterError("update and resolved must be strings")
    return value.strip()


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AdapterError(f"{field} is empty")
    return value.strip()
