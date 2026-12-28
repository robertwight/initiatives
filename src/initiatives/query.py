"""Whose move it is, and the step color.

``stale_days`` is ``[yellow, red]``. Defaults are 14 and 30, set per initiative.
The current step ages from ``since``, whatever its status. Other doing, waiting,
or blocked steps age from their own ``since``. Optional steps, later todo steps,
and done steps do not. A paused step or a paused initiative stops the clock.
``blocked`` is red immediately; it still ages toward the red threshold.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from initiatives.errors import ValidationError
from initiatives.hooks import OwnerHook
from initiatives.model import DEFAULT_STALE_DAYS, Item, Move
from initiatives.rules import current_step
from initiatives.timeutil import as_timestamp, parse

# Age is a calendar-day count in this zone, not floored elapsed seconds.
_AGE_ZONE = ZoneInfo("America/New_York")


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
        if item.kind == "record" and item.parent and item.parent in by_id:
            grouped[item.parent].append(item)
        elif item.kind == "record" and item.parent is None:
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
    """One line: whose move, then the step, the wait, and the age."""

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
    if move.age_days == 0:
        parts.append("started today")
    elif move.age_days == 1:
        parts.append("1 day")
    elif move.age_days is not None:
        parts.append(f"{move.age_days} days")
    if move.staleness in ("yellow", "red"):
        parts.append(move.staleness)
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
            if item.parent:
                hidden.add(item.parent)
    return [
        item
        for item in items
        if allowed[item.id]
        and item.id not in hidden
        and (item.parent is None or item.parent not in hidden)
    ]


def age_days(since: str, now: datetime) -> int:
    """Calendar days from ``since`` to ``now`` in America/New_York.

    Flooring elapsed seconds under-counts when the start clock is later in
    the day than ``now`` (Nov 9 18:00 to Nov 30 12:00 is 21 calendar days,
    not 20). A future clock reads as zero.
    """

    start = parse(since).astimezone(_AGE_ZONE).date()
    end = now.astimezone(_AGE_ZONE).date()
    days = (end - start).days
    return 0 if days < 0 else days


def color_of(item: Item, *, staleness: str | None = None, initiative: Item | None = None) -> str:
    """The bar color. Done, then paused, then blocked, then yellow or red, then the owner."""

    if item.status == "done":
        return "green"
    if (initiative is not None and initiative.status == "paused") or item.status == "paused":
        return "paused"
    if item.status == "blocked":
        return "red"
    if not item.optional and staleness == "red":
        return "red"
    if not item.optional and staleness == "yellow":
        return "yellow"
    if item.owner_type == "user":
        return "blue"
    if item.owner_type == "external":
        return "dark"
    return "gray"


def _initiative_move(initiative: Item, steps: list[Item], now: datetime) -> Move:
    current = current_step(steps)
    yellow, red = _thresholds(initiative)
    if initiative.status == "paused":
        who = current if current is not None else initiative
        return _move(
            whose=who.owner,
            owner_type=who.owner_type,
            initiative=initiative,
            step=current,
            status="paused",
            waiting_on=None,
            since=None,
            reason="paused",
            staleness=None,
            days=None,
            color="paused",
        )

    if current is None:
        required = [step for step in steps if not step.optional]
        reason = "confirm close" if required else "no steps yet"
        return _move(
            whose=initiative.owner,
            owner_type=initiative.owner_type,
            initiative=initiative,
            step=None,
            status=initiative.status,
            waiting_on=None,
            since=None,
            reason=reason,
            staleness=None,
            days=None,
            color=color_of(initiative),
        )

    running = _step_clock(current, initiative, is_current=True)
    label, days = _aging(current.since, yellow, red, now, running=running)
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
        color=color_of(current, staleness=label, initiative=initiative),
    )


def _free_move(item: Item, now: datetime) -> Move:
    running = (not item.optional) and item.status in ("doing", "waiting", "blocked")
    label, days = _aging(item.since, DEFAULT_STALE_DAYS[0], DEFAULT_STALE_DAYS[1], now, running=running)
    return Move(
        whose=item.owner,
        owner_type=item.owner_type,
        initiative_id=None,
        initiative_name=None,
        step_id=item.id,
        step_name=item.name,
        status=item.status,
        waiting_on=item.waiting_on if item.status == "waiting" else None,
        since=item.since if running else None,
        age_days=days,
        staleness=label,
        color=color_of(item, staleness=label),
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
    color: str,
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
        color=color,
        reason=reason,
    )


def _thresholds(initiative: Item) -> tuple[int, int]:
    if initiative.stale_days is None:
        return DEFAULT_STALE_DAYS
    return initiative.stale_days


def _step_clock(step: Item, initiative: Item, *, is_current: bool) -> bool:
    if step.optional or step.status in ("paused", "done"):
        return False
    if initiative.status in ("paused", "done"):
        return False
    if step.status in ("doing", "waiting", "blocked"):
        return True
    return step.status == "todo" and is_current


def _aging(
    since: str | None,
    yellow: int,
    red: int,
    now: datetime,
    *,
    running: bool,
) -> tuple[str | None, int | None]:
    if not running or since is None:
        return None, None
    days = age_days(since, now)
    if days >= red:
        return "red", days
    if days >= yellow:
        return "yellow", days
    return None, days
