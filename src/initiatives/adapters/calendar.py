"""A simple file-based due-date provider for calendar exports and routines.

Reads a calendar export and returns a due date for a record linked with
``{"source": "calendar", "ref": "<uid>"}`` or ``{"source": "routine", ...}``.
The file is opened read-only. Nothing is written to the store.

Two formats, chosen by content:

* **ICS** (``.ics``): ``VEVENT`` and ``VTODO`` blocks. ``UID`` is the ref.
  ``DTSTART`` (or ``DUE`` on a to-do) is the date. A date-only value is that
  calendar day. A floating time is read in the render zone. ``TZID`` is
  honored when the zone is known. Cancelled items are skipped. **Recurring
  items (``RRULE``) are skipped:** the first ``DTSTART`` of a series is not
  the next occurrence, so a host that owns routines should export the next
  occurrence as JSON.
* **JSON**: a list (or ``{"events": [...]}``) of objects with ``id`` (or
  ``uid``), a ``due`` or ``start`` ISO-8601 date or datetime, and an optional
  ``title``. A ``date`` field is ignored on purpose, so a Key Events file passed
  here supplies nothing.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from initiatives.dates import LinkedDate, due_label
from initiatives.errors import AdapterError
from initiatives.model import Item

SOURCES = ("calendar", "routine")


class CalendarFileProvider:
    """DateProvider backed by an ICS file or a calendar-export JSON file."""

    def __init__(self, path: str | Path, sources: tuple[str, ...] = SOURCES) -> None:
        self.path = Path(path)
        self.sources = sources
        text = _read_text(self.path)
        if text.lstrip().startswith("BEGIN:VCALENDAR"):
            self._rows = _parse_ics(text)
        else:
            self._rows = _parse_json(text, self.path)

    def linked_date(self, item: Item, now: datetime) -> LinkedDate | None:
        for link in item.links:
            if link.source not in self.sources:
                continue
            row = self._rows.get(link.ref)
            if row is None:
                continue
            when, timed = _resolve(row, now.tzinfo)
            if when is None:
                continue
            return LinkedDate(label=due_label(when, with_time=timed), when=when)
        return None


def _read_text(path: Path) -> str:
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError as exc:
        raise AdapterError(f"cannot read {path}: {exc}") from exc
    try:
        handle = os.fdopen(descriptor, "r", encoding="utf-8")
    except Exception:
        os.close(descriptor)
        raise
    with handle:
        try:
            return handle.read()
        except (OSError, UnicodeDecodeError) as exc:
            raise AdapterError(f"cannot read {path}: {exc}") from exc


def _parse_json(text: str, path: Path) -> dict[str, dict]:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AdapterError(f"{path} is not valid JSON or ICS") from exc
    if isinstance(raw, dict):
        raw = raw.get("events", [])
    if not isinstance(raw, list):
        raise AdapterError(f"{path} must be a JSON list of events")
    rows: dict[str, dict] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        ref = entry.get("id", entry.get("uid"))
        value = entry.get("due", entry.get("start"))
        if isinstance(ref, str) and isinstance(value, str):
            rows[ref] = {"value": value.strip(), "zone": entry.get("tz")}
    return rows


_PROP = re.compile(r"^([A-Za-z-]+)((?:;[^:]*)*):(.*)$")


def _parse_ics(text: str) -> dict[str, dict]:
    lines: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    rows: dict[str, dict] = {}
    block: dict | None = None
    for line in lines:
        upper = line.strip().upper()
        if upper in ("BEGIN:VEVENT", "BEGIN:VTODO"):
            block = {}
            continue
        if upper in ("END:VEVENT", "END:VTODO"):
            if block and block.get("uid") and block.get("value"):
                if not block.get("skip"):
                    rows[block["uid"]] = block
            block = None
            continue
        if block is None:
            continue
        match = _PROP.match(line)
        if not match:
            continue
        name, params, value = match.group(1).upper(), match.group(2), match.group(3).strip()
        if name == "UID":
            block["uid"] = value
        elif name == "RRULE":
            block["skip"] = True
        elif name == "STATUS" and value.upper() == "CANCELLED":
            block["skip"] = True
        elif name in ("DTSTART", "DUE"):
            if name == "DUE" or "value" not in block:
                block["value"] = value
                tzid = re.search(r"TZID=([^;:]+)", params, re.IGNORECASE)
                block["zone"] = tzid.group(1) if tzid else None
    return rows


def _resolve(row: dict, render_zone: tzinfo | None) -> tuple[datetime | None, bool]:
    value = row["value"]
    zone = _zone(row.get("zone")) or render_zone
    compact = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?", value)
    try:
        if compact:
            year, month, day, hour, minute, second, utc = compact.groups()
            if hour is None:
                return datetime(int(year), int(month), int(day), tzinfo=render_zone), False
            moment = datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0))
            if utc:
                return moment.replace(tzinfo=timezone.utc).astimezone(render_zone), True
            return moment.replace(tzinfo=zone), True
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            day = date.fromisoformat(value)
            return datetime(day.year, day.month, day.day, tzinfo=render_zone), False
        text = value[:-1] + "+00:00" if value.endswith("Z") else value
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None, False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone)
    else:
        moment = moment.astimezone(render_zone) if render_zone else moment
    return moment, True


def _zone(name: object) -> tzinfo | None:
    if not isinstance(name, str) or not name:
        return None
    try:
        return ZoneInfo(name)
    except Exception:
        return None
