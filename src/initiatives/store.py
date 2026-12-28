"""JSON store with an exclusive file lock and atomic replace.

Several processes can share one file. A mutation holds the lock across the
read and the write, so two bots cannot drop each other's change. The lock is
POSIX ``flock`` and is released if the process exits.
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Iterator

try:
    import fcntl
except ImportError as exc:  # pragma: no cover - the library targets Linux
    raise ImportError("initiatives file locking needs POSIX fcntl (Linux)") from exc

from initiatives.errors import NotFoundError, StoreError, ValidationError
from initiatives.model import FIELD_NAMES, Item, Link, Move, slugify
from initiatives.query import OwnerHook, whose_moves
from initiatives.rules import (
    fill_current_since,
    restart_step_clocks,
    start_close_clock,
    validate_collection,
)
from initiatives.timeutil import as_timestamp

_VERSION = 1


class Store:
    """One initiatives file. Methods return the record they just wrote."""

    def __init__(self, path: str | Path | None = None) -> None:
        if path is None:
            path = os.environ.get("INITIATIVES_STORE")
            if not path:
                raise StoreError("no store path: pass one or set INITIATIVES_STORE")
        # Resolve ~ and symlinks once, so every caller locks and replaces the
        # same real file. Replacing a symlink would split the store in two.
        self.path = Path(path).expanduser().resolve()
        self.lock_path = Path(str(self.path) + ".lock")
        self._local = threading.local()

    def create_initiative(
        self,
        name: str,
        *,
        owner: str,
        owner_type: str,
        done: str,
        by: str,
        status: str = "doing",
        waiting_on: str | None = None,
        note: str = "",
        started_by: str = "user",
        request: str = "",
        stale_days: tuple[int, int] = (14, 30),
        id: str | None = None,
        when: datetime | str | None = None,
    ) -> Item:
        """Open an initiative. It does not close itself when the steps finish."""

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = Item(
                id=_allocate(items, name, id),
                kind="initiative",
                name=name,
                owner=owner,
                owner_type=owner_type,
                status=status,
                note=note,
                by=by,
                changed=now,
                done_on=now if status == "done" else None,
                waiting_on=waiting_on,
                since=now,
                done=done,
                started_by=started_by,
                request=request,
                stale_days=stale_days,
            )
            saved = self._commit(items + [item], now)
            return _must(saved, item.id)

    def create_record(
        self,
        name: str,
        *,
        owner: str,
        owner_type: str,
        by: str,
        status: str = "todo",
        waiting_on: str | None = None,
        note: str = "",
        deliverable: str | None = None,
        optional: bool = False,
        unverified: bool = False,
        id: str | None = None,
        when: datetime | str | None = None,
    ) -> Item:
        """Capture a free-range record. Group it under an initiative later."""

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = Item(
                id=_allocate(items, name, id),
                kind="record",
                name=name,
                owner=owner,
                owner_type=owner_type,
                status=status,
                note=note,
                by=by,
                changed=now,
                done_on=now if status == "done" else None,
                unverified=unverified,
                waiting_on=waiting_on,
                since=None if status == "todo" else now,
                optional=optional,
                deliverable=deliverable,
            )
            saved = self._commit(items + [item], now)
            return _must(saved, item.id)

    def add_step(
        self,
        initiative_id: str,
        name: str,
        *,
        owner: str,
        owner_type: str,
        by: str,
        deliverable: str | None = None,
        optional: bool = False,
        note: str = "",
        order: int | None = None,
        after: str | None = None,
        before: str | None = None,
        id: str | None = None,
        when: datetime | str | None = None,
    ) -> Item:
        """Append a ``todo`` step, or insert it at ``order``, ``after``, or ``before``.

        ``order`` is 1-based. ``after`` and ``before`` name a sibling step.
        Orders are renumbered. Whose-move follows the new order.
        """

        if sum(value is not None for value in (order, after, before)) > 1:
            raise ValidationError("pass one of order, after, or before")
        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            _initiative(items, initiative_id)
            if after is not None or before is not None:
                order = _anchor_order(items, initiative_id, after=after, before=before)
            step = Item(
                id=_allocate(items, name, id),
                kind="record",
                name=name,
                owner=owner,
                owner_type=owner_type,
                status="todo",
                note=note,
                by=by,
                changed=now,
                optional=optional,
                deliverable=deliverable,
            )
            placed = _place(items + [step], step.id, initiative_id, order, by, now)
            saved = self._commit(placed, now)
            return _must(saved, step.id)

    def promote(self, record_id: str, *, by: str, when: datetime | str | None = None) -> Item:
        """Make an optional step required. ``by`` and ``changed`` are recorded."""

        return self._set_optional(record_id, False, by=by, when=when)

    def demote(self, record_id: str, *, by: str, when: datetime | str | None = None) -> Item:
        """Make a required step optional, unless it is the only required step."""

        return self._set_optional(record_id, True, by=by, when=when)

    def _set_optional(
        self,
        record_id: str,
        optional: bool,
        *,
        by: str,
        when: datetime | str | None,
    ) -> Item:
        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = _must(items, record_id)
            if item.kind != "record":
                raise ValidationError("optional belongs on a step")
            if optional and not item.optional:
                _check_demote(items, item)
            updated = replace(item, optional=optional, by=by, changed=now)
            saved = self._commit(_swap(items, updated), now)
            return _must(saved, record_id)

    def group(
        self,
        record_id: str,
        initiative_id: str,
        *,
        by: str,
        order: int | None = None,
        when: datetime | str | None = None,
    ) -> Item:
        """Group a record under an initiative, including one already in progress.

        ``order`` is 1-based. Omit it to append. A record that is already
        past ``todo`` can only join at or before the first unfinished
        required step.
        """

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            _initiative(items, initiative_id)
            record = _must(items, record_id)
            if record.kind != "record":
                raise ValidationError("an initiative cannot be grouped under another initiative")
            previous = record.parent
            if previous and previous != initiative_id and not record.optional:
                _check_demote(items, record)
            placed = _place(items, record_id, initiative_id, order, by, now)
            saved = self._commit(placed, now)
            return _must(saved, record_id)

    def remove_step(self, record_id: str, *, by: str, when: datetime | str | None = None) -> Item:
        """Take a step off its initiative. The record stays; there is no dropped status.

        A done step stays in the plan. The last open required step stays too.
        """

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            record = _must(items, record_id)
            if record.kind != "record" or record.parent is None:
                raise ValidationError("remove takes a step off its initiative")
            if record.status == "done":
                raise ValidationError("a done step stays in the plan")
            if not record.optional:
                _check_demote(items, record)
            parent = record.parent
            detached = replace(record, parent=None, order=None, by=by, changed=now)
            items = _resequence(_swap(items, detached), parent)
            saved = self._commit(items, now)
            return _must(saved, record_id)

    def set_status(
        self,
        item_id: str,
        status: str,
        *,
        by: str,
        waiting_on: str | None = None,
        note: str | None = None,
        when: datetime | str | None = None,
    ) -> Item:
        """Change status. ``waiting`` needs one phrase. Any other status clears it.

        Resuming a paused initiative restarts the clocks, so the pause itself
        does not count as time stuck.
        """

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = _must(items, item_id)
            if status != "waiting" and waiting_on is not None:
                raise ValidationError("waiting_on is only set when status is waiting")
            if item.kind == "initiative" and status == "done" and item.status != "done":
                _assert_can_close(items, item)
            new_waiting = waiting_on if status == "waiting" else None
            unchanged = status == item.status and new_waiting == item.waiting_on
            updated = replace(
                item,
                status=status,
                waiting_on=new_waiting,
                done_on=(item.done_on or now) if status == "done" else None,
                since=item.since if unchanged and item.since else now,
                by=by,
                changed=now,
                note=item.note if note is None else note,
            )
            items = _swap(items, updated)
            if item.kind == "initiative" and item.status == "paused" and status not in ("paused", "done"):
                items = restart_step_clocks(items, item.id, now)
            if updated.kind == "record" and updated.parent and status == "done":
                items = start_close_clock(items, updated.parent, now)
            saved = self._commit(items, now)
            return _must(saved, item_id)

    def mark_done(
        self,
        item_id: str,
        *,
        by: str,
        note: str | None = None,
        when: datetime | str | None = None,
    ) -> Item:
        """Mark an item done. On a step, that asserts its deliverable exists.

        The deliverable is the name of the thing, not a file. An initiative
        stays open until someone marks the initiative itself done, and only
        once every required step is already done.
        """

        return self.set_status(item_id, "done", by=by, note=note, when=when)

    def add_note(self, item_id: str, text: str, *, by: str, when: datetime | str | None = None) -> Item:
        """Append one sentence to ``notes``. Notes are not sub-steps."""

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = _must(items, item_id)
            updated = replace(item, notes=item.notes + (text,), note=text, by=by, changed=now)
            saved = self._commit(_swap(items, updated), now)
            return _must(saved, item_id)

    def update(self, item_id: str, *, by: str, when: datetime | str | None = None, **fields: object) -> Item:
        """Change name, owner, note, deliverable, or thresholds. Not status.

        Passing a new owner replaces the old one. An item has one owner.
        """

        allowed = {
            "name",
            "owner",
            "owner_type",
            "note",
            "deliverable",
            "optional",
            "done",
            "started_by",
            "request",
            "stale_days",
            "unverified",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValidationError(f"cannot update {', '.join(sorted(unknown))}")
        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = _must(items, item_id)
            changes = {key: value for key, value in fields.items() if value is not None}
            if changes.get("optional") is True and not item.optional:
                _check_demote(items, item)
            changes["by"] = by
            changes["changed"] = now
            updated = replace(item, **changes)
            saved = self._commit(_swap(items, updated), now)
            return _must(saved, item_id)

    def link(
        self,
        item_id: str,
        source: str,
        ref: str,
        *,
        by: str,
        remove: bool = False,
        when: datetime | str | None = None,
    ) -> Item:
        """Add or remove one ``{source, ref}`` link. No date is stored."""

        now = as_timestamp(when)
        with self._hold(True):
            items = self._read()
            item = _must(items, item_id)
            target = Link(source=source.strip(), ref=ref.strip())
            if remove:
                links = tuple(link for link in item.links if link != target)
            elif target in item.links:
                links = item.links
            else:
                links = item.links + (target,)
            updated = replace(item, links=links, by=by, changed=now)
            saved = self._commit(_swap(items, updated), now)
            return _must(saved, item_id)

    def verify(self, item_id: str, *, by: str, when: datetime | str | None = None) -> Item:
        """Clear the unverified flag. The host decides what 'checked' means."""

        return self.update(item_id, by=by, when=when, unverified=False)

    def insert_many(self, new_items: list[Item]) -> list[Item]:
        """Insert already-built records in one write. Ids that exist are refused.

        Used by adapters. Nothing is written if any row is illegal.
        """

        with self._hold(True):
            items = self._read()
            taken = {item.id for item in items}
            clean: list[Item] = []
            for item in new_items:
                if not isinstance(item, Item):
                    raise ValidationError("insert_many takes items")
                if item.id in taken:
                    raise ValidationError(f"id {item.id!r} already exists")
                taken.add(item.id)
                clean.append(item)
            self._commit(items + clean, as_timestamp(None))
            return clean

    def get(self, item_id: str) -> Item:
        with self._hold(False):
            return _must(self._read(), item_id)

    def items(self) -> list[Item]:
        """Every record, in store order. This is the fast path for a query."""

        with self._hold(False):
            return self._read()

    def whose_move(
        self,
        *,
        now: datetime | str | None = None,
        viewer: str | None = None,
        hook: OwnerHook | None = None,
    ) -> list[Move]:
        """Whose move it is. The hook, when passed, runs on a snapshot."""

        with self._hold(False):
            items = self._read()
        return whose_moves(items, now=now, viewer=viewer, hook=hook)

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """Hold the lock across several calls. Same-thread calls re-enter it.

        Do not take this from inside a privacy hook.
        """

        with self._hold(True):
            yield

    @contextmanager
    def _hold(self, exclusive: bool) -> Iterator[None]:
        depth = getattr(self._local, "depth", 0)
        if depth:
            self._local.depth = depth + 1
            try:
                yield
            finally:
                self._local.depth = depth
            return

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            self._local.depth = 1
            try:
                yield
            finally:
                self._local.depth = 0
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _read(self) -> list[Item]:
        self._local.extras = ({}, {})
        if not self.path.exists():
            return []
        if self.path.is_dir():
            raise StoreError(f"{self.path} is a directory")
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except json.JSONDecodeError as exc:
            raise StoreError(f"{self.path} is not valid JSON") from exc
        except OSError as exc:
            raise StoreError(str(exc)) from exc
        if not isinstance(raw, dict) or raw.get("version") != _VERSION or not isinstance(raw.get("items"), list):
            raise StoreError(f"{self.path} is not an initiatives store (version 1)")
        known = set(FIELD_NAMES)
        top = {key: value for key, value in raw.items() if key not in ("version", "items")}
        per_item = {}
        for row in raw["items"]:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                unknown = {key: value for key, value in row.items() if key not in known}
                if unknown:
                    per_item[row["id"]] = unknown
        # Unknown keys are kept and written back, so an older library never
        # drops a newer field on rewrite.
        self._local.extras = (top, per_item)
        try:
            items = [Item.from_dict(row) for row in raw["items"]]
        except (ValidationError, NotFoundError) as exc:
            raise StoreError(f"{self.path}: {exc}") from exc
        try:
            validate_collection(items)
        except (ValidationError, NotFoundError) as exc:
            raise StoreError(f"{self.path}: {exc}") from exc
        return items

    def _commit(self, items: list[Item], now: str) -> list[Item]:
        items = fill_current_since(items, now)
        validate_collection(items)
        self._write(items)
        return items

    def _write(self, items: list[Item]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        extras = getattr(self._local, "extras", None) or ({}, {})
        top, per_item = extras
        rows = []
        for item in items:
            body = item.to_dict()
            for key, value in per_item.get(item.id, {}).items():
                body.setdefault(key, value)
            rows.append(body)
        payload = {**top, "version": _VERSION, "items": rows}
        # Only the lock holder writes, so any temp file still here is an orphan
        # from a killed writer.
        # Match by prefix and suffix, not glob, so a store name with glob
        # characters ("guide[1].json") still finds its own orphans and
        # never matches another store's.
        prefix = f".{self.path.name}."
        for orphan in self.path.parent.iterdir():
            if not (orphan.name.startswith(prefix) and orphan.name.endswith(".tmp")):
                continue
            try:
                orphan.unlink()
            except OSError:
                pass
        temporary = self.path.with_name(
            f".{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            mode = self.path.stat().st_mode & 0o7777 if self.path.exists() else None
            with temporary.open("w", encoding="utf-8") as handle:
                if mode is not None:
                    os.fchmod(handle.fileno(), mode)
                json.dump(payload, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError as exc:
            raise StoreError(str(exc)) from exc
        finally:
            if temporary.exists():
                temporary.unlink()


def _assert_can_close(items: list[Item], initiative: Item) -> None:
    """Refuse to close an initiative while a required step is still open.

    Optional steps do not block the close. An initiative with no required
    step is not ready either: whose-move still says ``no steps yet``.
    """

    required = [
        step
        for step in items
        if step.kind == "record" and step.parent == initiative.id and not step.optional
    ]
    if not required or any(step.status != "done" for step in required):
        raise ValidationError(
            f"{initiative.name!r} cannot be done until every required step is done"
        )


def _check_demote(items: list[Item], item: Item) -> None:
    """The last open required step cannot be made optional. Done steps don't count.

    Making the only open required step optional would let the initiative
    close with that work still open. A done step may be demoted while some
    other required step remains.
    """

    if item.parent is None:
        return
    others = [
        step
        for step in items
        if step.parent == item.parent and not step.optional and step.id != item.id
    ]
    if item.status != "done":
        others = [step for step in others if step.status != "done"]
        if not others:
            raise ValidationError("an initiative keeps its last open required step")
    elif not others:
        raise ValidationError("an initiative keeps its last required step")


def _allocate(items: list[Item], name: str, explicit: str | None) -> str:
    taken = {item.id for item in items}
    if explicit is not None:
        if explicit in taken:
            raise ValidationError(f"id {explicit!r} already exists")
        return explicit
    return slugify(name, taken)


def _must(items: list[Item], item_id: str) -> Item:
    for item in items:
        if item.id == item_id:
            return item
    raise NotFoundError(f"no item {item_id!r}")


def _anchor_order(
    items: list[Item],
    initiative_id: str,
    *,
    after: str | None,
    before: str | None,
) -> int:
    anchor_id = after if after is not None else before
    anchor = _must(items, anchor_id or "")
    if anchor.parent != initiative_id:
        raise ValidationError(f"{anchor.id!r} is not a step of {initiative_id!r}")
    if anchor.order is None:
        raise ValidationError(f"{anchor.id!r} has no order")
    if after is not None:
        return anchor.order + 1
    return anchor.order


def _initiative(items: list[Item], initiative_id: str) -> Item:
    item = _must(items, initiative_id)
    if item.kind != "initiative":
        raise ValidationError(f"{initiative_id!r} is not an initiative")
    return item


def _swap(items: list[Item], updated: Item) -> list[Item]:
    return [updated if item.id == updated.id else item for item in items]


def _place(
    items: list[Item],
    record_id: str,
    initiative_id: str,
    order: int | None,
    by: str,
    now: str,
) -> list[Item]:
    record = _must(items, record_id)
    previous = record.parent
    siblings = [
        item
        for item in items
        if item.kind == "record" and item.parent == initiative_id and item.id != record_id
    ]
    siblings.sort(key=lambda item: (item.order or 0, item.id))
    if order is None:
        index = len(siblings)
    else:
        if type(order) is not int or order < 1 or order > len(siblings) + 1:
            raise ValidationError(f"order must be from 1 to {len(siblings) + 1}")
        index = order - 1
    siblings.insert(index, record)

    placed: dict[str, Item] = {}
    for position, step in enumerate(siblings, start=1):
        if step.id == record_id:
            placed[step.id] = replace(
                step,
                parent=initiative_id,
                order=position,
                by=by,
                changed=now,
            )
        elif step.order != position:
            placed[step.id] = replace(step, order=position)

    if previous and previous != initiative_id:
        left = [
            item
            for item in items
            if item.kind == "record" and item.parent == previous and item.id != record_id
        ]
        left.sort(key=lambda item: (item.order or 0, item.id))
        for position, step in enumerate(left, start=1):
            if step.order != position:
                placed[step.id] = replace(step, order=position)

    return [placed.get(item.id, item) for item in items]


def _resequence(items: list[Item], initiative_id: str) -> list[Item]:
    siblings = [item for item in items if item.kind == "record" and item.parent == initiative_id]
    siblings.sort(key=lambda item: (item.order or 0, item.id))
    placed: dict[str, Item] = {}
    for position, step in enumerate(siblings, start=1):
        if step.order != position:
            placed[step.id] = replace(step, order=position)
    return [placed.get(item.id, item) for item in items]
