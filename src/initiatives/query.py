"""Whose move it is, and how long that clock has been running.

Staleness defaults are 14 days (slowing) and 30 days (stuck). An initiative
can set its own pair. A paused or done initiative stops every clock under it.
``blocked`` still ages: it is a status, not a kind of staleness.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from initiatives.errors import ValidationError
from initiatives.hooks import OwnerHook
from initiatives.model import Item, Move
from initiatives.rules import current_step
from initiatives.timeutil import as_timestamp, parse

DEFAULT_SLOWING_DAYS = 14
DEFAULT_STUCK_DAYS = 30


def whose_moves(
    items: list[Item],
    *,
    now: datetime | str | None = None,
    viewer: str | None = None,
    hook: OwnerHook | None = None,
) -> list[Move]:
    """List open moves in store order. Done initiatives are omitted."""

    moment = parse(as_timestamp(now))
    visible = apply_visibility(items, viewer, hook)
    by_id = {item.id: item for item in visible}
    grouped: dict[str, list[Item]] = defaultdict(list)
    free: list[Item] = []
    for item in visible:
        if item.kind == "record" and item.initiative_id and item.initiative_id in by_id:
            grouped[item.initiative_id].append(item)
        elif item.kind == "record" and item.initiative_id is None:
            free.append(item)

    moves: list[Move] = []
    for item in visible:
        if item.kind != "initiative" or item.status == "done":
            continue
        steps = sorted(grouped.get(item.id, []), key=lambda step: step.order or 0)
        moves.append(_initiative_move(item, steps, moment))
    for item in free:
        if item.status == "done":
            continue
        moves.append(_free_move(item, moment))
    return moves


def format_move(move: Move) -> str:
    """One readable line. Fresh clocks stay quiet; slowing and stuck show up."""

    title = move.initiative_name or move.step_name or "item"
    parts = [f"{move.whose}'s move"]
    if move.step_name and move.initiative_name:
        parts.append(move.step_name)
    if move.status == "waiting" and move.waiting_on:
        parts.append(f"waiting on {move.waiting_on}")
    elif move.status == "blocked":
        parts.append("blocked")
    elif move.status == "paused" or move.reason == "paused":
        parts.append("paused")
    if move.reason == "confirm close":
        parts.append("confirm the close")
    elif move.reason == "no steps yet":
        parts.append("no steps yet")
    elif move.reason == "free-range":
        parts.append("free-range")
    if move.staleness in ("slowing", "stuck") and move.age_days is not None:
        parts.append(f"{move.staleness}, {move.age_days} days")
    return f"{title}: " + ", ".join(parts)


def apply_visibility(
    items: list[Item],
    viewer: str | None,
    hook: OwnerHook | None,
) -> list[Item]:
    """Drop items a hook refuses. Hiding one step hides its initiative."""

    if hook is None:
        return list(items)
    if not isinstance(viewer, str) or not viewer.strip():
        raise ValidationError("a privacy hook needs a viewer")
    viewer = viewer.strip()
    hidden: set[str] = set()
    allowed: dict[str, bool] = {}
    for item in items:
        decision = hook.visible(item, viewer)
        if type(decision) is not bool:
            raise ValidationError("a privacy hook must return true or false")
        allowed[item.id] = decision
        if not decision:
            hidden.add(item.id)
            if item.initiative_id:
                hidden.add(item.initiative_id)
    return [
        item
        for item in items
        if allowed[item.id]
        and item.id not in hidden
        and (item.initiative_id is None or item.initiative_id not in hidden)
    ]


def age_days(since: str, now: datetime) -> int:
    """Whole days from ``since`` to ``now``. A future clock reads as zero."""

    elapsed = (now - parse(since)).total_seconds()
    if elapsed < 0:
        return 0
    return int(elapsed // 86400)


def _initiative_move(initiative: Item, steps: list[Item], now: datetime) -> Move:
    current = current_step(steps)
    slowing, stuck = _thresholds(initiative)
    if initiative.status == "paused":
        return _move(
            whose=initiative.owner,
            owner_type=initiative.owner_type,
            initiative=initiative,
            step=current,
            status="paused",
            waiting_on=None,
            since=initiative.since,
            reason="paused",
            staleness=None,
            days=None,
        )
    if initiative.status in ("waiting", "blocked"):
        label, days = _aging(initiative.since, slowing, stuck, now, running=True)
        return _move(
            whose=initiative.owner,
            owner_type=initiative.owner_type,
            initiative=initiative,
            step=current,
            status=initiative.status,
            waiting_on=initiative.waiting_on if initiative.status == "waiting" else None,
            since=initiative.since,
            reason=initiative.status,
            staleness=label,
            days=days,
        )

    if current is None:
        required = [step for step in steps if not step.optional]
        reason = "confirm close" if required else "no steps yet"
        label, days = _aging(
            initiative.since,
            slowing,
            stuck,
            now,
            running=initiative.status in ("todo", "doing"),
        )
        return _move(
            whose=initiative.owner,
            owner_type=initiative.owner_type,
            initiative=initiative,
            step=None,
            status=initiative.status,
            waiting_on=None,
            since=initiative.since,
            reason=reason,
            staleness=label,
            days=days,
        )

    running = _step_clock(current, initiative, is_current=True)
    label, days = _aging(current.since, slowing, stuck, now, running=running)
    return _move(
        whose=current.owner,
        owner_type=current.owner_type,
        initiative=initiative,
        step=current,
        status=current.status,
        waiting_on=current.waiting_on if current.status == "waiting" else None,
        since=current.since,
        reason="current step",
        staleness=label,
        days=days,
    )


def _free_move(item: Item, now: datetime) -> Move:
    running = item.status in ("doing", "waiting", "blocked")
    label, days = _aging(item.since, DEFAULT_SLOWING_DAYS, DEFAULT_STUCK_DAYS, now, running=running)
    return Move(
        whose=item.owner,
        owner_type=item.owner_type,
        initiative_id=None,
        initiative_name=None,
        step_id=item.id,
        step_name=item.name,
        status=item.status,
        waiting_on=item.waiting_on if item.status == "waiting" else None,
        since=item.since,
        age_days=days,
        staleness=label,
        reason="free-range",
    )


def _move(
    *,
    whose: str,
    owner_type: str,
    initiative: Item,
    step: Item | None,
    status: str,
    waiting_on: str | None,
    since: str | None,
    reason: str,
    staleness: str | None,
    days: int | None,
) -> Move:
    return Move(
        whose=whose,
        owner_type=owner_type,
        initiative_id=initiative.id,
        initiative_name=initiative.name,
        step_id=step.id if step is not None else None,
        step_name=step.name if step is not None else None,
        status=status,
        waiting_on=waiting_on,
        since=since,
        age_days=days,
        staleness=staleness,
        reason=reason,
    )


def _thresholds(initiative: Item) -> tuple[int, int]:
    slowing = initiative.slowing_days if initiative.slowing_days is not None else DEFAULT_SLOWING_DAYS
    stuck = initiative.stuck_days if initiative.stuck_days is not None else DEFAULT_STUCK_DAYS
    return slowing, stuck


def _step_clock(step: Item, initiative: Item, *, is_current: bool) -> bool:
    if initiative.status in ("paused", "done"):
        return False
    if step.status in ("doing", "waiting", "blocked"):
        return True
    return step.status == "todo" and is_current


def _aging(
    since: str | None,
    slowing: int,
    stuck: int,
    now: datetime,
    *,
    running: bool,
) -> tuple[str | None, int | None]:
    if not running or since is None:
        return None, None
    days = age_days(since, now)
    if days >= stuck:
        return "stuck", days
    if days >= slowing:
        return "slowing", days
    return "fresh", days
