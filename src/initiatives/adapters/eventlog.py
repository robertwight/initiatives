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

``date`` and ``time`` are not copied. ``since`` is the row's ``changed``
time: when that status was last written, not when the event happened or
comes due. The row is linked as ``{"source": "key-events", "ref": "<id>"}``
so a display can read the date back from the source. Text longer than a record field (a long ``update`` or ``event``) is clipped
with an ellipsis; the source row keeps the full text. A row with two owners
(``Ada / Quinn``) keeps the first as ``owner`` and the rest in ``note``.
``owner_type`` is ``user`` unless the owner is in the ``bots`` list the
host passes (matched without regard to case), which imports as ``bot``. A row that is not
done but still has ``resolved`` text (a reopened row) keeps those words as a
note, ``earlier resolved: Nov 27``. A ``changed`` time with no zone, such as
``2026-11-26 02:08 PM``, is read in the host's local zone (or the ``zone``
argument). The source file is never rewritten.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from initiatives.errors import AdapterError, ValidationError
from initiatives.model import Item, Link
from initiatives.timeutil import localize, parse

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


def load_eventlog(
    path: str | Path,
    zone: tzinfo | None = None,
    *,
    bots: Iterable[str] | None = None,
) -> list[Item]:
    """Map every row. The source file is not opened for writing.

    ``bots`` names owners that are bots; their rows import with
    ``owner_type`` ``bot``. Everyone else stays ``user``.

    A ``changed`` time with no zone, such as ``2026-11-26 02:08 PM``, is read
    in ``zone`` when given, otherwise in the host's local zone.
    """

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
            item = map_event(row, zone, bots=bots)
        except (AdapterError, ValidationError) as exc:
            raise AdapterError(f"{source} row {index}: {exc}") from exc
        if item.id in seen:
            raise AdapterError(f"{source} row {index}: id {item.id!r} is repeated")
        seen.add(item.id)
        items.append(item)
    return items


def map_event(
    row: object,
    zone: tzinfo | None = None,
    *,
    bots: Iterable[str] | None = None,
) -> Item:
    """Map one event object to a free-range record. ``bots`` as in ``load_eventlog``."""

    if not isinstance(row, dict):
        raise AdapterError("each event must be a JSON object")
    missing = [key for key in _KEYS if key not in row]
    if missing:
        raise AdapterError("missing " + ", ".join(missing))

    status, person, unverified = _status(row["status"])
    changed = _changed(row["changed"], zone)
    offset = parse(changed).utcoffset()
    if offset is None:
        raise AdapterError("changed needs a timezone")
    since = changed
    update = _blank(row["update"])
    resolved = _blank(row["resolved"])
    reopened = ""
    if status != "done" and resolved:
        # A reopened row keeps its old resolved text. It is not done now, so
        # keep the words as a note instead of refusing the whole file.
        reopened = f"earlier resolved: {resolved}"
        resolved = ""

    done_on, extra = _resolved(resolved, changed, offset) if status == "done" else (None, None)
    if status == "done" and done_on is None:
        done_on = changed

    primary, extras = _split_owner(row["owner"])
    owner = person or primary
    mentioned = list(extras)
    if person and extras and primary != person:
        mentioned.insert(0, primary)
    parts = [part for part in (update, extra, reopened) if part]
    if mentioned:
        parts.append("also " + ", ".join(mentioned))
    note = _clip("; ".join(parts), 500)
    parts = [_clip(part, 500) for part in parts]
    return Item(
        id=_text(row["id"], "id"),
        kind="record",
        name=_clip(_text(row["event"], "event"), 160),
        owner=owner,
        owner_type="bot" if owner.casefold() in _bot_names(bots) else "user",
        status=status,
        note=note,
        by=_text(row["by"], "by"),
        changed=changed,
        done_on=done_on,
        unverified=unverified,
        waiting_on=person,
        notes=tuple(parts),
        since=since,
        links=(Link(source="key-events", ref=_text(row["id"], "id")),),
    )


def _bot_names(bots: Iterable[str] | None) -> set[str]:
    if bots is None:
        return set()
    if isinstance(bots, str):
        raise ValidationError("bots must be a list of names, not one string")
    return {name.strip().casefold() for name in bots if name and name.strip()}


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


def _changed(value: object, zone: tzinfo | None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AdapterError("changed must be a timestamp")
    try:
        return localize(value, zone)
    except ValidationError as exc:
        raise AdapterError(str(exc)) from exc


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
    return " ".join(value.split())


def _clip(text: str, limit: int) -> str:
    """Fit a long source text to a record field. The source row keeps all of it."""

    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AdapterError(f"{field} is empty")
    return value.strip()
