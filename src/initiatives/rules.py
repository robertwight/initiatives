"""Invariants that do not belong on a single record.

Order is the only dependency: after the first required step that is not
done, every later required step stays ``todo``. Optional steps are outside
that line. A paused or done initiative stops every clock under it.
"""

from __future__ import annotations

from collections import defaultdict

from initiatives.errors import ValidationError
from initiatives.model import Item


def current_step(steps: list[Item]) -> Item | None:
    """The first required step that is not done. That person has the move."""

    required = sorted((step for step in steps if not step.optional), key=lambda step: step.order or 0)
    for step in required:
        if step.status != "done":
            return step
    return None


def assert_step_order(steps: list[Item]) -> None:
    """Reject work that has jumped ahead of an unfinished required step."""

    required = sorted((step for step in steps if not step.optional), key=lambda step: step.order or 0)
    blocking: Item | None = None
    for step in required:
        if blocking is not None and step.status != "todo":
            raise ValidationError(
                f"order is the dependency: {blocking.name!r} is {blocking.status}, "
                f"so {step.name!r} must stay todo"
            )
        if step.status != "done":
            blocking = step


def validate_collection(items: list[Item]) -> None:
    """Check a whole store: unique ids, grouping, order, and done lines."""

    seen: set[str] = set()
    by_id: dict[str, Item] = {}
    for item in items:
        if item.id in seen:
            raise ValidationError(f"id {item.id!r} already exists")
        seen.add(item.id)
        by_id[item.id] = item

    grouped: dict[str, list[Item]] = defaultdict(list)
    for item in items:
        if item.kind != "record" or item.initiative_id is None:
            continue
        parent = by_id.get(item.initiative_id)
        if parent is None:
            raise ValidationError(f"no initiative {item.initiative_id!r}")
        if parent.kind != "initiative":
            raise ValidationError(f"{item.initiative_id!r} is not an initiative")
        grouped[item.initiative_id].append(item)

    for initiative_id, steps in grouped.items():
        orders = sorted(step.order or 0 for step in steps)
        expected = list(range(1, len(steps) + 1))
        if orders != expected:
            raise ValidationError(f"steps of {initiative_id!r} must be ordered 1..{len(steps)}")
        assert_step_order(steps)

    for item in items:
        if item.kind != "initiative" or item.status != "done":
            continue
        required = [step for step in grouped.get(item.id, []) if not step.optional]
        if not required or any(step.status != "done" for step in required):
            raise ValidationError(
                f"{item.name!r} cannot be done until every required step is done"
            )


def fill_current_since(items: list[Item], now: str) -> list[Item]:
    """Start the clock on a current ``todo`` step the first time it is saved."""

    grouped: dict[str, list[Item]] = defaultdict(list)
    parents: dict[str, Item] = {}
    for item in items:
        if item.kind == "initiative":
            parents[item.id] = item
        elif item.initiative_id:
            grouped[item.initiative_id].append(item)

    updates: dict[str, Item] = {}
    for initiative_id, parent in parents.items():
        if parent.status in ("paused", "done"):
            continue
        current = current_step(grouped.get(initiative_id, []))
        if current is not None and current.status == "todo" and current.since is None:
            updates[current.id] = _replace(current, since=now)
    if not updates:
        return items
    return [updates.get(item.id, item) for item in items]


def restart_step_clocks(items: list[Item], initiative_id: str, now: str) -> list[Item]:
    """On resume, running clocks start again so the pause does not count."""

    steps = [item for item in items if item.initiative_id == initiative_id]
    current = current_step(steps)
    current_id = current.id if current is not None else None
    restarted: dict[str, Item] = {}
    for step in steps:
        running = step.status in ("doing", "waiting", "blocked") or step.id == current_id
        if running and step.status != "done":
            restarted[step.id] = _replace(step, since=now)
    if not restarted:
        return items
    return [restarted.get(item.id, item) for item in items]


def start_close_clock(items: list[Item], initiative_id: str, now: str) -> list[Item]:
    """When the last required step finishes, the close clock starts then."""

    steps = [item for item in items if item.initiative_id == initiative_id]
    required = [step for step in steps if not step.optional]
    if not required or any(step.status != "done" for step in required):
        return items
    updated: list[Item] = []
    for item in items:
        if item.id == initiative_id:
            updated.append(_replace(item, since=now))
        else:
            updated.append(item)
    return updated


def _replace(item: Item, **changes: object) -> Item:
    from dataclasses import replace

    return replace(item, **changes)
