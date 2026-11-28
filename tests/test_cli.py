"""The command line does the same work as the library."""

import json
import stat
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from initiatives.cli import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "eventlog.json"
DONE = "The guide is on the site and a colleague can follow it without asking."


class CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.store = str(Path(self._tmp.name) / "guide.json")

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        stdout = StringIO()
        stderr = StringIO()
        with patch("sys.stdout", stdout), patch("sys.stderr", stderr):
            code = main(["--store", self.store, *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_quickstart_flow(self):
        code, out, err = self.run_cli(
            "create-initiative",
            "Publish the field guide",
            "--owner",
            "Ada",
            "--owner-type",
            "user",
            "--done-line",
            DONE,
            "--by",
            "Ada",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "publish-the-field-guide")

        code, out, err = self.run_cli(
            "add-step",
            "publish-the-field-guide",
            "Write the draft",
            "--owner",
            "Ada",
            "--owner-type",
            "user",
            "--deliverable",
            "Field guide",
            "--by",
            "Ada",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "write-the-draft")

        code, out, err = self.run_cli(
            "add-record",
            "Collect figure sources",
            "--owner",
            "Quinn",
            "--owner-type",
            "external",
            "--status",
            "doing",
            "--by",
            "Ada",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "collect-figure-sources")

        code, out, err = self.run_cli(
            "group",
            "collect-figure-sources",
            "--initiative",
            "publish-the-field-guide",
            "--order",
            "1",
            "--by",
            "Ada",
        )
        self.assertEqual(code, 0, err)

        code, out, err = self.run_cli(
            "waiting",
            "collect-figure-sources",
            "--on",
            "the photo archive",
            "--by",
            "Quinn",
        )
        self.assertEqual(code, 0, err)

        code, out, err = self.run_cli("move")
        self.assertEqual(code, 0, err)
        self.assertIn("Quinn's move", out)
        self.assertIn("waiting on the photo archive", out)

        code, out, err = self.run_cli("done", "collect-figure-sources", "--by", "Quinn")
        self.assertEqual(code, 0, err)

        code, out, err = self.run_cli("move", "--json")
        self.assertEqual(code, 0, err)
        moves = json.loads(out)
        self.assertEqual(moves[0]["whose"], "Ada")
        self.assertEqual(moves[0]["step_name"], "Write the draft")

        code, out, err = self.run_cli("list")
        self.assertEqual(code, 0, err)
        self.assertIn("publish-the-field-guide", out)
        self.assertIn("Write the draft", out)

        code, out, err = self.run_cli(
            "add-step",
            "publish-the-field-guide",
            "Publish it",
            "--owner",
            "Ada",
            "--owner-type",
            "user",
            "--by",
            "Ada",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "publish-it")
        code, out, err = self.run_cli("done", "publish-it", "--by", "Ada")
        self.assertEqual(code, 1)
        self.assertIn("order is the dependency", err)

    def test_import_eventlog(self):
        source = Path(self._tmp.name) / "events.json"
        source.write_bytes(FIXTURE.read_bytes())
        source.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        before = source.read_bytes()
        code, out, err = self.run_cli("import-eventlog", str(source))
        self.assertEqual(code, 0, err)
        self.assertIn("evt-review", out)
        self.assertEqual(source.read_bytes(), before)
        code, out, err = self.run_cli("show", "evt-review")
        self.assertEqual(code, 0, err)
        shown = json.loads(out)
        self.assertEqual(shown["owner"], "Quinn")
        self.assertEqual(shown["status"], "waiting")
        self.assertEqual(shown["waiting_on"], "Quinn")
        self.assertFalse(shown["unverified"])


if __name__ == "__main__":
    unittest.main()
