"""Display dates and link context. Nothing here is written back to the store.

A host owns the calendar. A record may point at it with ``links``.

* **Due dates** come only from calendar events and routines. At render time a
  :class:`DateProvider` reads the date, and urgency is computed from those
  reads. A step with no date of its own inherits the soonest date of a later
  required step, because that later step is waiting on it.
* **Context** comes from every other linked source, such as a Key Events log.
  A :class:`ContextProvider` shows the linked row's date and title. It is
  never a deadline and never turns anything yellow or red.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

from initiatives.model import Item
from initiatives.timeutil import as_timestamp, parse

SOON_DAYS = 7


@dataclass(frozen=True, slots=True)
class LinkedDate:
    """A date read from the host. It is not a field on the record."""

    label: str
    when: datetime


@dataclass(frozen=True, slots=True)
class DateNote:
    """What the display should say for one record."""

    item_id: str
    label: str
    urgency: str | None
    inherited: bool


@dataclass(frozen=True, slots=True)
class LinkContext:
    """What a linked host row says, shown as context. Not a due date."""

    source: str
    ref: str
    date: str | None
    title: str | None
    status: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "source": self.source,
            "ref": self.ref,
            "date": self.date,
            "title": self.title,
            "status": self.status,
        }


class ContextProvider(Protocol):
    """Read-only. Shows what linked host rows say. Never supplies urgency."""

    def context(self, item: Item) -> list[LinkContext]:
        """Return one entry per link this provider recognizes."""


def due_label(when: datetime, *, with_time: bool = False) -> str:
    """``due Dec 9``, or ``due Dec 9, 2:00 PM`` for a timed event."""

    label = f"due {_MONTHS[when.month - 1]} {when.day}"
    if with_time:
        clock = when.strftime("%I:%M %p").lstrip("0")
        label += f", {clock}"
    return label


def link_context(items: list[Item], provider: ContextProvider) -> dict[str, list[LinkContext]]:
    """Context for each item that has a recognized link. Not stored."""

    found: dict[str, list[LinkContext]] = {}
    for item in items:
        if not item.links:
            continue
        entries = provider.context(item)
        if entries:
            found[item.id] = entries
    return found


class DateProvider(Protocol):
    """Read-only. Implementations must not write the initiatives store.

    Return a date only for a calendar event or a routine. A log row is context,
    not a deadline.
    """
    def linked_date(self, item: Item, now: datetime) -> LinkedDate | None:
        """Return the host date for this item, or None."""


def annotate(
    items: list[Item],
    provider: DateProvider,
    *,
    now: datetime | str | None = None,
) -> dict[str, DateNote]:
    """Labels and urgency for a render. The result is not stored."""

    moment = parse(as_timestamp(now))
    own = {
        item.id: provider.linked_date(item, moment)
        for item in items
        if item.kind == "record"
    }
    grouped: dict[str, list[Item]] = {}
    for item in items:
        if item.kind == "record" and item.parent:
            grouped.setdefault(item.parent, []).append(item)

    notes: dict[str, DateNote] = {}
    covered: set[str] = set()
    for steps in grouped.values():
        ordered = sorted(steps, key=lambda step: (step.order or 0, step.id))
        for index, step in enumerate(ordered):
            covered.add(step.id)
            note = _note_for(step, ordered[index + 1 :], own, moment)
            if note is not None:
                notes[step.id] = note
    for item in items:
        if item.kind == "record" and item.id not in covered:
            note = _note_for(item, [], own, moment)
            if note is not None:
                notes[item.id] = note
    return notes


def urgency_of(when: datetime, now: datetime) -> str | None:
    """Red on the due day or after it. Yellow for the next seven days."""

    delta = (when.astimezone(now.tzinfo).date() - now.date()).days
    if delta <= 0:
        return "red"
    if delta <= SOON_DAYS:
        return "yellow"
    return None


def _note_for(
    step: Item,
    later: list[Item],
    own: dict[str, LinkedDate | None],
    now: datetime,
) -> DateNote | None:
    mine = own.get(step.id)
    if step.status == "done":
        if mine is None:
            return None
        return DateNote(item_id=step.id, label=mine.label, urgency=None, inherited=False)

    chosen = mine
    inherited = False
    for follower in later:
        if follower.status == "done" or follower.optional:
            continue
        linked = own.get(follower.id)
        if linked is None:
            continue
        if chosen is None or linked.when < chosen.when:
            chosen = linked
            inherited = True
    if chosen is None:
        return None
    return DateNote(
        item_id=step.id,
        label=chosen.label,
        urgency=urgency_of(chosen.when, now),
        inherited=inherited,
    )
