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


def localize(value: str, zone: tzinfo | None = None) -> str:
    """Normalize a timestamp that may have no zone, as a host log writes it.

    A value with an offset (or ``Z``) keeps its offset. A zone-less value is
    read in ``zone`` when given, otherwise in the host's local zone, the one
    ``datetime.now().astimezone()`` reports. Accepted zone-less forms are
    ISO-8601 (``2026-11-26T14:08:00``, ``2026-11-26 14:08``) and a 12-hour
    clock (``2026-11-26 02:08 PM``). Stored timestamps are always aware.
    """

    if not isinstance(value, str):
        raise ValidationError("timestamp must be a string")
    text = value.strip()
    parsed = _naive_or_aware(text)
    if parsed is None:
        raise ValidationError(f"not a timestamp: {value}")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=zone) if zone is not None else parsed.astimezone()
    return _format(parsed)


_CLOCK_FORMATS = (
    "%Y-%m-%d %I:%M %p",
    "%Y-%m-%d %I:%M:%S %p",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
)


def _naive_or_aware(text: str) -> datetime | None:
    iso = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return datetime.fromisoformat(iso)
    except ValueError:
        pass
    squeezed = " ".join(text.split())
    for pattern in _CLOCK_FORMATS:
        try:
            return datetime.strptime(squeezed.upper(), pattern)
        except ValueError:
            continue
    return None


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
