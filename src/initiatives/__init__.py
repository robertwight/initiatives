"""A tiny project-tracking model for assistant bots.

One record. Order is the only dependency. One owner, one waiting_on phrase,
and a done line. Nothing here is a Gantt chart.
"""

from initiatives.adapters.eventlog import load_eventlog
from initiatives.adapters.keyevents import KeyEventsDateProvider
from initiatives.dates import DateNote, DateProvider, LinkedDate, annotate
from initiatives.errors import (
    AdapterError,
    InitiativesError,
    NotFoundError,
    StoreError,
    ValidationError,
)
from initiatives.hooks import OwnerHook
from initiatives.model import (
    DEFAULT_STALE_DAYS,
    INITIATIVE_STATUSES,
    KINDS,
    OWNER_TYPES,
    STARTED_BY,
    STATUSES,
    Item,
    Kind,
    Link,
    Move,
    OwnerType,
    Status,
)
from initiatives.query import color_of, format_move, whose_moves
from initiatives.store import Store

__version__ = "1.0.0"

__all__ = [
    "DEFAULT_STALE_DAYS",
    "INITIATIVE_STATUSES",
    "KINDS",
    "OWNER_TYPES",
    "STARTED_BY",
    "STATUSES",
    "AdapterError",
    "InitiativesError",
    "DateNote",
    "DateProvider",
    "Item",
    "KeyEventsDateProvider",
    "Kind",
    "Link",
    "LinkedDate",
    "Move",
    "NotFoundError",
    "OwnerHook",
    "OwnerType",
    "Status",
    "Store",
    "StoreError",
    "ValidationError",
    "annotate",
    "color_of",
    "format_move",
    "load_eventlog",
    "whose_moves",
    "__version__",
]
