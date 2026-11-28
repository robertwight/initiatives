"""The event-log adapter reads. It does not write the source."""

import json
import os
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from initiatives import Store
from initiatives.adapters.eventlog import load_eventlog, map_event
from initiatives.errors import AdapterError

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "eventlog.json"


class AdapterTests(unittest.TestCase):
    def test_fixture_maps_the_four_statuses(self):
        before = FIXTURE.read_bytes()
        items = {item.id: item for item in load_eventlog(FIXTURE)}
        self.assertEqual(FIXTURE.read_bytes(), before)

        outline = items["evt-outline"]
        self.assertEqual(outline.status, "done")
        self.assertEqual(outline.owner, "North")
        self.assertEqual(outline.done_on, "2026-11-02T00:00:00+00:00")
        self.assertEqual(outline.note, "Outline is in the shared folder")
        self.assertTrue(outline.unverified)
        self.assertIsNone(outline.initiative_id)

        draft = items["evt-draft"]
        self.assertEqual(draft.status, "doing")
        self.assertEqual(draft.owner, "Ada")
        self.assertIsNone(draft.waiting_on)
        self.assertIsNone(draft.done_on)

        review = items["evt-review"]
        self.assertEqual(review.status, "waiting")
        self.assertEqual(review.owner, "Quinn")
        self.assertEqual(review.waiting_on, "Quinn")
        self.assertEqual(review.since, "2026-11-05T15:00:00-05:00")
        self.assertNotEqual(review.owner, "Ada")

        figures = items["evt-figures"]
        self.assertEqual(figures.status, "todo")
        self.assertEqual(figures.owner, "Quinn")
        self.assertEqual(figures.since, "2026-11-06T10:00:00+00:00")
        for item in items.values():
            self.assertEqual(item.owner_type, "user")
            self.assertEqual(item.kind, "record")

    def test_source_is_opened_read_only(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "events.json"
            source.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
            source.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            before = source.read_bytes()

            real_open = os.open

            def guard(path, flags, *args, **kwargs):
                if Path(path) == source and flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND):
                    raise AssertionError("the adapter opened the source for writing")
                return real_open(path, flags, *args, **kwargs)

            with patch("initiatives.adapters.eventlog.os.open", guard):
                items = load_eventlog(source)
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(len(items), 4)
            mode = stat.S_IMODE(source.stat().st_mode)
            self.assertEqual(mode & 0o222, 0)

    def test_words_in_resolved_become_a_note(self):
        item = map_event(
            {
                "id": "evt-filed",
                "date": "2026-11-07",
                "time": "09:30:00",
                "event": "File the scans",
                "status": "Resolved",
                "owner": "Ada",
                "update": "Scans sent",
                "resolved": "Filed in the cabinet",
                "by": "Ada",
                "changed": "2026-11-07T09:40:00+00:00",
            }
        )
        self.assertEqual(item.status, "done")
        self.assertEqual(item.done_on, "2026-11-07T09:40:00+00:00")
        self.assertEqual(item.notes, ("Scans sent", "Filed in the cabinet"))

    def test_bad_rows_are_refused(self):
        base = json.loads(FIXTURE.read_text(encoding="utf-8"))[1]
        naive = dict(base, changed="2026-11-04T08:15:00")
        with self.assertRaises(AdapterError):
            map_event(naive)
        with self.assertRaises(AdapterError):
            map_event(dict(base, status="Closed"))
        with self.assertRaises(AdapterError):
            map_event(dict(base, status="Waiting on"))
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "events.json"
            source.write_text(json.dumps([base, base]), encoding="utf-8")
            with self.assertRaises(AdapterError) as caught:
                load_eventlog(source)
            self.assertIn("repeated", str(caught.exception))

    def test_import_lands_in_the_store_without_touching_the_source(self):
        before = FIXTURE.read_bytes()
        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "guide.json")
            items = load_eventlog(FIXTURE)
            store.insert_many(items)
            self.assertEqual(FIXTURE.read_bytes(), before)
            stored = {item.id: item for item in store.items()}
            self.assertEqual(stored["evt-review"].owner, "Quinn")
            self.assertTrue(stored["evt-review"].unverified)
            checked = store.verify("evt-review", by="Ada")
            self.assertFalse(checked.unverified)


if __name__ == "__main__":
    unittest.main()
