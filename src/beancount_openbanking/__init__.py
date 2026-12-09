"""Open banking importers and provider clients for Beancount."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from .config import (
    EnableBankingConfig,
    GoCardlessConfig,
    ImportConfig,
    ImportTarget,
    ProviderName,
    load_config,
)
from .importer import BankImporter, ImportTransform, MetadataRefComparator
from .providers import (
    Account,
    Balance,
    Bank,
    BankLink,
    BookingStatus,
    EnableBankingProvider,
    GoCardlessProvider,
    LinkManager,
    Provider,
    Transaction,
    TransactionDirection,
)

__all__ = [
    "Account",
    "Balance",
    "Bank",
    "BankImporter",
    "BankLink",
    "BookingStatus",
    "EnableBankingConfig",
    "EnableBankingProvider",
    "GoCardlessConfig",
    "GoCardlessProvider",
    "ImportConfig",
    "ImportTarget",
    "ImportTransform",
    "LinkManager",
    "MetadataRefComparator",
    "Provider",
    "ProviderName",
    "Transaction",
    "TransactionDirection",
    "__version__",
    "load_config",
]

try:
    __version__ = version("beancount-gocardless")
except PackageNotFoundError:
    __version__ = "0+unknown"
