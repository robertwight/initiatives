"""A tiny project-tracking model for assistant bots.

One record. Order is the only dependency. One owner, one waiting_on phrase,
and a done line. Nothing here is a Gantt chart.
"""

from initiatives.adapters.eventlog import load_eventlog
from initiatives.adapters.calendar import CalendarFileProvider
from initiatives.adapters.keyevents import KeyEventsContext
from initiatives.dates import (
    ContextProvider,
    DateNote,
    DateProvider,
    LinkContext,
    LinkedDate,
    annotate,
    link_context,
)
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
    "CalendarFileProvider",
    "ContextProvider",
    "DateNote",
    "DateProvider",
    "Item",
    "KeyEventsContext",
    "Kind",
    "Link",
    "LinkContext",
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
    "link_context",
    "load_eventlog",
    "whose_moves",
    "__version__",
]
