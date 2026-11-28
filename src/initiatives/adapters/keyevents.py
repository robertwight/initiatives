"""Read dates from a key-events JSON file at display time.

The file is opened read-only. Dates stay in that file. The initiatives store
keeps only ``{"source": "key-events", "ref": "<id>"}``.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from initiatives.dates import LinkedDate
from initiatives.errors import AdapterError
from initiatives.model import Item

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MONTH_NUMBER = {name.lower(): index for index, name in enumerate(_MONTHS, start=1)}


class KeyEventsDateProvider:
    """Example provider. It reads the ``date`` column and returns a label."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._rows = _read_index(self.path)

    def linked_date(self, item: Item, now: datetime) -> LinkedDate | None:
        for link in item.links:
            if link.source != "key-events":
                continue
            row = self._rows.get(link.ref)
            if row is None:
                return None
            raw = row.get("date")
            if not isinstance(raw, str) or not raw.strip():
                return None
            when = _calendar_day(raw.strip(), now)
            if when is None:
                return None
            return LinkedDate(label=_due_label(when), when=when)
        return None


def _read_index(path: Path) -> dict[str, dict]:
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
            raw = json.load(handle)
        except json.JSONDecodeError as exc:
            raise AdapterError(f"{path} is not valid JSON") from exc
    if not isinstance(raw, list):
        raise AdapterError(f"{path} must be a JSON list of events")
    index: dict[str, dict] = {}
    for row in raw:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            index[row["id"]] = row
    return index


def _calendar_day(value: str, now: datetime) -> datetime | None:
    zoned = now.tzinfo
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    if match:
        year, month, day = (int(part) for part in match.groups())
    else:
        short = re.fullmatch(r"([A-Za-z]{3})\s+(\d{1,2})", value)
        if not short:
            return None
        month = _MONTH_NUMBER.get(short.group(1).lower())
        if month is None:
            return None
        year = now.year
        day = int(short.group(2))
    try:
        when = datetime(year, month, day, tzinfo=zoned)
    except ValueError:
        return None
    if not match:
        # "Jan 3" read in late December means next January, not last.
        for shift in (-1, 1):
            try:
                other = when.replace(year=year + shift)
            except ValueError:
                continue
            if abs((other - now).days) < abs((when - now).days):
                when = other
    return when


def _due_label(when: datetime) -> str:
    return f"due {_MONTHS[when.month - 1]} {when.day}"
