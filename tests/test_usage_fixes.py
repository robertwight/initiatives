"""Usage fixes, round 1: bot owners on import, a text ``show``, a confirmed
close, and temp-file cleanup for store names with glob characters."""

import json
import os
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from initiatives import Store
from initiatives.adapters.eventlog import load_eventlog, map_event
from initiatives.cli import main
from initiatives.errors import ValidationError

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "eventlog.json"
DONE = "The guide is on the site and a colleague can follow it without asking."
WHEN = "2026-11-28T12:00:00+00:00"
ROW = {
    "id": "evt-x", "date": "2026-11-01", "time": "", "event": "Outline the field guide",
    "status": "In progress", "owner": "North", "update": "", "resolved": "", "by": "North",
    "changed": "2026-11-02T16:00:00+00:00",
}


def run(*args, env=None):
    out, err = StringIO(), StringIO()
    clean = {key: value for key, value in os.environ.items() if key != "INITIATIVES_BOTS"}
    clean.update(env or {})
    with patch("sys.stdout", out), patch("sys.stderr", err), patch.dict(os.environ, clean, clear=True):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def guide(path):
    store = Store(path)
    store.create_initiative("Publish the field guide", owner="Ada", owner_type="user", done=DONE, by="Ada", when=WHEN)
    store.add_step("publish-the-field-guide", "Write the draft", owner="North", owner_type="bot", by="Ada",
                   deliverable="Field guide draft", when=WHEN)
    store.add_step("publish-the-field-guide", "Review the draft", owner="Quinn", owner_type="external", by="Ada", when=WHEN)
    store.link("review-the-draft", "key-events", "evt-review", by="Ada", when=WHEN)
    return store


class BotOwnerImportTests(unittest.TestCase):
    def test_default_is_still_user(self):
        self.assertEqual(map_event(ROW).owner_type, "user")

    def test_listed_owner_imports_as_bot_any_case(self):
        self.assertEqual(map_event(ROW, bots=["north"]).owner_type, "bot")
        self.assertEqual(map_event(dict(ROW, owner="Ada"), bots=["North"]).owner_type, "user")

    def test_one_string_is_refused(self):
        with self.assertRaises(ValidationError):
            map_event(ROW, bots="North")

    def test_load_eventlog_passes_the_list(self):
        types = {item.owner: item.owner_type for item in load_eventlog(FIXTURE, bots=["North"])}
        self.assertEqual(types["North"], "bot")
        self.assertTrue(all(kind == "user" for owner, kind in types.items() if owner != "North"))

    def test_cli_flag_file_and_env(self):
        with TemporaryDirectory() as tmp:
            lines = Path(tmp) / "bots.txt"
            lines.write_text("# bots\nNorth\n\n", encoding="utf-8")
            listed = Path(tmp) / "bots.json"
            listed.write_text(json.dumps(["North"]), encoding="utf-8")
            cases = [
                (["--bot", "North"], None),
                (["--bots-file", str(lines)], None),
                (["--bots-file", str(listed)], None),
                ([], {"INITIATIVES_BOTS": "Someone, North"}),
            ]
            for number, (flags, env) in enumerate(cases):
                store = Path(tmp) / f"s{number}.json"
                code, out, err = run("--store", str(store), "import-eventlog", str(FIXTURE), *flags, env=env)
                self.assertEqual(code, 0, err)
                owners = {item.owner: item.owner_type for item in Store(store).items()}
                self.assertEqual(owners["North"], "bot", flags or env)
                self.assertEqual(owners["Ada"], "user")

    def test_cli_without_a_list_keeps_user(self):
        with TemporaryDirectory() as tmp:
            store = Path(tmp) / "s.json"
            code, out, err = run("--store", str(store), "import-eventlog", str(FIXTURE))
            self.assertEqual(code, 0, err)
            self.assertTrue(all(item.owner_type == "user" for item in Store(store).items()))

    def test_bad_bots_file_is_a_clear_error(self):
        with TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bots.json"
            bad.write_text('["North", 3]', encoding="utf-8")
            code, out, err = run("--store", str(Path(tmp) / "s.json"), "import-eventlog", str(FIXTURE),
                                 "--bots-file", str(bad))
            self.assertEqual(code, 1)
            self.assertIn("JSON list of names", err)


class ShowTextTests(unittest.TestCase):
    def test_text_is_the_default(self):
        with TemporaryDirectory() as tmp:
            store = guide(Path(tmp) / "g.json")
            store.set_status("write-the-draft", "waiting", by="North", waiting_on="figure sources", when=WHEN)
            code, out, err = run("--store", str(store.path), "--context", str(FIXTURE), "show", "publish-the-field-guide")
            self.assertEqual(code, 0, err)
            with self.assertRaises(json.JSONDecodeError):
                json.loads(out)
            self.assertIn("Publish the field guide  (publish-the-field-guide, doing)", out)
            self.assertIn(f"Done when: {DONE}", out)
            self.assertIn("1. Write the draft  (write-the-draft) waiting, North", out)
            self.assertIn("Waiting on: figure sources", out)
            self.assertIn("Deliverable: Field guide draft", out)
            self.assertIn("Context: key-events evt-review, 2026-11-05, Review the draft", out)

    def test_json_keeps_the_record(self):
        with TemporaryDirectory() as tmp:
            store = guide(Path(tmp) / "g.json")
            code, out, err = run("--store", str(store.path), "show", "publish-the-field-guide", "--json")
            self.assertEqual(code, 0, err)
            body = json.loads(out)
            self.assertEqual([step["id"] for step in body["steps"]], ["write-the-draft", "review-the-draft"])

    def test_a_free_record_shows_as_text(self):
        with TemporaryDirectory() as tmp:
            store = Path(tmp) / "s.json"
            run("--store", str(store), "import-eventlog", str(FIXTURE))
            code, out, err = run("--store", str(store), "show", "evt-outline")
            self.assertEqual(code, 0, err)
            self.assertTrue(out.startswith("Outline the field guide  (evt-outline, done)"))
            self.assertIn("Done on: ", out)
            self.assertNotIn("Steps:", out)


class ConfirmedCloseTests(unittest.TestCase):
    def finished(self, tmp):
        store = guide(Path(tmp) / "g.json")
        store.mark_done("write-the-draft", by="North", when=WHEN)
        store.mark_done("review-the-draft", by="Quinn", when=WHEN)
        return store

    def test_done_refuses_without_confirmation(self):
        with TemporaryDirectory() as tmp:
            store = self.finished(tmp)
            for command in (["done", "publish-the-field-guide"], ["status", "publish-the-field-guide", "done"]):
                code, out, err = run("--store", str(store.path), *command, "--by", "North")
                self.assertEqual(code, 1)
                self.assertIn("--confirmed-by", err)
                self.assertIn("not closed", err)
                self.assertEqual(store.get("publish-the-field-guide").status, "doing")

    def test_done_with_confirmation_closes_and_records_who(self):
        with TemporaryDirectory() as tmp:
            store = self.finished(tmp)
            code, out, err = run("--store", str(store.path), "done", "publish-the-field-guide", "--by", "North",
                                 "--note", "The guide is on the site.", "--confirmed-by", "Ada")
            self.assertEqual(code, 0, err)
            closed = store.get("publish-the-field-guide")
            self.assertEqual(closed.status, "done")
            self.assertEqual(closed.note, "The guide is on the site.; close confirmed by Ada")

    def test_status_with_confirmation_closes(self):
        with TemporaryDirectory() as tmp:
            store = self.finished(tmp)
            code, out, err = run("--store", str(store.path), "status", "publish-the-field-guide", "done",
                                 "--by", "North", "--confirmed-by", "Ada")
            self.assertEqual(code, 0, err)
            self.assertEqual(store.get("publish-the-field-guide").status, "done")
            self.assertIn("close confirmed by Ada", store.get("publish-the-field-guide").note)

    def test_blank_confirmation_is_refused(self):
        with TemporaryDirectory() as tmp:
            store = self.finished(tmp)
            code, out, err = run("--store", str(store.path), "done", "publish-the-field-guide", "--by", "North",
                                 "--confirmed-by", "  ")
            self.assertEqual(code, 1)
            self.assertEqual(store.get("publish-the-field-guide").status, "doing")

    def test_steps_and_records_need_no_confirmation(self):
        with TemporaryDirectory() as tmp:
            store = guide(Path(tmp) / "g.json")
            code, out, err = run("--store", str(store.path), "done", "write-the-draft", "--by", "North")
            self.assertEqual(code, 0, err)
            self.assertEqual(store.get("write-the-draft").status, "done")


class TempFileNameTests(unittest.TestCase):
    def test_glob_characters_in_the_store_name(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            orphan = folder / ".guide[1].json.999.1.tmp"
            orphan.write_text("{}", encoding="utf-8")
            other = folder / ".guide1.json.999.1.tmp"
            other.write_text("{}", encoding="utf-8")
            store = Store(folder / "guide[1].json")
            store.create_initiative("Publish the field guide", owner="Ada", owner_type="user", done=DONE,
                                    by="Ada", when=WHEN)
            self.assertFalse(orphan.exists())
            self.assertTrue(other.exists())
            self.assertEqual(len(store.items()), 1)


if __name__ == "__main__":
    unittest.main()
