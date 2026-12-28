"""Pilot follow-ups: calendar-day age, the Store close check, and the checkout wrapper."""

import os
import stat
import subprocess
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from initiatives import Store, ValidationError
from initiatives.query import age_days

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "bin" / "initiatives"
NY = ZoneInfo("America/New_York")
DONE = "The guide is on the site and a colleague can follow it without asking."
WHEN = "2026-11-09T18:00:00-05:00"


class CalendarAgeTests(unittest.TestCase):
    def test_nov_30_counts_21_calendar_days_not_20(self):
        # 21 calendar days before Nov 30 is Nov 9. Flooring elapsed seconds
        # from 18:00 to 12:00 gives 20, which is the off-by-one from the pilot.
        since = "2026-11-09T18:00:00-05:00"
        now = datetime(2026, 11, 30, 12, 0, tzinfo=NY)
        self.assertEqual(age_days(since, now), 21)

    def test_same_calendar_day_is_zero_even_after_many_hours(self):
        since = "2026-11-30T00:30:00-05:00"
        now = datetime(2026, 11, 30, 23, 0, tzinfo=NY)
        self.assertEqual(age_days(since, now), 0)

    def test_utc_stamp_uses_the_new_york_calendar_day(self):
        # 2026-11-10T03:00:00+00:00 is still Nov 9 in America/New_York.
        since = "2026-11-10T03:00:00+00:00"
        now = datetime(2026, 11, 30, 12, 0, tzinfo=NY)
        self.assertEqual(age_days(since, now), 21)

    def test_future_clock_reads_as_zero(self):
        since = "2026-12-01T09:00:00-05:00"
        now = datetime(2026, 11, 30, 12, 0, tzinfo=NY)
        self.assertEqual(age_days(since, now), 0)

    def test_whose_move_reports_the_calendar_age(self):
        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "guide.json")
            store.create_initiative(
                "Publish the field guide",
                owner="Ada",
                owner_type="user",
                done=DONE,
                by="Ada",
                when=WHEN,
            )
            store.add_step(
                "publish-the-field-guide",
                "Write the draft",
                owner="Ada",
                owner_type="user",
                by="Ada",
                when=WHEN,
            )
            move = store.whose_move(now=datetime(2026, 11, 30, 12, 0, tzinfo=NY))[0]
            self.assertEqual(move.age_days, 21)
            self.assertEqual(move.staleness, "yellow")


class StoreCloseCheckTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "guide.json")
        self.store.create_initiative(
            "Publish the field guide",
            owner="Ada",
            owner_type="user",
            done=DONE,
            by="Ada",
            when=WHEN,
        )
        self.store.add_step(
            "publish-the-field-guide",
            "Write the draft",
            owner="Ada",
            owner_type="user",
            by="Ada",
            when=WHEN,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_mark_done_refuses_while_a_required_step_is_open(self):
        with self.assertRaises(ValidationError) as caught:
            self.store.mark_done("publish-the-field-guide", by="Ada", when=WHEN)
        self.assertIn("cannot be done until every required step is done", str(caught.exception))
        self.assertEqual(self.store.get("publish-the-field-guide").status, "doing")

    def test_set_status_done_uses_the_same_check(self):
        with self.assertRaises(ValidationError):
            self.store.set_status("publish-the-field-guide", "done", by="Ada", when=WHEN)
        self.assertEqual(self.store.get("publish-the-field-guide").status, "doing")

    def test_close_succeeds_once_required_steps_are_done(self):
        self.store.mark_done("write-the-draft", by="Ada", when=WHEN)
        closed = self.store.mark_done(
            "publish-the-field-guide",
            by="Ada",
            note="The guide is on the site.",
            when=WHEN,
        )
        self.assertEqual(closed.status, "done")
        self.assertEqual(closed.note, "The guide is on the site.")

    def test_an_open_optional_step_does_not_block_close(self):
        self.store.add_step(
            "publish-the-field-guide",
            "Add a colophon",
            owner="North",
            owner_type="bot",
            by="Ada",
            optional=True,
            when=WHEN,
        )
        self.store.mark_done("write-the-draft", by="Ada", when=WHEN)
        closed = self.store.mark_done("publish-the-field-guide", by="Ada", when=WHEN)
        self.assertEqual(closed.status, "done")
        self.assertEqual(self.store.get("add-a-colophon").status, "todo")

    def test_empty_initiative_cannot_close(self):
        self.store.create_initiative(
            "Empty plan",
            owner="Ada",
            owner_type="user",
            done=DONE,
            by="Ada",
            id="empty-plan",
            when=WHEN,
        )
        with self.assertRaises(ValidationError):
            self.store.mark_done("empty-plan", by="Ada", when=WHEN)
        self.assertEqual(self.store.get("empty-plan").status, "doing")


class WrapperTests(unittest.TestCase):
    def test_wrapper_is_executable_and_sets_pythonpath(self):
        self.assertTrue(WRAPPER.is_file())
        mode = WRAPPER.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR)
        text = WRAPPER.read_text(encoding="utf-8")
        self.assertIn("PYTHONPATH", text)
        self.assertIn("/src", text)

    def test_wrapper_runs_without_an_editable_install(self):
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        result = subprocess.run(
            [str(WRAPPER), "--help"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("ModuleNotFoundError", result.stderr)
        self.assertIn("initiatives", result.stdout)


if __name__ == "__main__":
    unittest.main()
