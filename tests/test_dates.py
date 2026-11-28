"""Dates are read at display time. They are not fields on the record."""

import unittest
from datetime import datetime, timedelta, timezone

from initiatives.adapters.keyevents import KeyEventsContext
from initiatives.dates import LinkedDate, annotate, link_context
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
    def test_key_events_link_is_context_not_a_due_date(self):
        provider = KeyEventsContext(ROOT_FIXTURE)
        item = record(
            "evt-outline",
            1,
            links=(Link(source="key-events", ref="evt-outline"),),
        )
        entries = provider.context(item)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].date, "2026-11-01")
        self.assertEqual(entries[0].title, "Outline the field guide")
        self.assertFalse(hasattr(provider, "linked_date"))
        self.assertEqual(link_context([item], provider)["evt-outline"][0].ref, "evt-outline")
        self.assertNotIn("date", item.to_dict())
        self.assertNotIn("2026-11-01", __import__("json").dumps(item.to_dict()["links"]))

    def test_a_dangling_context_link_shows_as_missing(self):
        item = record("x", 1, links=(Link(source="key-events", ref="nope"),))
        entry = KeyEventsContext(ROOT_FIXTURE).context(item)[0]
        self.assertIsNone(entry.date)
        self.assertIsNone(entry.title)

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
