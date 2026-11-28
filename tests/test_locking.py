"""Several processes can share one store. The lock covers the read and the write."""

import multiprocessing
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from initiatives import Store


WHEN = "2026-11-28T12:00:00+00:00"


def _hold(path, release):
    store = Store(path)
    with store.exclusive():
        Path(release).write_text("held", encoding="utf-8")
        while Path(release).exists():
            time.sleep(0.02)


def _wait_and_create(path, out_path):
    started = time.monotonic()
    Store(path).create_record(
        "Second record",
        owner="Ada",
        owner_type="user",
        by="Ada",
        when=WHEN,
    )
    Path(out_path).write_text(str(time.monotonic() - started), encoding="utf-8")


def _bump(path, item_id, times):
    store = Store(path)
    for _ in range(times):
        with store.exclusive():
            current = store.get(item_id)
            store.update(item_id, by="Ada", note=str(int(current.note) + 1), when=WHEN)


class LockingTests(unittest.TestCase):
    def test_a_second_process_waits_for_the_lock(self):
        context = multiprocessing.get_context("fork")
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "guide.json")
            release = str(Path(tmp) / "release")
            out = Path(tmp) / "elapsed"
            holder = context.Process(target=_hold, args=(path, release))
            holder.start()
            try:
                for _ in range(100):
                    if Path(release).exists():
                        break
                    time.sleep(0.02)
                else:
                    self.fail("the lock was never taken")
                writer = context.Process(target=_wait_and_create, args=(path, str(out)))
                writer.start()
                time.sleep(0.4)
                self.assertFalse(out.exists(), "the writer ran without the lock")
                Path(release).unlink()
                writer.join(5)
                self.assertEqual(writer.exitcode, 0)
                self.assertGreaterEqual(float(out.read_text(encoding="utf-8")), 0.3)
            finally:
                if Path(release).exists():
                    Path(release).unlink()
                holder.join(5)
                if holder.is_alive():
                    holder.terminate()

    def test_concurrent_updates_do_not_lose_writes(self):
        context = multiprocessing.get_context("fork")
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "guide.json")
            store = Store(path)
            item = store.create_record(
                "Tally",
                owner="Ada",
                owner_type="user",
                by="Ada",
                note="0",
                when=WHEN,
            )
            times = 20
            processes = [
                context.Process(target=_bump, args=(path, item.id, times))
                for _ in range(4)
            ]
            for process in processes:
                process.start()
            for process in processes:
                process.join(30)
                self.assertEqual(process.exitcode, 0)
            self.assertEqual(Store(path).get(item.id).note, str(times * 4))


if __name__ == "__main__":
    unittest.main()
