"""ISO-8601 timestamps with an explicit offset.

Naive timestamps are rejected. ``Z`` is accepted and stored as ``+00:00``.
The original offset is kept; instants are not rewritten to UTC.
"""

from __future__ import annotations

from datetime import datetime, tzinfo, timezone

from initiatives.errors import ValidationError


def now(zone: tzinfo | None = None) -> datetime:
    """The host's current time. ``zone`` overrides the system local zone."""

    if zone is None:
        current = datetime.now().astimezone()
    else:
        current = datetime.now(zone)
    return current.replace(microsecond=0)


def as_timestamp(when: datetime | str | None = None, *, zone: tzinfo | None = None) -> str:
    """Return a normalized timestamp. ``None`` means now, in the host zone."""

    if when is None:
        when = now(zone)
    if isinstance(when, datetime):
        if when.tzinfo is None or when.utcoffset() is None:
            raise ValidationError("timestamps need a timezone")
        return _format(when)
    if isinstance(when, str):
        return normalize(when)
    raise ValidationError("when must be a datetime or an ISO-8601 string")


def normalize(value: str) -> str:
    """Normalize an aware ISO-8601 string. Raise if it has no timezone."""

    return _format(_parse(value))


def parse(value: str) -> datetime:
    """Parse an aware ISO-8601 string."""

    return _parse(value)


def _parse(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValidationError("timestamp must be an ISO-8601 string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"not an ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValidationError(f"timestamp needs a timezone: {value}")
    return parsed


def _format(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat()
