"""The file: atomic replace, a version gate, and a fast load."""

import json
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from initiatives import Item, Store, StoreError, ValidationError


WHEN = "2026-11-28T12:00:00+00:00"


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.path = Path(self._tmp.name) / "guide.json"
        self.store = Store(self.path)

    def tearDown(self):
        self._tmp.cleanup()

    def test_round_trip_and_missing_file(self):
        self.assertEqual(self.store.items(), [])
        item = self.store.create_initiative(
            "Publish the field guide",
            owner="Ada",
            owner_type="user",
            done_line="The guide is on the site.",
            by="Ada",
            when=WHEN,
        )
        again = Store(self.path).get(item.id)
        self.assertEqual(again.to_dict(), item.to_dict())
        self.assertFalse(any(self.path.parent.glob(f".{self.path.name}.*.tmp")))

    def test_failed_replace_keeps_the_old_file(self):
        self.store.create_record("Write the draft", owner="Ada", owner_type="user", by="Ada", when=WHEN)
        before = self.path.read_bytes()

        def boom(*_args, **_kwargs):
            raise OSError("disk full")

        with patch("initiatives.store.os.replace", boom):
            with self.assertRaises(StoreError):
                self.store.create_record(
                    "Collect figure sources", owner="Quinn", owner_type="external", by="Ada", when=WHEN
                )
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(any(self.path.parent.glob(f".{self.path.name}.*.tmp")))

    def test_bad_files_are_refused(self):
        self.path.write_text("{", encoding="utf-8")
        with self.assertRaises(StoreError):
            self.store.items()
        self.path.write_text(json.dumps({"version": 2, "items": []}), encoding="utf-8")
        with self.assertRaises(StoreError):
            self.store.items()

    def test_insert_is_all_or_nothing(self):
        kept = self.store.create_record("Write the draft", owner="Ada", owner_type="user", by="Ada", when=WHEN)
        before = self.path.read_bytes()
        rogue = Item(
            id="orphan",
            kind="record",
            name="Orphan step",
            owner="Ada",
            owner_type="user",
            status="todo",
            note="",
            by="Ada",
            changed=WHEN,
            initiative_id="missing",
            order=1,
        )
        with self.assertRaises(ValidationError):
            self.store.insert_many([rogue])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([item.id for item in self.store.items()], [kept.id])

    def test_reentrant_lock_does_not_deadlock(self):
        started = time.monotonic()
        with self.store.exclusive():
            guide = self.store.create_initiative(
                "Publish the field guide",
                owner="Ada",
                owner_type="user",
                done_line="The guide is on the site.",
                by="Ada",
                when=WHEN,
            )
            self.store.add_step(guide.id, "Write the draft", owner="Ada", owner_type="user", by="Ada", when=WHEN)
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(len(self.store.items()), 2)

    def test_thousands_of_records_load_and_query(self):
        items = []
        for number in range(1000):
            items.append(
                Item(
                    id=f"init-{number:04d}",
                    kind="initiative",
                    name=f"Initiative {number}",
                    owner="Ada",
                    owner_type="user",
                    status="doing",
                    note="",
                    by="Ada",
                    changed=WHEN,
                    since=WHEN,
                    done_line="It shipped.",
                    slowing_days=14,
                    stuck_days=30,
                )
            )
            items.append(
                Item(
                    id=f"step-{number:04d}-a",
                    kind="record",
                    name=f"Do the work {number}",
                    owner="Ada",
                    owner_type="user",
                    status="doing",
                    note="",
                    by="Ada",
                    changed=WHEN,
                    since=WHEN,
                    initiative_id=f"init-{number:04d}",
                    order=1,
                )
            )
            items.append(
                Item(
                    id=f"step-{number:04d}-b",
                    kind="record",
                    name=f"Check the work {number}",
                    owner="Quinn",
                    owner_type="external",
                    status="todo",
                    note="",
                    by="Ada",
                    changed=WHEN,
                    initiative_id=f"init-{number:04d}",
                    order=2,
                )
            )
        self.store.insert_many(items)
        started = time.monotonic()
        loaded = Store(self.path)
        moves = loaded.whose_move(now=WHEN)
        elapsed = time.monotonic() - started
        self.assertEqual(len(loaded.items()), 3000)
        self.assertEqual(len(moves), 1000)
        self.assertEqual(moves[0].whose, "Ada")
        self.assertLess(elapsed, 1.5)
        self.assertGreater(self.path.stat().st_size, 1000)
        self.assertTrue(os.access(self.path, os.R_OK))


if __name__ == "__main__":
    unittest.main()
