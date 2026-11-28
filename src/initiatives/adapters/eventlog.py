"""Read an event-log JSON file into free-range records.

The source is opened read-only and never rewritten. Rows use ``id``, ``date``,
``time``, ``event``, ``status``, ``owner``, ``update``, ``resolved``, ``by``,
and ``changed``.

Status maps like this:

- ``Open`` and ``new`` become ``todo``
- ``In progress`` becomes ``doing``
- ``Waiting on <person>`` becomes ``waiting``, with that person as ``owner``
  and as ``waiting_on``. It does not become ``doing``.
- ``Resolved``, ``handled``, and ``closed`` become ``done``, with ``done_on``
- ``Unverified`` becomes ``todo`` with ``unverified`` set

``date`` and ``time`` have no zone of their own. On a row that is already
doing, waiting, or done, they are stored on ``since`` in the offset of
``changed``. The core has no separate event-time field. A row with two
owners (``Ada / Quinn``) keeps the first as ``owner`` and the rest in ``note``.
``owner_type`` is ``user`` until a person says otherwise. The source file is
never rewritten.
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
    "open": ("todo", False),
    "new": ("todo", False),
    "in progress": ("doing", False),
    "resolved": ("done", False),
    "handled": ("done", False),
    "closed": ("done", False),
    "unverified": ("todo", True),
}
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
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

    status, person, unverified = _status(row["status"])
    changed = _changed(row["changed"])
    offset = parse(changed).utcoffset()
    if offset is None:
        raise AdapterError("changed needs a timezone")
    since = None if status == "todo" else _event_instant(row["date"], row["time"], offset)
    update = _blank(row["update"])
    resolved = _blank(row["resolved"])
    if status != "done" and resolved:
        raise AdapterError("resolved is set only on a resolved, handled, or closed row")

    done_on, extra = _resolved(resolved, changed, offset) if status == "done" else (None, None)
    if status == "done" and done_on is None:
        done_on = changed

    primary, extras = _split_owner(row["owner"])
    owner = person or primary
    mentioned = list(extras)
    if person and extras and primary != person:
        mentioned.insert(0, primary)
    parts = [part for part in (update, extra) if part]
    if mentioned:
        parts.append("also " + ", ".join(mentioned))
    note = "; ".join(parts)
    return Item(
        id=_text(row["id"], "id"),
        kind="record",
        name=_text(row["event"], "event"),
        owner=owner,
        owner_type="user",
        status=status,
        note=note,
        by=_text(row["by"], "by"),
        changed=changed,
        done_on=done_on,
        unverified=unverified,
        waiting_on=person,
        notes=tuple(parts),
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


def _status(value: object) -> tuple[str, str | None, bool]:
    if not isinstance(value, str):
        raise AdapterError("status must be a string")
    text = value.strip()
    mapped = _FIXED.get(text.lower())
    if mapped:
        return mapped[0], None, mapped[1]
    match = re.fullmatch(r"waiting on\s+(.+)", text, re.IGNORECASE)
    if match:
        person = match.group(1).strip()
        if not person or any(mark in person for mark in "\n\r"):
            raise AdapterError("Waiting on needs one plain-words person")
        return "waiting", person, False
    raise AdapterError(
        "status must be Open, new, In progress, Waiting on <person>, "
        f"Resolved, handled, closed, or Unverified; got {value!r}"
    )


def _split_owner(value: object) -> tuple[str, list[str]]:
    text = _text(value, "owner")
    parts = [part.strip() for part in text.split(" / ") if part.strip()]
    if len(parts) >= 2:
        return parts[0], parts[1:]
    return text, []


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
    display = _display_date(value, changed, offset)
    if display is not None:
        return display, None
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


def _display_date(value: str, changed: str, offset: timedelta) -> str | None:
    """A short display date such as ``Nov 2`` becomes an aware timestamp."""

    match = re.fullmatch(r"([A-Za-z]{3})\s+(\d{1,2})", value.strip())
    if not match:
        return None
    month = _MONTHS.get(match.group(1).lower())
    if month is None:
        return None
    day = int(match.group(2))
    changed_at = parse(changed)
    try:
        parsed = datetime(changed_at.year, month, day, tzinfo=timezone(offset))
    except ValueError:
        return None
    if parsed.date() > changed_at.date():
        try:
            parsed = parsed.replace(year=changed_at.year - 1)
        except ValueError:
            return None
    return parsed.isoformat()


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
