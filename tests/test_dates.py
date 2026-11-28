"""Dates are read at display time. They are not fields on the record."""

import unittest
from datetime import datetime, timedelta, timezone

from initiatives.adapters.keyevents import KeyEventsDateProvider
from initiatives.dates import LinkedDate, annotate
from initiatives.model import Item, Link

ROOT_FIXTURE = __import__("pathlib").Path(__file__).resolve().parents[1] / "examples" / "eventlog.json"
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


def record(item_id, order, parent="guide", links=(), optional=False, status="todo"):
    return Item(
        id=item_id,
        kind="record",
        name=item_id,
        owner="Ada",
        owner_type="user",
        status=status,
        note="",
        by="Ada",
        changed="2026-11-01T12:00:00+00:00",
        since="2026-11-01T12:00:00+00:00" if status != "todo" else None,
        done_on="2026-11-01T12:00:00+00:00" if status == "done" else None,
        parent=parent,
        order=order,
        optional=optional,
        links=links,
    )


class Fixed:
    def __init__(self, found):
        self.found = found

    def linked_date(self, item, now):
        for link in item.links:
            if link.ref in self.found:
                label, when = self.found[link.ref]
                return LinkedDate(label=label, when=when)
        return None


class DateTests(unittest.TestCase):
    def test_provider_reads_the_source_date(self):
        provider = KeyEventsDateProvider(ROOT_FIXTURE)
        item = Item(
            id="evt-outline",
            kind="record",
            name="Outline the field guide",
            owner="North",
            owner_type="user",
            status="done",
            note="",
            by="North",
            changed="2026-11-02T16:00:00+00:00",
            done_on="2026-11-02T00:00:00+00:00",
            since="2026-11-02T16:00:00+00:00",
            links=(Link(source="key-events", ref="evt-outline"),),
        )
        linked = provider.linked_date(item, NOW)
        self.assertIsNotNone(linked)
        self.assertEqual(linked.label, "due Nov 1")
        self.assertNotIn("2026-11-01", __import__("json").dumps(item.to_dict()))

    def test_urgency_propagates_backward_and_is_not_stored(self):
        soon = NOW + timedelta(days=3)
        later = record(
            "later",
            2,
            links=(Link(source="calendar", ref="later"),),
        )
        earlier = record("earlier", 1)
        provider = Fixed({"later": ("due Nov 4", soon)})
        notes = annotate([earlier, later], provider, now=NOW)
        self.assertEqual(notes["later"].label, "due Nov 4")
        self.assertEqual(notes["later"].urgency, "yellow")
        self.assertFalse(notes["later"].inherited)
        self.assertEqual(notes["earlier"].label, "due Nov 4")
        self.assertEqual(notes["earlier"].urgency, "yellow")
        self.assertTrue(notes["earlier"].inherited)
        optional = record("later", 2, links=(Link(source="calendar", ref="later"),), optional=True)
        quiet = annotate([earlier, optional], provider, now=NOW)
        self.assertNotIn("earlier", quiet)
        overdue = NOW - timedelta(days=1)
        notes = annotate([later], Fixed({"later": ("due Oct 31", overdue)}), now=NOW)
        self.assertEqual(notes["later"].urgency, "red")
