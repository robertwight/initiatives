"""Errors raised by the initiatives core. Adapters reuse these."""


class InitiativesError(Exception):
    """Base error. Catch this to handle anything the library raises."""


class ValidationError(InitiativesError):
    """A record or a change breaks a framework rule."""


class NotFoundError(InitiativesError):
    """No item has that id."""


class StoreError(InitiativesError):
    """The store file is missing, unreadable, or not version 1."""


class AdapterError(InitiativesError):
    """A source row cannot be mapped. The source file is left untouched."""
