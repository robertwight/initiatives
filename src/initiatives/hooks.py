"""Privacy filters are owner hooks. The core does not have one built in."""

from __future__ import annotations

from typing import Protocol

from initiatives.model import Item


class OwnerHook(Protocol):
    """Decide whether one viewer may see one item.

    Query helpers call this only when the caller passes a hook. If any
    record in an initiative is hidden, the whole initiative is hidden, so a
    filter cannot reveal whose move it is by leaving a hole in the list.
    """

    def visible(self, item: Item, viewer: str) -> bool:
        """Return true when ``viewer`` may see ``item``."""
