"""Provider-facing domain models and the Provider protocol."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "Account",
    "Balance",
    "Bank",
    "BankLink",
    "BookingStatus",
    "LinkManager",
    "Provider",
    "Transaction",
    "TransactionDirection",
]


class BookingStatus(str, Enum):
    """Normalized booking state for imported transactions."""

    BOOKED = "booked"
    PENDING = "pending"


class TransactionDirection(str, Enum):
    """Normalized transaction direction."""

    CREDIT = "credit"
    DEBIT = "debit"


class Account(BaseModel):
    """Normalized account representation."""

    id: str
    name: str | None = None
    currency: str | None = None
    iban: str | None = None
    provider_data: dict[str, Any] = Field(default_factory=dict)


class Balance(BaseModel):
    """Normalized balance representation."""

    amount: str
    currency: str
    balance_type: str | None = None
    reference_date: str | None = None
    provider_data: dict[str, Any] = Field(default_factory=dict)


class Bank(BaseModel):
    """Normalized bank directory entry."""

    id: str
    name: str
    bic: str | None = None
    countries: list[str] = Field(default_factory=list)
    transaction_days: str | None = None
    provider_data: dict[str, Any] = Field(default_factory=dict)


class BankLink(BaseModel):
    """Normalized representation of a Requisition or Session."""

    id: str
    reference: str | None = None
    institution: str | None = None
    status: str | None = None
    account_count: int = 0
    created: str | None = None
    url: str | None = None
    provider_data: dict[str, Any] = Field(default_factory=dict)


class Transaction(BaseModel):
    """Normalized transaction representation."""

    transaction_id: str | None = None
    entry_reference: str | None = None
    booking_date: str | None = None
    value_date: str | None = None
    amount: str
    currency: str
    direction: TransactionDirection | None = None
    booking_status: BookingStatus
    remittance_information: list[str] = Field(default_factory=list)
    creditor_name: str | None = None
    debtor_name: str | None = None
    provider_data: dict[str, Any] = Field(default_factory=dict)

    @property
    def effective_date(self) -> str | None:
        """Entry date: ``value_date`` if set, else ``booking_date``."""
        return self.value_date or self.booking_date


def _to_camel(snake_str: str) -> str:
    """Convert a snake_case string to camelCase."""
    components = snake_str.split("_")
    return components[0] + "".join(part.title() for part in components[1:])


class CamelModel(BaseModel):
    """Base for raw provider API payloads, whose fields are camelCase."""

    model_config = ConfigDict(alias_generator=_to_camel, populate_by_name=True)


class Amount(CamelModel):
    """Money amount as returned by both provider APIs."""

    amount: str = "0"
    currency: str = ""


def normalize_transaction_direction(
    value: str | None,
) -> TransactionDirection | None:
    """Normalize provider-specific direction codes (CRDT/DBIT, CREDIT/DEBIT)."""
    if value is None:
        return None
    normalized = value.upper()
    if normalized in {"CRDT", "CREDIT"}:
        return TransactionDirection.CREDIT
    if normalized in {"DBIT", "DEBIT"}:
        return TransactionDirection.DEBIT
    return None


def normalize_booking_status(
    value: str | None, *, default: BookingStatus
) -> BookingStatus:
    """Normalize provider-specific booking status codes (BOOK/PDNG, BOOKED/PENDING)."""
    if value is None:
        return default
    normalized = value.upper()
    if normalized in {"BOOK", "BOOKED"}:
        return BookingStatus.BOOKED
    if normalized in {"PDNG", "PENDING"}:
        return BookingStatus.PENDING
    return default


class Provider(Protocol):
    """Protocol implemented by bank data providers."""

    def list_accounts(self) -> list[Account]: ...
    def get_balances(self, account_id: str) -> list[Balance]: ...
    def get_transactions(
        self,
        account_id: str,
        booked_from: date | None = None,
        booked_to: date | None = None,
    ) -> list[Transaction]: ...


class LinkManager(Protocol):
    """Protocol for bank-link management, implemented by both providers.

    ``list_banks``, ``list_links`` and ``delete_link`` are uniform across
    providers. ``create_link`` is deliberately absent: its parameters are
    adapter-specific (GoCardless: ``redirect_url``, ``institution_id``,
    ``reference``, ``user_language``; Enable Banking: ``aspsp_name``,
    ``aspsp_country``, ``callback_*``, ``psu_type``, ``access_days``,
    ``open_browser``, ``on_authorization_url``), so each provider declares
    its own strict signature.
    """

    def list_banks(self, country: str | None = None) -> list[Bank]: ...
    def list_links(self) -> list[BankLink]: ...
    def delete_link(self, link_id: str) -> None: ...
