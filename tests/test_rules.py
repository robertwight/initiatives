"""Framework rules: order, waiting, grouping, whose move, staleness, privacy."""

import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from initiatives import Store, ValidationError
from initiatives.timeutil import as_timestamp, parse


DONE = "The guide is on the site and a colleague can follow it without asking."
NOW = "2026-11-28T12:00:00+00:00"


class RuleTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "guide.json")

    def tearDown(self):
        self._tmp.cleanup()

    def initiative(self, **kwargs):
        body = dict(
            name="Publish the field guide",
            owner="Ada",
            owner_type="user",
            done_line=DONE,
            by="Ada",
            when=NOW,
        )
        body.update(kwargs)
        return self.store.create_initiative(**body)

    def step(self, initiative, name, **kwargs):
        body = dict(owner="Ada", owner_type="user", by="Ada", when=NOW)
        body.update(kwargs)
        return self.store.add_step(initiative.id, name, **body)

    def test_order_is_the_only_dependency(self):
        guide = self.initiative()
        first = self.step(guide, "Outline the chapters", owner="North", owner_type="bot")
        second = self.step(guide, "Write the draft")
        with self.assertRaises(ValidationError) as caught:
            self.store.mark_done(second.id, by="Ada", when=NOW)
        self.assertIn("order is the dependency", str(caught.exception))
        self.store.mark_done(first.id, by="North", when=NOW)
        draft = self.store.get(second.id)
        self.assertEqual(draft.status, "todo")
        self.assertEqual(draft.since, NOW)

    def test_optional_steps_do_not_block(self):
        guide = self.initiative()
        required = self.step(guide, "Write the draft")
        optional = self.step(guide, "Add a colophon", optional=True, owner="North", owner_type="bot")
        self.store.mark_done(optional.id, by="North", when=NOW)
        self.assertEqual(self.store.get(optional.id).status, "done")
        with self.assertRaises(ValidationError):
            later = self.step(guide, "Publish it")
            self.store.mark_done(later.id, by="Ada", when=NOW)
        self.assertEqual(self.store.get(required.id).status, "todo")

    def test_waiting_is_one_phrase_and_clears(self):
        guide = self.initiative()
        draft = self.step(guide, "Write the draft", deliverable="Field guide")
        waiting = self.store.set_status(draft.id, "waiting", by="Ada", waiting_on="the photo archive", when=NOW)
        self.assertEqual(waiting.waiting_on, "the photo archive")
        self.assertEqual(waiting.deliverable, "Field guide")
        resumed = self.store.set_status(draft.id, "doing", by="Ada", when=NOW)
        self.assertIsNone(resumed.waiting_on)
        finished = self.store.mark_done(draft.id, by="Ada", when=NOW)
        self.assertEqual(finished.status, "done")
        self.assertEqual(finished.deliverable, "Field guide")
        self.assertEqual(finished.done_on, NOW)
        self.assertEqual(self.store.get(guide.id).status, "doing")

    def test_group_midstream_moves_the_ball(self):
        guide = self.initiative()
        draft = self.step(guide, "Write the draft")
        figures = self.store.create_record(
            "Collect figure sources",
            owner="Quinn",
            owner_type="external",
            by="Ada",
            status="doing",
            when=NOW,
        )
        with self.assertRaises(ValidationError):
            self.store.group(figures.id, guide.id, by="Ada", when=NOW)
        grouped = self.store.group(figures.id, guide.id, by="Ada", order=1, when=NOW)
        self.assertEqual(grouped.order, 1)
        self.assertEqual(grouped.status, "doing")
        self.assertEqual(self.store.get(draft.id).order, 2)
        moves = self.store.whose_move(now=NOW)
        self.assertEqual(moves[0].whose, "Quinn")
        self.assertEqual(moves[0].step_id, figures.id)
        self.store.set_status(figures.id, "waiting", by="Quinn", waiting_on="the photo archive", when=NOW)
        self.store.mark_done(figures.id, by="Quinn", when=NOW)
        after = self.store.whose_move(now=NOW)
        self.assertEqual(after[0].whose, "Ada")
        self.assertEqual(after[0].step_name, "Write the draft")

    def test_nothing_closes_on_its_own(self):
        guide = self.initiative()
        only = self.step(guide, "Write the draft")
        self.store.mark_done(only.id, by="Ada", when=NOW)
        move = self.store.whose_move(now=NOW)[0]
        self.assertEqual(move.reason, "confirm close")
        self.assertEqual(move.whose, "Ada")
        self.assertEqual(self.store.get(guide.id).status, "doing")
        closed = self.store.mark_done(guide.id, by="Ada", note="The guide is on the site.", when=NOW)
        self.assertEqual(closed.status, "done")
        self.assertEqual(closed.note, "The guide is on the site.")
        self.assertEqual(self.store.whose_move(now=NOW), [])

    def test_empty_initiative_and_one_owner(self):
        guide = self.initiative()
        move = self.store.whose_move(now=NOW)[0]
        self.assertEqual(move.reason, "no steps yet")
        self.assertEqual(move.whose, "Ada")
        changed = self.store.update(guide.id, by="North", owner="North", owner_type="bot", when=NOW)
        self.assertEqual(changed.owner, "North")
        self.assertEqual(changed.owner_type, "bot")

    def test_reopen_waits_until_later_steps_are_todo(self):
        guide = self.initiative()
        first = self.step(guide, "Outline the chapters")
        second = self.step(guide, "Write the draft")
        self.store.mark_done(first.id, by="Ada", when=NOW)
        self.store.mark_done(second.id, by="Ada", when=NOW)
        with self.assertRaises(ValidationError):
            self.store.set_status(first.id, "doing", by="Ada", when=NOW)
        self.store.set_status(second.id, "todo", by="Ada", when=NOW)
        reopened = self.store.set_status(first.id, "doing", by="Ada", when=NOW)
        self.assertEqual(reopened.status, "doing")
        self.assertIsNone(reopened.done_on)

    def test_staleness_defaults_and_pause(self):
        moment = parse(NOW)
        aging = self.store.create_record(
            "Write the draft",
            owner="Ada",
            owner_type="user",
            by="Ada",
            status="doing",
            when=as_timestamp(moment - timedelta(days=14)),
        )
        move = self.store.whose_move(now=moment)[0]
        self.assertEqual(move.staleness, "slowing")
        self.assertEqual(move.age_days, 14)
        fresh = self.store.create_record(
            "Collect figure sources",
            owner="Quinn",
            owner_type="external",
            by="Ada",
            status="doing",
            when=as_timestamp(moment - timedelta(days=13)),
        )
        by_id = {item.step_id: item for item in self.store.whose_move(now=moment)}
        self.assertEqual(by_id[fresh.id].staleness, "fresh")
        stuck = self.store.create_record(
            "File the scans",
            owner="Ada",
            owner_type="user",
            by="Ada",
            status="blocked",
            when=as_timestamp(moment - timedelta(days=30)),
        )
        blocked = {item.step_id: item for item in self.store.whose_move(now=moment)}[stuck.id]
        self.assertEqual(blocked.status, "blocked")
        self.assertEqual(blocked.staleness, "stuck")
        self.store.set_status(aging.id, "paused", by="Ada", when=NOW)
        paused = {item.step_id: item for item in self.store.whose_move(now=moment)}[aging.id]
        self.assertIsNone(paused.staleness)
        self.assertIsNone(paused.age_days)

    def test_initiative_thresholds_and_resume(self):
        moment = parse(NOW)
        old = as_timestamp(moment - timedelta(days=3))
        guide = self.initiative(slowing_days=2, stuck_days=5, when=old)
        draft = self.step(guide, "Write the draft", when=old)
        self.store.set_status(draft.id, "doing", by="Ada", when=old)
        move = self.store.whose_move(now=moment)[0]
        self.assertEqual(move.staleness, "slowing")
        self.assertEqual(move.age_days, 3)
        self.store.set_status(guide.id, "paused", by="Ada", when=NOW)
        held = self.store.whose_move(now=moment)[0]
        self.assertEqual(held.reason, "paused")
        self.assertIsNone(held.staleness)
        self.store.set_status(guide.id, "doing", by="Ada", when=NOW)
        resumed = self.store.whose_move(now=moment)[0]
        self.assertEqual(resumed.staleness, "fresh")
        self.assertEqual(resumed.age_days, 0)
        self.assertEqual(self.store.get(draft.id).since, NOW)

    def test_notes_are_sentences_not_steps(self):
        guide = self.initiative()
        draft = self.step(guide, "Write the draft")
        noted = self.store.add_note(draft.id, "Two witnesses, in person.", by="Ada", when=NOW)
        self.assertEqual(noted.notes, ("Two witnesses, in person.",))
        with self.assertRaises(ValidationError):
            self.store.add_note(draft.id, "line one\nline two", by="Ada", when=NOW)

    def test_hook_hides_the_whole_initiative(self):
        guide = self.initiative()
        self.step(guide, "Write the draft", owner="Quinn", owner_type="external")
        loose = self.store.create_record(
            "File the scans", owner="Ada", owner_type="user", by="Ada", when=NOW
        )

        class HideExternal:
            def visible(self, item, viewer):
                return item.owner_type != "external"

        hidden = self.store.whose_move(now=NOW, viewer="Ada", hook=HideExternal())
        self.assertEqual([move.step_id for move in hidden], [loose.id])
        self.assertEqual(len(self.store.whose_move(now=NOW)), 2)
        with self.assertRaises(ValidationError):
            self.store.whose_move(now=NOW, hook=HideExternal())

    def test_free_range_record_is_a_move(self):
        item = self.store.create_record(
            "Collect figure sources",
            owner="Quinn",
            owner_type="external",
            by="Ada",
            when=NOW,
        )
        move = self.store.whose_move(now=NOW)[0]
        self.assertEqual(move.reason, "free-range")
        self.assertEqual(move.whose, "Quinn")
        self.assertEqual(move.step_id, item.id)
        self.assertIsNone(move.staleness)


if __name__ == "__main__":
    unittest.main()
