"""Enable Banking API response models.

One home for every Enable Banking payload shape: the OAuth session models
owned by the authorization flow, plus the balance and transaction shapes
the provider consumes when fetching account data.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ..providers.base import Amount, CamelModel


class EnableBankingAccountIdentifier(CamelModel):
    """Account identifier (IBAN or other scheme)."""

    iban: str | None = None
    other: dict[str, Any] | None = None


class EnableBankingAccountDetail(CamelModel):
    """Account detail as returned by GET /accounts/{id}/details."""

    uid: str
    name: str | None = None
    currency: str | None = None
    account_id: EnableBankingAccountIdentifier | None = None
    cash_account_type: str | None = None
    product: str | None = None
    usage: str | None = None
    psu_status: str | None = None
    details: str | None = None
    identification_hash: str | None = None
    identification_hashes: list[str] = Field(default_factory=list)


class EnableBankingAspsp(CamelModel):
    """ASPSP (bank) reference: in sessions, and in the /aspsps directory."""

    uid: str | None = None
    name: str | None = None
    service_name: str | None = None
    bic: str | None = None
    country: str | None = None


class EnableBankingAccess(CamelModel):
    """Access rights inside a session."""

    accounts: list[str] | None = None
    balances: bool | None = None
    transactions: bool | None = None
    valid_until: str | None = None


class EnableBankingSession(CamelModel):
    """Session response schema."""

    session_id: str | None = None
    accounts: list[str] = Field(default_factory=list)
    accounts_data: list[EnableBankingAccountDetail] = Field(default_factory=list)
    aspsp: EnableBankingAspsp | None = None
    psu_type: str | None = None
    access: EnableBankingAccess | None = None
    status: str | None = None
    psu_id_hash: str | None = None
    created: str | None = None
    authorized: str | None = None
    closed: str | None = None

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> EnableBankingSession:
        """Build from a raw API dict.

        The current API returns ``accounts`` as a list of UID strings with
        account details in ``accounts_data``; older payloads embedded the
        detail dicts directly in ``accounts``.
        """
        raw_accounts = data.get("accounts", [])
        if raw_accounts and isinstance(raw_accounts[0], dict):
            data = {
                **data,
                "accounts": [item.get("uid", "") for item in raw_accounts],
                "accounts_data": raw_accounts,
            }
        return cls.model_validate(data)


class EnableBankingBalance(CamelModel):
    """Balance schema."""

    balance_amount: Amount = Field(default_factory=Amount)
    balance_type: str | None = None
    reference_date: str | None = None


class EnableBankingTransaction(CamelModel):
    """Transaction schema."""

    transaction_id: str | None = None
    entry_reference: str | None = None
    booking_date: str | None = None
    value_date: str | None = None
    transaction_amount: Amount = Field(default_factory=Amount)
    credit_debit_indicator: str | None = None
    remittance_information: list[str] = Field(default_factory=list)
    remittance_information_unstructured: str | None = None
    remittance_information_unstructured_array: list[str] = Field(default_factory=list)
    creditor_name: str | None = None
    debtor_name: str | None = None
    status: str | None = None


__all__ = [
    "EnableBankingAccess",
    "EnableBankingAccountDetail",
    "EnableBankingAccountIdentifier",
    "EnableBankingAspsp",
    "EnableBankingBalance",
    "EnableBankingSession",
    "EnableBankingTransaction",
]
