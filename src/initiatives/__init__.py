"""A tiny project-tracking model for assistant bots.

One record. Order is the only dependency. One owner, one waiting_on phrase,
and a done line. Nothing here is a Gantt chart.
"""

from initiatives.adapters.eventlog import load_eventlog
from initiatives.errors import (
    AdapterError,
    InitiativesError,
    NotFoundError,
    StoreError,
    ValidationError,
)
from initiatives.hooks import OwnerHook
from initiatives.model import KINDS, OWNER_TYPES, STATUSES, Item, Kind, Move, OwnerType, Status
from initiatives.query import DEFAULT_SLOWING_DAYS, DEFAULT_STUCK_DAYS, format_move, whose_moves
from initiatives.store import Store

__version__ = "1.0.0"

__all__ = [
    "DEFAULT_SLOWING_DAYS",
    "DEFAULT_STUCK_DAYS",
    "KINDS",
    "OWNER_TYPES",
    "STATUSES",
    "AdapterError",
    "InitiativesError",
    "Item",
    "Kind",
    "Move",
    "NotFoundError",
    "OwnerHook",
    "OwnerType",
    "Status",
    "Store",
    "StoreError",
    "ValidationError",
    "format_move",
    "load_eventlog",
    "whose_moves",
    "__version__",
]
