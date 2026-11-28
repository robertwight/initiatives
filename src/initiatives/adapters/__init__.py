"""Thin readers. An adapter maps a foreign file into items and never writes it back."""

from initiatives.adapters.eventlog import load_eventlog

__all__ = ["load_eventlog"]
