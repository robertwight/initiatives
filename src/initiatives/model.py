"""The one record.

An initiative, a step, and a free-range record are the same item. Fields that
do not apply are null. There is one owner, one status, and at most one
plain-words ``waiting_on``.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import Enum
from re import compile
from typing import Any, Mapping

from initiatives.errors import ValidationError
from initiatives.timeutil import normalize

_ID = compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SLUG = compile(r"[^a-z0-9]+")


class Status(str, Enum):
    TODO = "todo"
    DOING = "doing"
    WAITING = "waiting"
    PAUSED = "paused"
    BLOCKED = "blocked"
    DONE = "done"


class OwnerType(str, Enum):
    USER = "user"
    BOT = "bot"
    EXTERNAL = "external"


class Kind(str, Enum):
    INITIATIVE = "initiative"
    RECORD = "record"


STATUSES = tuple(item.value for item in Status)
OWNER_TYPES = tuple(item.value for item in OwnerType)
KINDS = tuple(item.value for item in Kind)
# An initiative is doing (active), paused, or done (closed). Steps use all six.
INITIATIVE_STATUSES = ("doing", "paused", "done")
STARTED_BY = ("user", "bot")
DEFAULT_STALE_DAYS = (14, 30)

# Written on every record, in this order, so a store file is easy to scan.
FIELD_NAMES = (
    "id",
    "kind",
    "name",
    "owner",
    "owner_type",
    "status",
    "note",
    "by",
    "changed",
    "done_on",
    "unverified",
    "parent",
    "order",
    "waiting_on",
    "notes",
    "since",
    "optional",
    "deliverable",
    "done",
    "started_by",
    "request",
    "stale_days",
    "links",
)


@dataclass(frozen=True, slots=True)
class Link:
    """A pointer at a host record. No date is stored here."""

    source: str
    ref: str


def slugify(name: str, taken: set[str]) -> str:
    """Build a short id from a name. A clash gets ``-2``, ``-3``, and so on."""

    base = _SLUG.sub("-", name.lower()).strip("-")
    base = base[:48].strip("-") or "item"
    if base not in taken:
        return base
    number = 2
    while True:
        candidate = f"{base}-{number}"
        if candidate not in taken:
            return candidate
        number += 1


@dataclass(frozen=True, slots=True)
class Item:
    """One stored record. Construct it and the rules are checked immediately."""

    id: str
    kind: str
    name: str
    owner: str
    owner_type: str
    status: str
    note: str
    by: str
    changed: str
    done_on: str | None = None
    unverified: bool = False
    parent: str | None = None
    order: int | None = None
    waiting_on: str | None = None
    notes: tuple[str, ...] = ()
    since: str | None = None
    optional: bool = False
    deliverable: str | None = None
    done: str | None = None
    started_by: str | None = None
    request: str = ""
    stale_days: tuple[int, int] | None = None
    links: tuple[Link, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _identifier(self.id))
        object.__setattr__(self, "kind", _choice(self.kind, KINDS, "kind"))
        object.__setattr__(self, "name", _line(self.name, "name", 160))
        object.__setattr__(self, "owner", _line(self.owner, "owner", 120))
        object.__setattr__(self, "owner_type", _choice(self.owner_type, OWNER_TYPES, "owner_type"))
        object.__setattr__(self, "status", _choice(self.status, STATUSES, "status"))
        object.__setattr__(self, "note", _summary(self.note))
        object.__setattr__(self, "by", _line(self.by, "by", 120))
        object.__setattr__(self, "changed", normalize(self.changed))
        object.__setattr__(self, "done_on", _optional_time(self.done_on, "done_on"))
        object.__setattr__(self, "unverified", _flag(self.unverified, "unverified"))
        object.__setattr__(self, "parent", _optional_id(self.parent))
        object.__setattr__(self, "order", _order(self.order))
        object.__setattr__(self, "waiting_on", _optional_line(self.waiting_on, "waiting_on", 160))
        object.__setattr__(self, "notes", _notes(self.notes))
        object.__setattr__(self, "since", _optional_time(self.since, "since"))
        object.__setattr__(self, "optional", _flag(self.optional, "optional"))
        object.__setattr__(self, "deliverable", _optional_line(self.deliverable, "deliverable", 200))
        object.__setattr__(self, "done", _optional_line(self.done, "done", 300))
        object.__setattr__(self, "started_by", _started_by(self.started_by))
        object.__setattr__(self, "request", _request(self.request))
        object.__setattr__(self, "stale_days", _stale_days(self.stale_days))
        object.__setattr__(self, "links", _links(self.links))
        _check_shape(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Item:
        """Build an item from JSON. Unknown keys are dropped on purpose."""

        if not isinstance(raw, Mapping):
            raise ValidationError("an item must be a JSON object")
        missing = [
            key
            for key in ("id", "kind", "name", "owner", "owner_type", "status", "by", "changed")
            if key not in raw
        ]
        if missing:
            raise ValidationError("missing " + ", ".join(missing))
        values: dict[str, Any] = {name: None for name in FIELD_NAMES}
        values["note"] = ""
        values["unverified"] = False
        values["notes"] = ()
        values["optional"] = False
        values["links"] = ()
        values["request"] = ""
        for key in FIELD_NAMES:
            if key in raw:
                values[key] = raw[key]
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        """Return the canonical JSON object, including nulls."""

        body: dict[str, Any] = {}
        for name in FIELD_NAMES:
            value = getattr(self, name)
            if name == "notes":
                value = list(value)
            elif name == "stale_days" and value is not None:
                value = list(value)
            elif name == "links":
                value = [{"source": link.source, "ref": link.ref} for link in value]
            body[name] = value
        return body


@dataclass(frozen=True, slots=True)
class Move:
    """Whose move it is, the step color, and whether the clock is yellow or red."""

    whose: str
    owner_type: str
    initiative_id: str | None
    initiative_name: str | None
    step_id: str | None
    step_name: str | None
    status: str
    waiting_on: str | None
    since: str | None
    age_days: int | None
    staleness: str | None
    color: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {field.name: getattr(self, field.name) for field in fields(self)}


def _check_shape(item: Item) -> None:
    if item.status == Status.WAITING:
        if item.waiting_on is None:
            raise ValidationError("status waiting needs one waiting_on phrase")
    elif item.waiting_on is not None:
        raise ValidationError("waiting_on is set only when status is waiting")

    if item.status == Status.DONE:
        if item.done_on is None:
            raise ValidationError("a done item needs done_on")
    elif item.done_on is not None:
        raise ValidationError("done_on is set only when status is done")

    if item.kind == Kind.RECORD:
        if item.done is not None:
            raise ValidationError("a record has no done line; that field is on the initiative")
        if item.started_by is not None:
            raise ValidationError("started_by belongs on the initiative")
        if item.request:
            raise ValidationError("request belongs on the initiative")
        if item.stale_days is not None:
            raise ValidationError("stale_days lives on the initiative")
        grouped = item.parent is not None
        ordered = item.order is not None
        if grouped != ordered:
            raise ValidationError("a grouped record needs both parent and order")
        return

    if item.status not in INITIATIVE_STATUSES:
        raise ValidationError("an initiative is doing, paused, or done")
    if not item.done:
        raise ValidationError("an initiative needs a done line")
    if item.started_by not in STARTED_BY:
        raise ValidationError("started_by must be user or bot")
    if item.parent is not None or item.order is not None:
        raise ValidationError("an initiative is not nested under another initiative")
    if item.optional:
        raise ValidationError("optional belongs on a step, not an initiative")
    if item.deliverable is not None:
        raise ValidationError("a deliverable belongs on a step")
    if item.stale_days is None:
        raise ValidationError("an initiative needs stale_days [yellow, red]")


def _choice(value: object, allowed: tuple[str, ...], field: str) -> str:
    if isinstance(value, Enum):
        value = value.value
    if not isinstance(value, str) or value not in allowed:
        choices = ", ".join(allowed)
        raise ValidationError(f"{field} must be one of: {choices}")
    return value


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValidationError(
            "id must be 1-128 letters, digits, '.', '_' or '-', and start with a letter or digit"
        )
    return value


def _optional_id(value: object) -> str | None:
    if value is None:
        return None
    return _identifier(value)


def _line(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be one plain-words string")
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} is empty")
    if "\n" in text or "\r" in text:
        raise ValidationError(f"{field} must be a single line")
    if len(text) > limit:
        raise ValidationError(f"{field} is longer than {limit} characters")
    return text


def _optional_line(value: object, field: str, limit: int) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        raise ValidationError(f"{field} must be one plain-words string")
    return _line(value, field, limit)


def _summary(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError("note must be plain words")
    text = value.strip()
    if "\n" in text or "\r" in text:
        raise ValidationError("note must be a single line")
    if len(text) > 500:
        raise ValidationError("note is longer than 500 characters")
    return text


def _notes(value: object) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise ValidationError("notes must be a list of plain strings")
    if len(value) > 40:
        raise ValidationError("a record holds at most 40 notes")
    return tuple(_line(entry, "notes", 500) for entry in value)


def _flag(value: object, field: str) -> bool:
    if type(value) is not bool:
        raise ValidationError(f"{field} must be true or false")
    return value


def _order(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 1:
        raise ValidationError("order must be a positive integer")
    return value


def _started_by(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, Enum):
        value = value.value
    if not isinstance(value, str) or value not in STARTED_BY:
        raise ValidationError("started_by must be user or bot")
    return value


def _request(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError("request must be plain words")
    text = value.strip()
    if "\n" in text or "\r" in text:
        raise ValidationError("request must be a single line")
    if len(text) > 300:
        raise ValidationError("request is longer than 300 characters")
    return text


def _links(value: object) -> tuple[Link, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise ValidationError("links must be a list of {source, ref}")
    if len(value) > 20:
        raise ValidationError("a record holds at most 20 links")
    cleaned: list[Link] = []
    for entry in value:
        if isinstance(entry, Link):
            cleaned.append(entry)
            continue
        if not isinstance(entry, Mapping):
            raise ValidationError("a link is {source, ref}")
        extra = set(entry) - {"source", "ref"}
        if extra:
            names = ", ".join(sorted(str(key) for key in extra))
            raise ValidationError(f"a link stores source and ref, not {names}")
        if "source" not in entry or "ref" not in entry:
            raise ValidationError("a link needs source and ref")
        cleaned.append(Link(source=_line(entry["source"], "source", 80), ref=_line(entry["ref"], "ref", 128)))
    return tuple(cleaned)


def _stale_days(value: object) -> tuple[int, int] | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) == 2:
        yellow, red = value
        if type(yellow) is int and type(red) is int and 1 <= yellow < red:
            return (yellow, red)
    raise ValidationError("stale_days must be [yellow, red], with red greater than yellow")


def _optional_time(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be an ISO-8601 timestamp")
    return normalize(value)
