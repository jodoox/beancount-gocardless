"""Model names from the original package, re-exported for legacy imports.

The swagger-generated models from 0.1.x (``BankTransaction``,
``AccountDetail``, the paginated lists, ...) have no equivalents here --
the normalized models in ``beancount_openbanking.providers.base`` replaced
them. The names below survive because user code commonly imports them.
"""

from beancount_openbanking.config import GoCardlessConfig, ImportTarget
from beancount_openbanking.providers.base import (
    Account,
    Balance,
    BookingStatus,
    Transaction,
    TransactionDirection,
)
from beancount_openbanking.providers.gocardless_types import Institution, Requisition

# Pre-0.2 name for the per-account config model.
AccountConfig = ImportTarget

__all__ = [
    "Account",
    "AccountConfig",
    "Balance",
    "BookingStatus",
    "GoCardlessConfig",
    "Institution",
    "Requisition",
    "Transaction",
    "TransactionDirection",
]
