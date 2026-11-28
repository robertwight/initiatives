"""Regression tests from the Nov 28 data-integrity review."""

import json
import os
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from initiatives import Item, KeyEventsDateProvider, Link, Store, annotate
from initiatives.errors import ValidationError


def T(day, month=11):
    return f"2026-{month:02d}-{day:02d}T09:00:00-05:00"


class ReviewFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "s.json"
        self.store = Store(self.path)
        self.store.create_initiative("I", owner="Ada", owner_type="user", done="x", by="s", id="i", when=T(1))
        self.store.add_step("i", "A", owner="Ada", owner_type="user", by="s", id="a", when=T(1))

    def tearDown(self):
        self.tmp.cleanup()

    def _move(self, now):
        return [m for m in self.store.whose_move(now=now) if m.initiative_id == "i"][0]

    def test_displaced_step_does_not_keep_a_stale_clock(self):
        self.store.add_step("i", "X", owner="Bo", owner_type="user", by="s", id="x", order=1, when=T(2))
        self.store.mark_done("x", by="Bo", when=T(25))
        move = self._move(T(25))
        self.assertEqual(move.step_id, "a")
        self.assertEqual(move.age_days, 0)

    def test_update_cannot_make_the_only_required_step_optional(self):
        with self.assertRaises(ValidationError):
            self.store.update("a", by="s", optional=True)

    def test_first_step_cannot_be_optional_only(self):
        self.store.create_initiative("J", owner="Ada", owner_type="user", done="y", by="s", id="j")
        with self.assertRaises(ValidationError):
            self.store.add_step("j", "Only", owner="Ada", owner_type="user", by="s", optional=True)

    def test_group_cannot_take_the_last_required_step(self):
        self.store.create_initiative("J", owner="Ada", owner_type="user", done="y", by="s", id="j")
        self.store.add_step("j", "B", owner="Ada", owner_type="user", by="s", id="b")
        with self.assertRaises(ValidationError):
            self.store.group("a", "j", by="s")

    def test_same_status_keeps_the_clock_and_done_keeps_done_on(self):
        self.store.set_status("a", "waiting", by="s", waiting_on="Rob", when=T(2))
        self.store.set_status("a", "waiting", by="s", waiting_on="Rob", when=T(20))
        self.assertEqual(self.store.get("a").since, T(2))
        self.store.mark_done("a", by="s", when=T(21))
        self.store.mark_done("a", by="s", when=T(27))
        self.assertEqual(self.store.get("a").done_on, T(21))

    def test_unknown_fields_survive_a_rewrite(self):
        raw = json.loads(self.path.read_text())
        raw["meta"] = {"owner": "Owen"}
        raw["items"][1]["future_field"] = "keep"
        self.path.write_text(json.dumps(raw))
        self.store.add_note("a", "touch", by="s")
        again = json.loads(self.path.read_text())
        self.assertEqual(again["meta"], {"owner": "Owen"})
        self.assertEqual(again["items"][1]["future_field"], "keep")

    def test_a_symlinked_path_writes_the_real_file(self):
        link = Path(self.tmp.name) / "link.json"
        link.symlink_to(self.path)
        Store(link).add_note("a", "via link", by="s")
        self.assertTrue(link.is_symlink())
        self.assertEqual(Store(self.path).get("a").note, "via link")

    def test_file_mode_is_kept(self):
        os.chmod(self.path, 0o600)
        self.store.add_note("a", "x", by="s")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_orphan_temp_files_are_swept(self):
        orphan = self.path.with_name(f".{self.path.name}.999999.tmp")
        orphan.write_text("{partial")
        self.store.add_note("a", "x", by="s")
        self.assertFalse(orphan.exists())

    def test_link_and_unlink_an_existing_step(self):
        self.store.link("a", "key-events", "ke-1", by="s")
        self.assertEqual(self.store.get("a").links, (Link("key-events", "ke-1"),))
        self.store.link("a", "key-events", "ke-1", by="s", remove=True)
        self.assertEqual(self.store.get("a").links, ())

    def test_short_date_in_late_december_means_next_year(self):
        events = Path(self.tmp.name) / "ev.json"
        events.write_text(json.dumps([{"id": "k", "date": "Jan 3"}]))
        item = Item(id="r", kind="record", name="R", owner="A", owner_type="user", status="todo",
                    note="", by="a", changed=T(28, 12), links=(Link("key-events", "k"),))
        note = annotate([item], KeyEventsDateProvider(events), now=T(28, 12))["r"]
        self.assertEqual(note.urgency, "yellow")


if __name__ == "__main__":
    unittest.main()
