"""Compatibility shim for the original ``beancount_gocardless`` package name.

The canonical package is :mod:`beancount_openbanking`; this shim re-exports
the GoCardless entry points (including the historic ``GoCardLess*``
spellings) so existing imports keep working.
"""

from __future__ import annotations

from beancount_openbanking.providers.gocardless import (
    GoCardlessProvider as GoCardlessClient,
)

from .importer import GoCardlessImporter
from .models import (
    Account,
    Balance,
    BookingStatus,
    Transaction,
    TransactionDirection,
)

# Preserve the historic spellings used by the original package.
GoCardLessImporter = GoCardlessImporter
GoCardLessClient = GoCardlessClient

__all__ = [
    "GoCardlessImporter",
    "GoCardlessClient",
    "GoCardLessImporter",
    "GoCardLessClient",
    "Account",
    "Balance",
    "BookingStatus",
    "Transaction",
    "TransactionDirection",
]
