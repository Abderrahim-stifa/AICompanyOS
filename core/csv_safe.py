"""Neutralise spreadsheet formula injection in exported CSV cells."""
from __future__ import annotations

_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")


def safe_cell(value):
    """Prefix text that Excel/Sheets would evaluate as a formula with a quote.

    Only strings are touched; numbers and None pass through unchanged.
    """
    if isinstance(value, str) and value.lstrip(" ").startswith(_TRIGGERS):
        return "'" + value
    return value
