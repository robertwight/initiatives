"""Tests for the Nov 28 decisions: host-zone import, context-only Key Events,
the last open required step, argparse globals, and the store env var."""

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from initiatives import CalendarFileProvider, Item, Link, Store, annotate
from initiatives.adapters.eventlog import load_eventlog, map_event
from initiatives.cli import main
from initiatives.errors import AdapterError, StoreError, ValidationError
from initiatives.timeutil import localize

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=NY)


def run(*args, env=None):
    out, err = StringIO(), StringIO()
    with patch("sys.stdout", out), patch("sys.stderr", err), patch.dict(os.environ, env or {}):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def step(item_id, order, links=(), status="todo", optional=False, parent="g"):
    return Item(id=item_id, kind="record", name=item_id, owner="Ada", owner_type="user", status=status,
                note="", by="a", changed="2026-12-01T09:00:00-05:00", parent=parent, order=order,
                optional=optional, links=links, since=None if status == "todo" else "2026-12-01T09:00:00-05:00",
                done_on="2026-12-01T09:00:00-05:00" if status == "done" else None)


class HostZoneImportTests(unittest.TestCase):
    def test_twelve_hour_clock_in_an_explicit_zone(self):
        self.assertEqual(localize("2026-11-26 02:08 PM", NY), "2026-11-26T14:08:00-05:00")
        self.assertEqual(localize("2026-11-26 12:40 AM", NY), "2026-11-26T00:40:00-05:00")
        self.assertEqual(localize("2026-07-04 02:08 PM", NY), "2026-07-04T14:08:00-04:00")  # DST

    def test_iso_without_zone_and_with_zone(self):
        self.assertEqual(localize("2026-11-26T14:08:00", NY), "2026-11-26T14:08:00-05:00")
        self.assertEqual(localize("2026-11-26 14:08", NY), "2026-11-26T14:08:00-05:00")
        self.assertEqual(localize("2026-11-26T14:08:00Z", NY), "2026-11-26T14:08:00+00:00")
        self.assertEqual(localize("2026-11-26T14:08:00-08:00", NY), "2026-11-26T14:08:00-08:00")

    def test_default_is_the_host_local_zone(self):
        expected = datetime(2026, 11, 26, 14, 8).astimezone().isoformat()
        self.assertEqual(localize("2026-11-26 02:08 PM"), expected)

    def test_garbage_is_refused(self):
        with self.assertRaises(ValidationError):
            localize("last Tuesday", NY)

    def test_real_key_events_format_imports(self):
        items = load_eventlog(EX / "eventlog-host.json", NY)
        self.assertEqual(items[0].changed, "2026-11-26T14:08:00-05:00")
        self.assertEqual(items[0].since, "2026-11-26T14:08:00-05:00")

    def test_a_reopened_row_keeps_its_old_resolved_text_as_a_note(self):
        row = json.loads((EX / "eventlog-host.json").read_text())[0]
        row.update(status="Open", resolved="Nov 27")
        item = map_event(row, NY)
        self.assertEqual(item.status, "todo")
        self.assertIsNone(item.done_on)
        self.assertIn("earlier resolved: Nov 27", item.notes)

    def test_long_source_text_is_clipped_not_refused(self):
        row = json.loads((EX / "eventlog-host.json").read_text())[0]
        row.update(update="word " * 200, event="E" * 320)
        item = map_event(row, NY)
        self.assertEqual(len(item.note), 500)
        self.assertTrue(item.note.endswith("…"))
        self.assertEqual(len(item.name), 160)
        self.assertLessEqual(max(len(n) for n in item.notes), 500)

    def test_cli_import_zone_option_and_source_untouched(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "events.json"
            source.write_bytes((EX / "eventlog-host.json").read_bytes())
            before = source.read_bytes()
            code, out, err = run("--store", str(Path(tmp) / "s.json"), "import-eventlog", str(source),
                                 "--zone", "America/New_York", "--json")
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)[0]["changed"], "2026-11-26T14:08:00-05:00")
            self.assertEqual(source.read_bytes(), before)
            code, out, err = run("--store", str(Path(tmp) / "t.json"), "import-eventlog", str(source),
                                 "--zone", "Not/AZone")
            self.assertEqual(code, 1)
            self.assertIn("unknown time zone", err)

    def test_stored_timestamps_are_still_never_naive(self):
        with self.assertRaises(ValidationError):
            Item(id="x", kind="record", name="x", owner="a", owner_type="user", status="todo",
                 note="", by="a", changed="2026-11-26 02:08 PM")


class ContextOnlyTests(unittest.TestCase):
    def _store(self, tmp):
        store = Store(Path(tmp) / "s.json")
        store.create_initiative("G", owner="Ada", owner_type="user", done="x", by="a", id="g")
        store.add_step("g", "Proofread chapter 3", owner="Ada", owner_type="user", by="a", id="sign")
        store.add_step("g", "Collect figures", owner="Ada", owner_type="user", by="a", id="scan")
        store.link("scan", "key-events", "evt-outline", by="a")
        return store

    def test_key_events_link_never_makes_urgency(self):
        with TemporaryDirectory() as tmp:
            store = self._store(tmp)
            code, out, err = run("--store", str(store.path), "--context", str(EX / "eventlog.json"),
                                 "--dates", str(EX / "calendar.json"), "list", "--json")
            self.assertEqual(code, 0, err)
            rows = {row["id"]: row for row in json.loads(out)}
            self.assertEqual(rows["scan"]["context"][0]["date"], "2026-11-01")
            self.assertNotIn("display", rows["scan"])
            self.assertNotIn("display", rows["sign"])  # nothing inherited from a context link

    def test_show_prints_date_and_title_and_no_color(self):
        with TemporaryDirectory() as tmp:
            store = self._store(tmp)
            code, out, err = run("--store", str(store.path), "--json", "show", "g", "--context", str(EX / "eventlog.json"))
            self.assertEqual(code, 0, err)
            shown = json.loads(out)
            scan = [s for s in shown["steps"] if s["id"] == "scan"][0]
            self.assertEqual(scan["context"][0]["title"], "Outline the field guide")
            self.assertNotIn("display", scan)
            code, out, err = run("--store", str(store.path), "move", "--context", str(EX / "eventlog.json"))
            self.assertNotIn("red", out)
            self.assertNotIn("yellow", out)

    def test_a_key_events_file_passed_as_dates_supplies_nothing(self):
        item = step("a", 1, links=(Link("key-events", "evt-outline"),))
        provider = CalendarFileProvider(EX / "eventlog.json")
        self.assertEqual(annotate([item], provider, now=NOW), {})
        # and a calendar provider ignores a key-events link even if the ref matches
        cal = CalendarFileProvider(EX / "calendar.json")
        self.assertEqual(annotate([step("b", 1, links=(Link("key-events", "sign-docs"),))], cal, now=NOW), {})

    def test_calendar_json_gives_a_due_date_and_urgency(self):
        cal = CalendarFileProvider(EX / "calendar.json")
        notes = annotate([step("a", 1, links=(Link("calendar", "sign-docs"),))], cal, now=NOW)
        self.assertEqual(notes["a"].label, "due Dec 9")
        self.assertEqual(notes["a"].urgency, "yellow")  # 5 days out
        late = annotate([step("a", 1, links=(Link("calendar", "sign-docs"),))], cal, now=NOW + timedelta(days=5))
        self.assertEqual(late["a"].urgency, "red")
        routine = annotate([step("r", 1, links=(Link("routine", "weekly-review"),))], cal, now=NOW)
        self.assertEqual(routine["r"].label, "due Dec 6, 9:00 AM")

    def test_ics_provider(self):
        cal = CalendarFileProvider(EX / "calendar.ics")
        a = annotate([step("a", 1, links=(Link("calendar", "sign-docs"),))], cal, now=NOW)["a"]
        self.assertEqual(a.label, "due Dec 9")
        b = annotate([step("b", 1, links=(Link("calendar", "review-call"),))], cal, now=NOW)["b"]
        self.assertEqual(b.label, "due Dec 3, 2:00 PM")
        self.assertEqual(b.urgency, "red")  # yesterday
        # recurring items are skipped, not guessed
        self.assertEqual(annotate([step("c", 1, links=(Link("calendar", "weekly"),))], cal, now=NOW), {})

    def test_calendar_provider_is_read_only(self):
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / "c.ics"
            copy.write_bytes((EX / "calendar.ics").read_bytes())
            before = (copy.read_bytes(), copy.stat().st_mtime_ns)
            annotate([step("a", 1, links=(Link("calendar", "sign-docs"),))], CalendarFileProvider(copy), now=NOW)
            self.assertEqual(before, (copy.read_bytes(), copy.stat().st_mtime_ns))

    def test_show_dates_writes_nothing(self):
        with TemporaryDirectory() as tmp:
            store = self._store(tmp)
            store.link("sign", "calendar", "sign-docs", by="a")
            before = (store.path.read_bytes(), store.path.stat().st_mtime_ns)
            code, out, err = run("--store", str(store.path), "--dates", str(EX / "calendar.json"), "--json", "show", "g")
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["steps"][0]["display"]["label"], "due Dec 9")
            self.assertEqual(before, (store.path.read_bytes(), store.path.stat().st_mtime_ns))


class LastOpenRequiredTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "s.json")
        s = self.store
        s.create_initiative("G", owner="Ada", owner_type="user", done="x", by="a", id="g")
        for sid in ("a", "b", "c"):
            s.add_step("g", sid.upper(), owner="Ada", owner_type="user", by="a", id=sid)

    def tearDown(self):
        self.tmp.cleanup()

    def test_done_steps_do_not_count(self):
        self.store.mark_done("a", by="a")
        self.store.demote("b", by="a")          # c is still open and required
        with self.assertRaises(ValidationError) as caught:
            self.store.demote("c", by="a")      # a is done, b optional: c is the last open one
        self.assertIn("last open required", str(caught.exception))

    def test_a_done_step_may_be_demoted_while_another_required_step_remains(self):
        self.store.mark_done("a", by="a")
        self.assertTrue(self.store.demote("a", by="a").optional)

    def test_update_and_group_follow_the_same_rule(self):
        self.store.mark_done("a", by="a")
        self.store.demote("b", by="a")
        with self.assertRaises(ValidationError):
            self.store.update("c", by="a", optional=True)
        self.store.create_initiative("H", owner="Ada", owner_type="user", done="y", by="a", id="h")
        self.store.add_step("h", "Z", owner="Ada", owner_type="user", by="a", id="z")
        with self.assertRaises(ValidationError):
            self.store.group("c", "h", by="a")

    def test_remove_follows_the_same_rule(self):
        self.store.mark_done("a", by="a")
        self.store.demote("b", by="a")
        with self.assertRaises(ValidationError):
            self.store.remove_step("c", by="a")
        self.assertIsNone(self.store.remove_step("b", by="a").parent)

    def test_cli_warns_when_the_current_waiting_step_is_demoted(self):
        self.store.set_status("a", "waiting", by="a", waiting_on="the photo archive")
        code, out, err = run("--store", str(self.store.path), "step", "demote", "a", "--by", "a")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "a")
        self.assertIn("warning", err)
        self.assertIn("waiting", err)
        self.assertIn("The move now goes to", err)

    def test_cli_does_not_warn_for_a_step_that_is_not_current(self):
        code, out, err = run("--store", str(self.store.path), "step", "demote", "c", "--by", "a")
        self.assertEqual(code, 0)
        self.assertNotIn("warning", err)

    def test_cli_refuses_the_last_open_required_step(self):
        self.store.mark_done("a", by="a")
        self.store.demote("b", by="a")
        code, out, err = run("--store", str(self.store.path), "step", "demote", "c", "--by", "a")
        self.assertEqual(code, 1)
        self.assertIn("last open required step", err)


class CliGlobalsTests(unittest.TestCase):
    def test_a_flag_value_is_never_taken_as_a_store(self):
        with TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with self.assertRaises(SystemExit):
                    run("add-record", "x", "--owner", "A", "--owner-type", "user", "--by", "--store", "s.json")
                self.assertEqual(sorted(os.listdir(tmp)), [])
            finally:
                os.chdir(cwd)

    def test_store_works_before_and_after_the_subcommand(self):
        with TemporaryDirectory() as tmp:
            one, two = str(Path(tmp) / "one.json"), str(Path(tmp) / "two.json")
            run("--store", one, "add-record", "R1", "--owner", "A", "--owner-type", "user", "--by", "A")
            run("add-record", "R2", "--owner", "A", "--owner-type", "user", "--by", "A", "--store", two)
            self.assertEqual([i.id for i in Store(one).items()], ["r1"])
            self.assertEqual([i.id for i in Store(two).items()], ["r2"])
            # a subcommand never overwrites a value given before it
            code, out, err = run("--store", one, "list")
            self.assertIn("r1", out)
            self.assertNotIn("r2", out)

    def test_json_flag_after_the_subcommand(self):
        with TemporaryDirectory() as tmp:
            code, out, err = run("--store", str(Path(tmp) / "s.json"), "add-record", "R", "--owner", "A",
                                 "--owner-type", "user", "--by", "A", "--json")
            self.assertEqual(json.loads(out)["id"], "r")


class StoreEnvTests(unittest.TestCase):
    def test_env_var_picks_the_store_and_new_store_is_announced(self):
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "env.json")
            code, out, err = run("add-record", "R", "--owner", "A", "--owner-type", "user", "--by", "A",
                                 env={"INITIATIVES_STORE": path})
            self.assertEqual(code, 0, err)
            self.assertIn("created a new store at", err)
            self.assertIn(str(Path(path).resolve()), err)
            code, out, err = run("add-record", "S", "--owner", "A", "--owner-type", "user", "--by", "A",
                                 env={"INITIATIVES_STORE": path})
            self.assertNotIn("created a new store", err)  # only the first time

    def test_a_read_of_a_missing_store_says_where_it_looked(self):
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "none.json")
            code, out, err = run("list", env={"INITIATIVES_STORE": path})
            self.assertIn("no store at", err)
            self.assertFalse(Path(path).exists())

    def test_library_store_reads_the_env_var(self):
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "lib.json")
            with patch.dict(os.environ, {"INITIATIVES_STORE": path}):
                Store().create_record("R", owner="A", owner_type="user", by="A")
            self.assertEqual(len(Store(path).items()), 1)
            env = {k: v for k, v in os.environ.items() if k != "INITIATIVES_STORE"}
            with patch.dict(os.environ, env, clear=True):
                with self.assertRaises(StoreError):
                    Store()


if __name__ == "__main__":
    unittest.main()
