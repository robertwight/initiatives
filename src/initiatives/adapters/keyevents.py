"""Show linked Key Events rows as context. They are not deadlines.

The file is opened read-only. The initiatives store keeps only
``{"source": "key-events", "ref": "<id>"}``. This reader returns the row's
``date`` and ``event`` as plain text for ``show``. It never returns a due date,
so nothing linked to a Key Events row turns yellow or red. Due dates come only
from calendar events and routines (see :mod:`initiatives.adapters.calendar`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from initiatives.dates import LinkContext
from initiatives.errors import AdapterError
from initiatives.model import Item

SOURCE = "key-events"


class KeyEventsContext:
    """Context provider for a key-events JSON list."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._rows = _read_index(self.path)

    def context(self, item: Item) -> list[LinkContext]:
        found: list[LinkContext] = []
        for link in item.links:
            if link.source != SOURCE:
                continue
            row = self._rows.get(link.ref)
            if row is None:
                found.append(LinkContext(SOURCE, link.ref, None, None))
                continue
            found.append(
                LinkContext(
                    source=SOURCE,
                    ref=link.ref,
                    date=_text(row.get("date")),
                    title=_text(row.get("event")),
                    status=_text(row.get("status")),
                )
            )
        return found


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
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
