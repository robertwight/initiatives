"""Concurrency and crash safety, from the Nov 28 review."""

import errno
import json
import multiprocessing
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from initiatives import Store
from initiatives.errors import StoreError

WORKERS, OPS = 6, 12


def _worker(path, w):
    store = Store(path)
    mine = []
    for i in range(OPS):
        steps = [s for s in store.items() if s.parent == "init"]
        kind = i % 3
        kw = {"after": steps[0].id} if kind == 0 else {"before": steps[-1].id} if kind == 1 else {"order": 1}
        added = store.add_step("init", f"w{w} s{i}", owner="A", owner_type="user", by=f"w{w}",
                               optional=bool(i % 2), **kw)
        mine.append(added.id)
        store.add_note(f"rec{w}", f"w{w} n{i}", by=f"w{w}")
        store.demote(mine[0], by=f"w{w}") if not store.get(mine[0]).optional and i == 5 else None
        json.loads(Path(path).read_text(encoding="utf-8"))  # never torn


class IntegrityTests(unittest.TestCase):
    def test_parallel_writers_lose_nothing(self):
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "s.json")
            store = Store(path)
            store.create_initiative("I", owner="A", owner_type="user", done="x", by="s", id="init")
            store.add_step("init", "Anchor", owner="A", owner_type="user", by="s", id="anchor")
            for w in range(WORKERS):
                store.create_record(f"Rec {w}", owner="A", owner_type="user", by="s", id=f"rec{w}")
            ctx = multiprocessing.get_context("fork")
            procs = [ctx.Process(target=_worker, args=(path, w)) for w in range(WORKERS)]
            [p.start() for p in procs]
            [p.join() for p in procs]
            self.assertTrue(all(p.exitcode == 0 for p in procs))
            items = Store(path).items()
            steps = sorted((i for i in items if i.parent == "init"), key=lambda i: i.order)
            self.assertEqual(len(steps), 1 + WORKERS * OPS)
            self.assertEqual([s.order for s in steps], list(range(1, len(steps) + 1)))
            self.assertEqual(len({i.id for i in items}), len(items))
            self.assertEqual(sum(len(i.notes) for i in items if i.id.startswith("rec")), WORKERS * OPS)

    def _store(self, tmp):
        store = Store(Path(tmp) / "s.json")
        store.create_initiative("I", owner="A", owner_type="user", done="x", by="s", id="i")
        store.add_step("i", "One", owner="A", owner_type="user", by="s", id="one")
        return store

    def test_an_interrupt_mid_write_keeps_the_old_file(self):
        with TemporaryDirectory() as tmp:
            store = self._store(tmp)
            before = store.path.read_bytes()

            def partial(obj, fp, **kw):
                fp.write('{"version": 1, "items": [{"id": "trunc')
                raise KeyboardInterrupt

            with patch("initiatives.store.json.dump", partial):
                with self.assertRaises(KeyboardInterrupt):
                    store.add_note("one", "lost", by="x")
            self.assertEqual(store.path.read_bytes(), before)
            self.assertEqual([p.name for p in Path(tmp).glob(".*.tmp")], [])

    def test_disk_full_keeps_the_old_file_and_raises_store_error(self):
        with TemporaryDirectory() as tmp:
            store = self._store(tmp)
            before = store.path.read_bytes()

            def full(fd):
                raise OSError(errno.ENOSPC, "No space left on device")

            with patch("initiatives.store.os.fsync", full):
                with self.assertRaises(StoreError):
                    store.add_note("one", "lost", by="x")
            self.assertEqual(store.path.read_bytes(), before)
            self.assertEqual([p.name for p in Path(tmp).glob(".*.tmp")], [])


if __name__ == "__main__":
    unittest.main()
