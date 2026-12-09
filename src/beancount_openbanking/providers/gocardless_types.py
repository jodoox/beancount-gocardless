"""Minimal GoCardless API response models used by the package."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .base import Amount, CamelModel


class Institution(BaseModel):
    """GoCardless institution metadata."""

    id: str
    name: str
    bic: str | None = None
    transaction_total_days: str | None = None
    countries: list[str]
    logo: str | None = None
    supported_features: list[str] | None = None
    supported_payments: dict[str, Any] | None = None


class Requisition(BaseModel):
    """GoCardless requisition."""

    id: str
    created: str
    redirect: str
    status: str
    institution_id: str
    reference: str
    accounts: list[str] = Field(default_factory=list)
    link: str | None = None
    agreement: str | None = None
    user_language: str | None = None
    account_selection: bool | None = None
    redirect_immediate: bool | None = None


class GoCardlessTransaction(CamelModel):
    """A booked or pending GoCardless transaction (camelCase API payload)."""

    transaction_id: str | None = None
    entry_reference: str | None = None
    booking_date: str | None = None
    value_date: str | None = None
    transaction_amount: Amount = Field(default_factory=Amount)
    credit_debit_indicator: str | None = None
    remittance_information_unstructured: str | None = None
    remittance_information_unstructured_array: list[str] = Field(default_factory=list)
    creditor_name: str | None = None
    debtor_name: str | None = None


class GoCardlessBalance(CamelModel):
    """Balance schema."""

    balance_amount: Amount = Field(default_factory=Amount)
    balance_type: str | None = None
    reference_date: str | None = None


class GoCardlessAccount(CamelModel):
    """Account detail as returned by GET /accounts/{id}/."""

    id: str = ""
    name: str | None = None
    iban: str | None = None
