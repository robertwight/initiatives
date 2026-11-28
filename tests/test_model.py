"""Record shape. One owner, one waiting_on, timestamps with a zone."""

import unittest
from datetime import datetime, timedelta, timezone

from initiatives import Item, ValidationError
from initiatives.timeutil import as_timestamp, normalize, parse


WHEN = "2026-11-28T12:00:00+00:00"


def record(**overrides):
    body = {
        "id": "draft",
        "kind": "record",
        "name": "Write the draft",
        "owner": "Ada",
        "owner_type": "user",
        "status": "todo",
        "note": "",
        "by": "Ada",
        "changed": WHEN,
    }
    body.update(overrides)
    return Item.from_dict(body)


class ModelTests(unittest.TestCase):
    def test_round_trip_keeps_every_field(self):
        item = record(notes=["Bring the outline"], deliverable="Field guide")
        again = Item.from_dict(item.to_dict())
        self.assertEqual(again, item)
        self.assertEqual(again.to_dict()["notes"], ["Bring the outline"])

    def test_unknown_fields_are_dropped(self):
        raw = record().to_dict()
        raw["depends_on"] = ["other"]
        raw["percent_complete"] = 40
        raw["lag_days"] = 3
        parsed = Item.from_dict(raw)
        stored = parsed.to_dict()
        self.assertNotIn("depends_on", stored)
        self.assertNotIn("percent_complete", stored)
        self.assertNotIn("lag_days", stored)

    def test_status_and_owner_type_are_closed(self):
        with self.assertRaises(ValidationError):
            record(status="optional")
        with self.assertRaises(ValidationError):
            record(status="closed")
        with self.assertRaises(ValidationError):
            record(owner_type="other")

    def test_one_owner_and_one_waiting_phrase(self):
        with self.assertRaises(ValidationError):
            record(owner=["Ada", "Quinn"])
        with self.assertRaises(ValidationError):
            record(status="waiting", waiting_on=["Quinn", "the archive"])
        with self.assertRaises(ValidationError):
            record(status="waiting", waiting_on="the archive\nand Quinn")
        with self.assertRaises(ValidationError):
            record(status="doing", waiting_on="the archive")
        waiting = record(status="waiting", waiting_on="  the archive  ")
        self.assertEqual(waiting.waiting_on, "the archive")

    def test_done_needs_done_on_and_a_zone(self):
        with self.assertRaises(ValidationError):
            record(status="done")
        done = record(status="done", done_on="2026-11-28T15:00:00Z")
        self.assertEqual(done.done_on, "2026-11-28T15:00:00+00:00")
        with self.assertRaises(ValidationError):
            record(status="todo", done_on=WHEN)
        with self.assertRaises(ValidationError):
            normalize("2026-11-28T12:00:00")
        with self.assertRaises(ValidationError):
            Item.from_dict(record().to_dict() | {"changed": "Tuesday"})

    def test_an_initiative_uses_the_pinned_statuses(self):
        body = record().to_dict()
        body.update(
            id="guide",
            kind="initiative",
            done="The guide is on the site.",
            started_by="bot",
            request="Fill the gaps.",
            stale_days=[14, 30],
            status="doing",
        )
        initiative = Item.from_dict(body)
        self.assertEqual(initiative.done, "The guide is on the site.")
        self.assertEqual(initiative.stale_days, (14, 30))
        body["status"] = "todo"
        with self.assertRaises(ValidationError):
            Item.from_dict(body)
        body["status"] = "doing"
        body["stale_days"] = [30, 14]
        with self.assertRaises(ValidationError):
            Item.from_dict(body)

    def test_record_shape_stays_flat(self):
        with self.assertRaises(ValidationError):
            record(done="It shipped.")
        with self.assertRaises(ValidationError):
            record(parent="guide")
        with self.assertRaises(ValidationError):
            record(notes="not a list")
        with self.assertRaises(ValidationError):
            record(optional="yes")

    def test_a_link_stores_no_date(self):
        linked = record(links=[{"source": "key-events", "ref": "evt-outline"}])
        self.assertEqual(linked.links[0].source, "key-events")
        self.assertEqual(linked.links[0].ref, "evt-outline")
        with self.assertRaises(ValidationError):
            record(links=[{"source": "calendar", "ref": "evt-1", "date": "2026-12-06"}])

    def test_now_uses_the_host_zone(self):
        stamped = as_timestamp(zone=timezone(timedelta(hours=-5)))
        self.assertTrue(stamped.endswith("-05:00"))
        self.assertIsNotNone(parse(as_timestamp()).utcoffset())

    def test_offset_is_preserved(self):
        zoned = datetime(2026, 11, 28, 7, 0, tzinfo=timezone(timedelta(hours=-5)))
        self.assertEqual(normalize(zoned.isoformat()), "2026-11-28T07:00:00-05:00")


if __name__ == "__main__":
    unittest.main()
